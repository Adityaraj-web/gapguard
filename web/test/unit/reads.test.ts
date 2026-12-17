import { describe, expect, it } from "vitest";
import { crossIdOf } from "@/lib/chain";
import { roleOf, ticksFromBitmap, loadWeekend, loadMarket, loadCross, ADDR, STOCKS, type Reader } from "@/lib/reads";
import type { Call } from "@/lib/chain";
import { WALLETS } from "@/generated/deployment";

// A fake chain: answers by `address:functionName(args)`; anything unlisted fails like a revert.
function fakeChain(table: Record<string, unknown>, rounds: Call[][] = []): Reader {
  return async (calls) => {
    rounds.push([...calls]);
    return calls.map((c) => {
      const key = `${c.address.toLowerCase()}:${c.functionName}(${(c.args ?? []).map(String).join(",")})`;
      return key in table ? { status: "success", result: table[key] } : { status: "failure", error: new Error(`reverted: ${key}`) };
    });
  };
}
const key = (a: string, f: string, ...args: unknown[]) => `${a.toLowerCase()}:${f}(${args.map(String).join(",")})`;

// Window 90000004 as on chain (F09 run 2026-11-20; docs/DEMO.md)
const W4 = { closureId: 90000004n, freezeStart: 1797515142n, resumeAt: 1797516642n, crossEndsAt: 1797517842n };
const TSLA = STOCKS.find((s) => s.ticker === "TSLA")!.asset;
const AMZN = STOCKS.find((s) => s.ticker === "AMZN")!.asset;
const band = (u: bigint) => ({ anchor: 1n, lo: 1n, hi: 2n, fallbackLo: 1n, updatedAt: u, mode: 0, checkpoint: 0, signalUsed: false });

describe("ticksFromBitmap", () => {
  it("highest tick first across both words", () => {
    expect(ticksFromBitmap((1n << 0n) | (1n << 5n) | (1n << 255n), (1n << 0n) | (1n << 255n))).toEqual([511, 256, 255, 5, 0]);
    expect(ticksFromBitmap(0n, 0n)).toEqual([]);
  });
});

describe("loadWeekend", () => {
  it("idle: shows the last ended window, bands as absent when updatedAt is 0, failures stay failures", async () => {
    const t = Number(W4.crossEndsAt) + 3600;
    const rd = fakeChain({
      [key(ADDR.registry, "windowCount")]: 1n,
      [key(ADDR.registry, "windowAtIndex", 0n)]: W4,
      [key(ADDR.shadow, "windowCount")]: 0n,
      [key(ADDR.registry, "maxBandAge")]: 900n,
      [key(ADDR.cross, "settleBuffer")]: 600n,
      [key(ADDR.oracle, "quote", TSLA)]: { phase: 0, price: 5n, borrowPrice: 5n, liquidationPrice: 5n, riskLevel: 0, closureId: 0n, bandUpdatedAt: 0n, stale: false },
      [key(ADDR.registry, "bandFor", TSLA, W4.closureId)]: band(1797515200n),
      [key(ADDR.registry, "firstBandFor", TSLA, W4.closureId)]: band(1797515150n),
      [key(ADDR.registry, "bandFor", AMZN, W4.closureId)]: band(0n),
      [key(ADDR.registry, "firstBandFor", AMZN, W4.closureId)]: band(0n),
    });
    const d = await loadWeekend(rd, t);
    expect(d.shown).toEqual({ window: { closureId: 90000004n, freezeStart: 1797515142, resumeAt: 1797516642, crossEndsAt: 1797517842 }, current: false });
    const ts = d.assets.find((a) => a.ticker === "TSLA")!;
    const am = d.assets.find((a) => a.ticker === "AMZN")!;
    expect(ts.band.status).toBe("ok");
    expect(am.band).toEqual({ status: "absent", reason: "no band reported for this window" });
    expect(am.quote.status).toBe("failed"); // not in the table → the read failed, not "absent"
    expect(d.shadow.bands.every((b) => b.band.status === "absent")).toBe(true);
  });
});

describe("loadMarket", () => {
  it("borrowers get their role from the wallets file; per-borrower reads follow in a second round", async () => {
    const b1 = WALLETS.b1 as `0x${string}`;
    const rounds: Call[][] = [];
    const rd = fakeChain(
      {
        [key(ADDR.market, "borrowers")]: [b1],
        [key(ADDR.market, "positionOf", b1)]: { debt: 1n, pending: 0n, surplus: 0n, assets: [TSLA], amounts: [2n] },
        [key(ADDR.market, "healthFactor", b1)]: 10n ** 18n,
        [key(ADDR.market, "riskHealthFactor", b1)]: 10n ** 18n - 1n,
        [key(ADDR.market, "totalDebt")]: 1n,
      },
      rounds,
    );
    const d = await loadMarket(rd);
    expect(rounds).toHaveLength(2);
    expect(d.totals.totalDebt).toEqual({ status: "ok", value: 1n });
    expect(d.totals.badDebt.status).toBe("failed");
    expect(d.borrowers.status).toBe("ok");
    if (d.borrowers.status === "ok") {
      expect(d.borrowers.value[0].role).toBe("b1");
      expect(d.borrowers.value[0].riskHf).toEqual({ status: "ok", value: 10n ** 18n - 1n });
    }
  });
});

