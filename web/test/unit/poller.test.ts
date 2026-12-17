import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Poller, type Snapshot } from "@/lib/poller";
import { fromCall, type Read } from "@/lib/state";

type D = { v: number };
const snap = (v: number, block: bigint): Snapshot<D> => ({ data: { v }, block, blockTime: 1797530000, readAt: Date.now() });

function deferred<T>() {
  let resolve!: (x: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((a, b) => {
    resolve = a;
    reject = b;
  });
  return { promise, resolve, reject };
}

beforeEach(() => vi.useFakeTimers({ now: 1797530000_000 }));
afterEach(() => vi.useRealTimers());

describe("Poller: refreshes never overlap", () => {
  it("a tick while a refresh is in flight is skipped (one fetch call, skip counted)", async () => {
    const d = deferred<Snapshot<D>>();
    const fetcher = vi.fn(() => d.promise);
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => false });
    p.tick();
    p.tick();
    p.tick();
    expect(fetcher).toHaveBeenCalledTimes(1);
    expect(p.state().skipped).toBe(2);
    d.resolve(snap(1, 100n));
    await vi.runAllTicks();
    await Promise.resolve();
    expect(p.state().inFlight).toBe(false);
    p.tick();
    expect(fetcher).toHaveBeenCalledTimes(2);
  });

  it("the interval timer never starts a second fetch while one is still running", async () => {
    const pending = [deferred<Snapshot<D>>(), deferred<Snapshot<D>>()];
    let i = 0;
    const fetcher = vi.fn(() => pending[i++].promise);
    // hard timeout beyond the test's 45 s, so only the overlap rule is exercised here
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, hardTimeoutMs: 120_000, isHidden: () => false });
    p.start();
    expect(fetcher).toHaveBeenCalledTimes(1); // immediate first refresh
    await vi.advanceTimersByTimeAsync(45_000); // three ticks due, first fetch still open
    expect(fetcher).toHaveBeenCalledTimes(1);
    pending[0].resolve(snap(1, 100n));
    await vi.advanceTimersByTimeAsync(15_000);
    expect(fetcher).toHaveBeenCalledTimes(2);
    p.stop();
  });

  it("no refresh while the tab is hidden", async () => {
    let hidden = true;
    const fetcher = vi.fn(async () => snap(1, 1n));
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => hidden });
    p.start();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(fetcher).not.toHaveBeenCalled();
    hidden = false;
    p.onVisible();
    expect(fetcher).toHaveBeenCalledTimes(1);
    p.stop();
  });
});

describe("Poller: failed or slow refresh keeps the last good read, with its own label, and says so", () => {
  it("failure keeps last good values (their own block) and records 'refresh failed at'", async () => {
    let n = 0;
    const fetcher = vi.fn(async () => {
      if (++n === 2) throw new Error("fetch failed");
      return snap(n, BigInt(100 + n));
    });
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => false });
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().last?.block).toBe(101n);
    const firstReadAt = p.state().last!.readAt;
    await vi.advanceTimersByTimeAsync(15_000);
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    const s = p.state();
    expect(s.last?.data.v).toBe(1); // last good values still shown
    expect(s.last?.block).toBe(101n); // with their own block, not relabelled
    expect(s.last?.readAt).toBe(firstReadAt); // nor re-timed: an old read is never presented as current
    expect(s.failure).toEqual({ at: Date.now(), message: "fetch failed" });
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().failure).toBeNull(); // cleared by the next good read
    expect(p.state().last?.block).toBe(103n);
  });

  it("a refresh slower than slowMs is reported while it is still running; no overlap meanwhile", async () => {
    const d = deferred<Snapshot<D>>();
    const fetcher = vi.fn(() => d.promise);
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => false });
    p.tick();
    await vi.advanceTimersByTimeAsync(12_000);
    expect(p.state().failure?.message).toBe("no answer after 12 s");
    expect(p.state().failure?.at).toBe(Date.now());
    p.tick();
    expect(fetcher).toHaveBeenCalledTimes(1);
    d.resolve(snap(7, 200n));
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().failure).toBeNull();
    expect(p.state().last?.block).toBe(200n);
  });

  it("a refresh that never answers is aborted at the hard timeout and counts as failed", async () => {
    let signal: AbortSignal | undefined;
    const fetcher = vi.fn((s: AbortSignal) => {
      signal = s;
      return new Promise<Snapshot<D>>((_, rej) => s.addEventListener("abort", () => rej(new Error("aborted"))));
    });
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, hardTimeoutMs: 30_000, isHidden: () => false });
    p.tick();
    await vi.advanceTimersByTimeAsync(30_000);
    expect(signal?.aborted).toBe(true);
    expect(p.state().inFlight).toBe(false);
    expect(p.state().failure?.message).toBe("no answer after 30 s; aborted");
  });

  it("before any good read there is no value at all, only the failure", async () => {
    const p = new Poller(async () => {
      throw new Error("CORS");
    }, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => false });
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().last).toBeNull();
    expect(p.state().failure?.message).toBe("CORS");
  });
});

describe("Poller: rate limits back off", () => {
  it("after a 429 the next ticks wait (doubling, capped at 120 s); a good read resets it", async () => {
    let fail = true;
    const fetcher = vi.fn(async () => {
      if (fail) throw new Error("HTTP request failed. Status: 429");
      return snap(1, 1n);
    });
    const p = new Poller(fetcher, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => false });
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().backoffUntil).toBe(Date.now() + 30_000);
    p.tick(); // inside the backoff: no request
    expect(fetcher).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(30_000);
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(p.state().backoffUntil).toBe(Date.now() + 60_000);
    await vi.advanceTimersByTimeAsync(60_000);
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(120_000);
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().backoffUntil).toBe(Date.now() + 120_000); // capped
    fail = false;
    await vi.advanceTimersByTimeAsync(120_000);
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().backoffUntil).toBe(0);
  });
  it("other failures do not back off", async () => {
    const p = new Poller(async () => {
      throw new Error("execution reverted");
    }, { intervalMs: 15_000, slowMs: 12_000, isHidden: () => false });
    p.tick();
    await vi.advanceTimersByTimeAsync(0);
    expect(p.state().backoffUntil).toBe(0);
  });
});

describe("state: ok / absent / failed are distinct", () => {
  it("multicall success → ok, unless the absent rule says otherwise", () => {
    const r: Read<bigint> = fromCall({ status: "success", result: 5n });
    expect(r).toEqual({ status: "ok", value: 5n });
    const a = fromCall({ status: "success", result: 0n }, (v) => (v === 0n ? "no band in this window" : null));
    expect(a).toEqual({ status: "absent", reason: "no band in this window" });
  });
  it("multicall failure → failed with the error text (never a placeholder value)", () => {
    const f = fromCall({ status: "failure", error: new Error("execution reverted: NoFeed") });
    expect(f.status).toBe("failed");
    expect(f).not.toHaveProperty("value");
    expect((f as { error: string }).error).toMatch(/NoFeed/);
  });
});
