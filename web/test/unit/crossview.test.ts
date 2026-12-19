import { describe, expect, it } from "vitest";
import { crossTerms, previewClear, tickOptions } from "@/lib/crossview";
import { MODE_NAME } from "@/lib/cross";
import { explainError, WriteRefused } from "@/lib/bid";

const band = { anchor: 40_000_000_000n, lo: 38_624_338_624n, hi: 0n, fallbackLo: 0n, updatedAt: 1n, mode: 0, checkpoint: 0, signalUsed: false };
const cfg = { listed: true, decimals: 18, collateralFactor: 6500, maxLiquidationBonus: 10550, liquidationFee: 1000 };

describe("crossTerms: what OpeningCross._open will fix, before and after it opens", () => {
  it("before the cross opens: floor from the first band's lo and the market's max bonus; tick from its anchor", () => {
    expect(crossTerms({ cross: null, firstBand: band, config: cfg, tickBps: 25n, usdcDecimals: 6 })).toEqual({
      source: "first band", anchor: band.anchor, lo: band.lo, maxBonus: 10550n, floor: 36_500_000_000n, tickSize: 100_000_000n,
      k: 10n ** 20n, collateralDecimals: 18,
    });
  });
  it("after it opens: the cross's own stored terms win", () => {
    const cross = { opened: true, anchor: 1n, lo: 2n, maxBonus: 10500n, floor: 3n, tickSize: 4n, k: 10n ** 8n };
    expect(crossTerms({ cross: cross as never, firstBand: band, config: cfg, tickBps: 25n, usdcDecimals: 6 })).toMatchObject({
      source: "cross", floor: 3n, tickSize: 4n, k: 10n ** 8n, collateralDecimals: 6,
    });
  });
  it("no first band → null (the form stays disabled)", () =>
    expect(crossTerms({ cross: null, firstBand: null, config: cfg, tickBps: 25n, usdcDecimals: 6 })).toBeNull());
});

describe("tickOptions", () => {
  it("tick i is floor + i·Δ", () => {
    const t = crossTerms({ cross: null, firstBand: band, config: cfg, tickBps: 25n, usdcDecimals: 6 })!;
    expect(tickOptions(t, 3)).toEqual([
      { tick: 0, price: 36_500_000_000n },
      { tick: 1, price: 36_600_000_000n },
      { tick: 2, price: 36_700_000_000n },
    ]);
  });
});

describe("previewClear: 'if it cleared now' from the book on chain", () => {
  const t = crossTerms({ cross: null, firstBand: band, config: cfg, tickBps: 25n, usdcDecimals: 6 })!;
  const ticks = [
    { tick: 30, budget: 118_500_000_000n },
    { tick: 25, budget: 156_000_000_000n },
    { tick: 20, budget: 192_500_000_000n },
    { tick: 5, budget: 111_000_000_000n },
  ];
  const lots = [600n * 10n ** 18n, 400n * 10n ** 18n];
  it("reopened: the Lesson 2 book clears PRO_RATA at $385 with the oracle reserve", () => {
    const p = previewClear({ terms: t, usdcDecimals: 6, ticks, lots, reopened: true, liquidationPrice: 38_000_000_000n });
    expect(p.reserveKnown).toBe(true);
    expect(MODE_NAME[p.solved.result.mode]).toBe("PRO_RATA");
    expect(p.solved.result.price).toBe(38_500_000_000n);
  });
  it("not reopened: reserve unknown, the preview uses the floor and says so", () => {
    const p = previewClear({ terms: t, usdcDecimals: 6, ticks, lots, reopened: false, liquidationPrice: 1n });
    expect(p.reserveKnown).toBe(false);
    expect(p.solved.reserve).toBe(t.floor);
  });
  it("no lots yet → NO_SUPPLY", () => {
    const p = previewClear({ terms: t, usdcDecimals: 6, ticks, lots: [], reopened: true, liquidationPrice: 1n });
    expect(MODE_NAME[p.solved.result.mode]).toBe("NO_SUPPLY");
  });
});

describe("explainError: reverts in plain words", () => {
  const revert = (errorName: string, args: unknown[] = []) => ({
    shortMessage: "reverted",
    walk(fn: (e: unknown) => boolean) {
      const inner = { data: { errorName, args } };
      return fn(inner) ? inner : null;
    },
  });
  it("known OpeningCross and CrossMath errors", () => {
    expect(explainError(revert("BiddingClosed"))).toMatch(/clearAt/);
    expect(explainError(revert("NoBand"))).toMatch(/first band/);
    expect(explainError(revert("BudgetTooSmall", [1n, 10_000_000n]))).toMatch(/minimum/);
    expect(explainError(revert("WithdrawClosed"))).toMatch(/resumeAt/);
    expect(explainError(revert("BelowFloor"))).toMatch(/floor/);
  });
  it("wallet rejection, our own refusals, unknown errors", () => {
    expect(explainError({ code: 4001, message: "User rejected the request." })).toBe("You rejected the request in your wallet; nothing was sent.");
    expect(explainError(new WriteRefused("This site writes only to Robinhood Chain testnet (46630)."))).toMatch(/^This site writes only/);
    expect(explainError(revert("SomethingNew"))).toMatch(/SomethingNew/);
  });
});
