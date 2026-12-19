import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  solve, fill, lotShare, floorPrice, reservePrice, tickSize, tickPrice, priceToTick, minTickFor, unitFactor,
  MODE, MODE_NAME, MAX_TICKS, CrossMathError,
} from "@/lib/cross";

// contracts/test/vectors/cross.json: 47 cases from CrossVectors.t.sol (OpeningCross.clear semantics), matched exactly
// by forge and by py/scripts/ref_cross.py (F06). The site's preview must match every field.
const V = JSON.parse(readFileSync(new URL("../../../contracts/test/vectors/cross.json", import.meta.url), "utf8"));
const B = (s: string) => BigInt(s);

describe("cross.json: all 47 vectors", () => {
  it("has 47 cases, lesson2 among them", () => {
    expect(Number(V.count)).toBe(47); // stored as a string
    expect(V.cases.length).toBe(47);
    expect(V.cases.some((c: { id: string }) => c.id === "lesson2")).toBe(true);
  });

  for (const c of V.cases) {
    it(`${c.id} (${c.kind})`, () => {
      const i = c.inputs;
      const e = c.expected;
      const ticks = i.bidTicks.map(Number);
      const budgets = i.bidBudgets.map(B);
      const lots = i.lots.map(B);
      const o = solve({
        collateralDecimals: Number(i.collateralDecimals), usdcDecimals: Number(i.usdcDecimals),
        lo: B(i.lo), anchor: B(i.anchor), tickBps: B(i.tickBps), maxBonus: B(i.maxBonus),
        oraclePrice: B(i.oraclePrice), reopened: i.reopened, expired: i.expired,
        bids: ticks.map((t: number, j: number) => ({ tick: t, budget: budgets[j] })), lots,
      });
      const r = o.result;
      expect({
        floor: o.floor, tickSize: o.tickSize, k: o.k, reserve: o.reserve, minTick: BigInt(o.minTick), mode: BigInt(r.mode),
        price: r.price, supply: r.supply, sold: r.sold, raised: r.raised, aAbove: r.aAbove, qAbove: r.qAbove,
        qTick: r.qTick, rTick: r.rTick, bTick: r.bTick,
      }).toEqual({
        floor: B(e.floor), tickSize: B(e.tickSize), k: B(e.k), reserve: B(e.reserve), minTick: B(e.minTick), mode: B(e.mode),
        price: B(e.price), supply: B(e.supply), sold: B(e.sold), raised: B(e.raised), aAbove: B(e.aAbove),
        qAbove: B(e.qAbove), qTick: B(e.qTick), rTick: B(e.rTick), bTick: B(e.bTick),
      });
      let sq = 0n;
      let ss = 0n;
      ticks.forEach((t: number, j: number) => {
        const f = fill(r, t, budgets[j], o.k);
        sq += f.collateral;
        ss += f.spent;
        expect({ limitPrice: tickPrice(o.floor, o.tickSize, t), ...f }).toEqual({
          limitPrice: B(e.bids[j].limitPrice), collateral: B(e.bids[j].collateral), spent: B(e.bids[j].spent),
          refund: B(e.bids[j].refund),
        });
      });
      let cum = 0n;
      lots.forEach((l: bigint, j: number) => {
        expect(lotShare(cum, cum + l, r.supply, r.sold, r.raised)).toEqual({
          sold: B(e.lots[j].sold), proceeds: B(e.lots[j].proceeds), returned: B(e.lots[j].returned),
        });
        cum += l;
      });
      expect(ss - r.raised).toBe(B(e.usdcDust));
      expect(r.sold - sq).toBe(B(e.collateralDust));
    });
  }
});

describe("Lesson 2 rounding example (docs/notes/opening-cross.md), asserted in its own words", () => {
  const o = solve({
    collateralDecimals: 18, usdcDecimals: 6, lo: 38_624_338_624n, anchor: 40_000_000_000n, tickBps: 25n,
    maxBonus: 10_550n, oraclePrice: 38_000_000_000n, reopened: true, expired: false,
    bids: [
      { tick: 30, budget: 118_500_000_000n }, { tick: 25, budget: 156_000_000_000n },
      { tick: 20, budget: 192_500_000_000n }, { tick: 5, budget: 111_000_000_000n },
    ],
    lots: [600n * 10n ** 18n, 400n * 10n ** 18n],
  });
  it("floor $365 binds over the reserve; PRO_RATA at $385", () => {
    expect(o.floor).toBe(36_500_000_000n);
    expect(reservePrice(o.floor, 38_000_000_000n, 10_550n)).toBe(36_500_000_000n);
    expect(MODE_NAME[o.result.mode]).toBe("PRO_RATA");
    expect(o.result.price).toBe(38_500_000_000n);
  });
  it("the $385 bid spends 110,500.000001 and gets 81,999.999999 back (one micro-USDC less than the spec's 82,000)", () => {
    expect(fill(o.result, 20, 192_500_000_000n, o.k)).toEqual({
      collateral: 287_012_987_012_987_012_988n, spent: 110_500_000_001n, refund: 81_999_999_999n,
    });
  });
  it("bob's lot gets 154,000.000001 (the extra unit goes to the lots, never a bidder)", () => {
    expect(lotShare(600n * 10n ** 18n, 1000n * 10n ** 18n, o.result.supply, o.result.sold, o.result.raised).proceeds)
      .toBe(154_000_000_001n);
  });
});

describe("tick and unit helpers revert like CrossMath", () => {
  it("priceToTick: below floor and off tick throw; at or above the top tick clamps to 511", () => {
    expect(() => priceToTick(100n, 10n, 99n)).toThrow(CrossMathError);
    expect(() => priceToTick(100n, 10n, 105n)).toThrow(/OffTick/);
    expect(priceToTick(100n, 10n, 100n + 511n * 10n)).toBe(MAX_TICKS - 1);
    expect(priceToTick(100n, 10n, 10n ** 30n)).toBe(MAX_TICKS - 1);
    expect(priceToTick(100n, 10n, 130n)).toBe(3);
  });
  it("minTickFor rounds up and caps at 512", () => {
    expect(minTickFor(100n, 10n, 100n)).toBe(0);
    expect(minTickFor(100n, 10n, 101n)).toBe(1);
    expect(minTickFor(100n, 10n, 10n ** 9n)).toBe(MAX_TICKS);
  });
  it("floorPrice rounds up; tickSize must be > 0; unitFactor 1e20 for 18/6", () => {
    expect(floorPrice(38_624_338_624n, 10_550n)).toBe(36_500_000_000n);
    expect(() => tickSize(1n, 10n)).toThrow(/BadTick/);
    expect(unitFactor(18, 6)).toBe(10n ** 20n);
    expect(MODE.PRO_RATA).toBe(3);
  });
});
