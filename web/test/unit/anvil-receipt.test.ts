import { afterEach, describe, expect, it, vi } from "vitest";
import { waitSuccess, type ReceiptGetter } from "../anvil/local";

const H = `0x${"ab".repeat(32)}` as const;

describe("waitSuccess (Anvil helper): polls for the receipt instead of reading it once", () => {
  afterEach(() => vi.useRealTimers());
  it("null, null, then status 1 resolves", async () => {
    const seq = [null, null, { status: "0x1" as const }];
    const get = vi.fn<ReceiptGetter>(async () => seq.shift() ?? null);
    await expect(waitSuccess(H, get)).resolves.toEqual({ status: "0x1" });
    expect(get).toHaveBeenCalledTimes(3);
  });
  it("status 0 throws, naming the status and the hash", async () => {
    const get: ReceiptGetter = async () => ({ status: "0x0" });
    await expect(waitSuccess(H, get)).rejects.toThrow(new RegExp(`${H}.*status 0x0`));
  });
  it("still null after 15 s: a timeout naming the hash", async () => {
    vi.useFakeTimers();
    const get = vi.fn<ReceiptGetter>(async () => null);
    const p = waitSuccess(H, get);
    const caught = p.catch((e: Error) => e);
    await vi.advanceTimersByTimeAsync(15_100);
    const e = await caught;
    expect(e).toBeInstanceOf(Error);
    expect((e as Error).message).toMatch(new RegExp(`no receipt for ${H} after 15000 ms`));
    expect(get.mock.calls.length).toBeGreaterThan(100);
  });
});