describe("loadCross", () => {
  it("ticks from the bitmap, lots by index, only this window's bids (ids from 1), previewClaim per bid", async () => {
    const t = Number(W4.freezeStart) + 600;
    const idT = crossIdOf(W4.closureId, TSLA);
    const other = crossIdOf(90000003n, TSLA);
    const cross = (opened: boolean) => ({ opened, result: { mode: 0 } });
    const rd = fakeChain({
      [key(ADDR.registry, "windowCount")]: 1n,
      [key(ADDR.registry, "windowAtIndex", 0n)]: W4,
      [key(ADDR.cross, "nextBidId")]: 4n,
      [key(ADDR.cross, "crossOf", TSLA, W4.closureId)]: cross(true),
      [key(ADDR.cross, "crossOf", AMZN, W4.closureId)]: cross(false),
      [key(ADDR.cross, "bitmapOf", idT)]: [(1n << 3n) | 1n, 0n],
      [key(ADDR.cross, "lotCount", TSLA, W4.closureId)]: 1n,
      [key(ADDR.registry, "isAsset", TSLA)]: true,
      [key(ADDR.market, "collateralConfig", TSLA)]: { listed: true },
      [key(ADDR.registry, "isAsset", AMZN)]: true,
      [key(ADDR.market, "collateralConfig", AMZN)]: { listed: false },
      [key(ADDR.cross, "tickBudget", idT, 3n)]: 7n,
      [key(ADDR.cross, "tickBidCount", idT, 3n)]: 1n,
      [key(ADDR.cross, "tickBudget", idT, 0n)]: 5n,
      [key(ADDR.cross, "tickBidCount", idT, 0n)]: 1n,
      [key(ADDR.cross, "lotAt", TSLA, W4.closureId, 0n)]: { user: WALLETS.b1, repay: 1n, seized: 2n, cumSeized: 2n, settled: false },
      [key(ADDR.cross, "previewLot", TSLA, W4.closureId, 0n)]: [0n, 0n, 0n],
      [key(ADDR.cross, "bidOf", 1n)]: { crossId: other, bidder: WALLETS.b1, tick: 0, status: 2, budget: 1n },
      [key(ADDR.cross, "bidOf", 2n)]: { crossId: idT, bidder: WALLETS.b1, tick: 0, status: 1, budget: 5n },
      [key(ADDR.cross, "bidOf", 3n)]: { crossId: idT, bidder: WALLETS.b2, tick: 3, status: 1, budget: 7n },
      [key(ADDR.cross, "previewClaim", 2n)]: [0n, 0n, 0n],
      [key(ADDR.cross, "previewClaim", 3n)]: [0n, 0n, 0n],
    });
    const d = await loadCross(rd, t, crossIdOf);
    expect(d.shown?.current).toBe(true);
    expect(d.bidsScanned).toEqual({ from: 1n, to: 3n });
    const ts = d.assets.find((a) => a.ticker === "TSLA")!;
    expect(ts.cross.status).toBe("ok");
    expect(ts.ticks.status === "ok" && ts.ticks.value.map((x) => [x.tick, x.budget])).toEqual([
      [3, { status: "ok", value: 7n }],
      [0, { status: "ok", value: 5n }],
    ]);
    expect(ts.bids.map((b) => b.bid.id)).toEqual([2n, 3n]);
    expect(ts.lots.status === "ok" && ts.lots.value).toHaveLength(1);
    const am = d.assets.find((a) => a.ticker === "AMZN")!;
    expect(ts.listed).toEqual({ status: "ok", value: true });
    expect(am.listed).toEqual({ status: "ok", value: false });
    expect(am.cross).toEqual({ status: "absent", reason: "cross not opened (no bid and no lot yet)" });
  });
});

describe("roleOf: bid tables label wallets-file bidders by role, unknown bidders get none", () => {
  it("every wallets-file address maps to its role, case-insensitively", () => {
    const w = WALLETS as unknown as Record<string, string>;
    const entries = Object.entries(w).filter(([, a]) => typeof a === "string" && /^0x[0-9a-fA-F]{40}$/.test(a));
    expect(entries.length).toBeGreaterThan(0);
    for (const [role, a] of entries) {
      expect(roleOf(a)).toBe(role);
      expect(roleOf(a.toLowerCase())).toBe(role);
      expect(roleOf(a.toUpperCase().replace("0X", "0x"))).toBe(role);
    }
    expect(roleOf(w.bid1)).toBe("bid1");
  });
  it("an unknown bidder has no role", () => {
    expect(roleOf("0x000000000000000000000000000000000000dEaD")).toBeNull();
  });
});
