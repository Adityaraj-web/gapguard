import { describe, expect, it } from "vitest";
import { cut, pct2, plain, usd8 } from "@/lib/format";
import {
  bookOf, checkBudget, checkPrice, compare, outcome, parseUnits, premium, priceAt, quickPicks, reduce, runCross, START, TESTNET_BOOK, TOP_TICK,
  type Action, type State,
} from "@/lib/simulator";
import { SIM_CONST as K, SIM_CROSSES } from "@/generated/simulator";

const cross = (s: string, a: string) => SIM_CROSSES.find((c) => c.scenario === s && c.asset === a)!;
const T25 = cross("2025-04-04", "TSLA");
const T20 = cross("2020-03-13", "TSLA");
const go = (s: State, ...as: Action[]) => as.reduce(reduce, s);
const view = (s: State) => {
  const c = cross(s.scenario, s.asset);
  return compare(c, runCross(c, K, bookOf(s)), bookOf(s));
};

describe("H2: a non-zero amount never shows as zero", () => {
  it("W2: both lots get a tiny amount of collateral back, shown as less than the smallest unit", () => {
    const s = runCross(T20, K, { modelOn: true, bids: [{ id: 1, tick: 0, budget: 591809193n }] });
    expect(s.settlements.map((x) => x.returned)).toEqual([81591100n, 131014649n]);
    for (const x of s.settlements) expect(cut(x.returned, 18, 4, "TSLA")).toBe("less than 0.0001 TSLA");
  });
  it("zero is zero, the smallest shown unit is itself, larger amounts are cut", () => {
    expect(cut(0n, 18, 4, "TSLA")).toBe("0.0000 TSLA");
    expect(cut(10n ** 14n, 18, 4, "TSLA")).toBe("0.0001 TSLA");
    expect(cut(10n ** 14n - 1n, 18, 4, "TSLA")).toBe("less than 0.0001 TSLA");
    expect(cut(1n, 6, 2, "test USDC")).toBe("less than 0.01 test USDC");
    expect(cut(16889011n, 6, 2, "test USDC")).toBe("16.88 test USDC");
  });
  it("percentages: half up to two decimals, never zero for a non-zero ratio", () => {
    expect([pct2(0n, 7n), pct2(1n, 100_000n), pct2(1n, 20_000n), pct2(1n, 3n)]).toEqual(["0.00%", "less than 0.01%", "0.01%", "33.33%"]);
  });
});

describe("H3: what the comparison counts", () => {
  const add: Action = { type: "add", tick: 60, budget: 200_000_000n };
  it("adding a bid then removing it returns to equal", () => {
    const a = go(START, add);
    expect(view(a).equal).toBe(false);
    expect(view(a).fields).toHaveLength(24);
    expect(view(go(a, { type: "remove", id: 1 }))).toMatchObject({ differ: 0, equal: true });
  });
  it("turning the model off then on returns to equal; while off, its rows are not in this simulation", () => {
    const off = go(START, { type: "model", on: false });
    const v = view(off);
    expect(v.fields).toHaveLength(24);
    expect(v.fields.filter((f) => f.group === "bid").map((f) => f.sim)).toEqual(Array(6).fill(null));
    expect(v.equal).toBe(false);
    expect(view(go(off, { type: "model", on: true }))).toMatchObject({ differ: 0, equal: true });
  });
  it("a visitor bid that changes no field still is not the testnet book, so not 'equal'", () => {
    const v = view(go(START, { type: "add", tick: 0, budget: 400_000_000n })); // W8: gets nothing
    expect(v).toMatchObject({ differ: 0, equal: false });
  });
  it("model rows are matched by role, not by place: the visitor's bid never fills one", () => {
    const v = view(go(START, { type: "model", on: false }, { type: "add", tick: 39, budget: 348692596n }));
    expect(v.fields.filter((f) => f.group === "bid").every((f) => f.sim === null)).toBe(true);
  });
});

describe("H4: quick picks", () => {
  it("every offered tick is valid, for every cross with the model on and off", () => {
    for (const c of SIM_CROSSES)
      for (const modelOn of [true, false])
        for (const p of quickPicks(c, { modelOn, bids: [] })) {
          if (p.tick === null) expect(p.reason).toBeTruthy();
          else expect(checkPrice(c, plain(priceAt(c, p.tick), 8))).toEqual({ ok: true, tick: p.tick, clamped: false });
        }
  });
  it("2025-04-04: the first tick at or above the reopened price, and one above the model's bid", () => {
    const p = quickPicks(T25, TESTNET_BOOK);
    expect(p.map((x) => [x.ids, x.tick])).toEqual([[["floor"], 0], [["reopened", "beat"], 40]]); // H12: one price, one button
    expect(p[1].label).toBe("just above the reopened price, one tick above the model");
    expect(priceAt(T25, 40) >= T25.resume && priceAt(T25, 39) < T25.resume).toBe(true);
    expect(quickPicks(T25, { modelOn: false, bids: [] }).map((x) => x.ids)).toEqual([["floor"], ["reopened"]]);
  });
  it("2020-03-13: the reopened price is below the floor, so the pick is off with its reason; no model bid to beat", () => {
    for (const a of ["TSLA", "AMZN"]) {
      const p = quickPicks(cross("2020-03-13", a), TESTNET_BOOK);
      expect(p.map((x) => [x.ids, x.tick])).toEqual([[["floor"], 0], [["reopened"], null]]);
      expect(p[1].reason).toContain("below the floor");
    }
  });
});

describe("H12: no two picks share a price", () => {
  it("for every cross; different prices stay two buttons", () => {
    for (const c of SIM_CROSSES) {
      const ticks = quickPicks(c, TESTNET_BOOK).flatMap((p) => p.tick ?? []);
      expect(new Set(ticks).size).toBe(ticks.length);
    }
    const apart = { ...T25, modelBids: [{ ...T25.modelBids[0], tick: 50 }] };
    expect(quickPicks(apart, TESTNET_BOOK).map((x) => [x.ids, x.tick])).toEqual([[["floor"], 0], [["reopened"], 40], [["beat"], 51]]);
  });
});

describe("H5: entries", () => {
  it("text goes to bigint exactly; extra digits are refused, never rounded", () => {
    expect(parseUnits("9007199254.740993", 6, "the budget")).toEqual({ ok: true, value: 9007199254740993n });
    expect([".5", "5.", " 007 "].map((x) => (parseUnits(x, 6, "x") as { value: bigint }).value)).toEqual([500000n, 5000000n, 7000000n]);
    expect(parseUnits("1.0000001", 6, "the budget")).toEqual({ ok: false, message: "At most 6 decimals in the budget; nothing was rounded." });
    expect(checkPrice(T25, "313.658293990")).toMatchObject({ ok: false, message: "At most 8 decimals in the price; nothing was rounded." });
    for (const x of ["", ".", "1,000", "-5", "1e3", "abc", "0x10", "1 0"]) expect(parseUnits(x, 6, "the budget").ok, x).toBe(false);
    expect(parseUnits("9".repeat(80), 6, "x")).toMatchObject({ ok: false });
  });
  it("prices: under the floor, off tick, on tick, above the top", () => {
    expect(checkPrice(T25, "313.65")).toEqual({ ok: false, message: "Below the floor. The contract refuses any price under $313.65829399.", fixes: [0] });
    expect(checkPrice(T25, "327.50")).toMatchObject({ ok: false, fixes: [39, 40] });
    expect([usd8(priceAt(T25, 39)), usd8(priceAt(T25, 40))]).toEqual(["$327.32", "$327.67"]);
    expect(checkPrice(T25, "327.3242836")).toEqual({ ok: true, tick: 39, clamped: false });
    expect(checkPrice(T25, plain(priceAt(T25, TOP_TICK), 8))).toEqual({ ok: true, tick: 511, clamped: false });
    expect(checkPrice(T25, "9999")).toEqual({ ok: true, tick: 511, clamped: true });
  });
  it("budgets: the contract's minimum, and its bid cap over the model's and the visitor's bids", () => {
    expect(checkBudget(T25, K, TESTNET_BOOK, "9.999999")).toEqual({ ok: false, message: "The smallest bid is 10.00 test USDC." });
    expect(checkBudget(T25, K, TESTNET_BOOK, "10")).toEqual({ ok: true, value: 10_000_000n });
    const bids = Array.from({ length: 255 }, (_, id) => ({ id, tick: 0, budget: 10_000_000n }));
    expect(checkBudget(T25, K, { modelOn: true, bids }, "10")).toEqual({ ok: false, message: "This cross holds at most 256 bids." });
    expect(checkBudget(T25, K, { modelOn: false, bids }, "10").ok).toBe(true);
  });
});

describe("H6: the premium, from the clearing price", () => {
  const at = (s: string, a: string, tick: number, budget: bigint) => {
    const c = cross(s, a);
    return premium(runCross(c, K, { modelOn: true, bids: [{ id: 1, tick, budget }] }).price, c.resume);
  };
  it("W1 4.21%, W4 0.06%, W6 2.19%; W5 bids above the reopened price but clears below it, so none", () => {
    expect(at("2020-03-13", "TSLA", 0, 591809194n)).toBe("4.21%");
    expect(at("2020-03-13", "AMZN", 0, 277573568n)).toBe("0.06%");
    expect(at("2025-04-04", "TSLA", 60, 400_000_000n)).toBe("2.19%");
    expect(priceAt(T25, 60) > T25.resume).toBe(true);
    expect(at("2025-04-04", "TSLA", 60, 200_000_000n)).toBeNull();
  });
  it("outcomes in words", () => {
    const out = (tick: number, budget: bigint) => outcome(runCross(T25, K, { modelOn: true, bids: [{ id: 1, tick, budget }] }).visitor[0]);
    expect([out(60, 200_000_000n), out(60, 400_000_000n), out(0, 400_000_000n)]).toEqual(["filled", "filled in part", "not filled"]);
  });
});

describe("the page's state", () => {
  it("each cross keeps its own bids when the visitor switches; reset clears only the shown one", () => {
    const s = go(START, { type: "add", tick: 1, budget: 10_000_000n }, { type: "asset", asset: "AMZN" }, { type: "add", tick: 2, budget: 10_000_000n });
    expect(bookOf(s).bids.map((b) => [b.id, b.tick])).toEqual([[2, 2]]);
    const back = go(s, { type: "reset" }, { type: "asset", asset: "TSLA" });
    expect(bookOf(back).bids.map((b) => [b.id, b.tick])).toEqual([[1, 1]]);
    expect(bookOf(go(s, { type: "reset" }))).toEqual(TESTNET_BOOK);
    expect(START.books).toEqual({});
  });
});
