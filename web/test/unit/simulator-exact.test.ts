import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { MODE_NAME, unitFactor } from "@/lib/cross";
import { compare, runCross, TESTNET_BOOK } from "@/lib/simulator";
import type { SimCross } from "@/lib/simtypes";
import { SIM_CONST as K, SIM_CROSSES } from "@/generated/simulator";
import { big, parseExact } from "../../scripts/ints";

// THE GATE (F10b-plan §2). The default simulation equals observed.json, read here straight from the run files (not
// through sync.ts), in every integer. A difference is a bug to diagnose, never a number to adjust.
const RUNS = new URL("../../../py/demo/runs/testnet/", import.meta.url);
const run = (d: string, f: string) => parseExact(readFileSync(new URL(`${d}/${f}.json`, RUNS), "utf8"));
const cross = (s: string, a: string) => SIM_CROSSES.find((c) => c.scenario === s && c.asset === a)!;

function gate(dir: string, c: SimCross): number {
  const o = run(dir, "observed").crosses[c.asset];
  const p = run(dir, "prediction").crosses[c.asset];
  const s = runCross(c, K, TESTNET_BOOK);
  const got: [string, unknown][] = [];
  const want: [string, unknown][] = [];
  const eq = (k: string, a: bigint | number, b: string | number) => {
    got.push([k, String(a)]);
    want.push([k, String(b)]);
  };
  // inputs, asserted but not counted: the lots' order, owner, debt and size, and the bidders
  expect(o.lots.map((l: any) => [l.who, l.repay, l.seized])).toEqual(
    p.lots.map((l: any, i: number) => {
      expect([c.lots[i].role, String(c.lots[i].repay), String(c.lots[i].seized)]).toEqual([l.role, l.repay, l.seized]);
      return [l.who.toLowerCase(), l.repay, l.seized];
    }),
  );
  expect(o.settlements.map((x: any) => x.who)).toEqual(o.lots.map((x: any) => x.who));
  expect(o.bids.map((b: any) => b.bidder)).toEqual(p.bids.map((b: any) => b.bidder.toLowerCase()));
  expect(unitFactor(K.collateralDecimals, K.usdcDecimals)).toBe(big(p.k));

  for (const k of ["supply", "floor", "tickSize", "reserve", "mode", "price", "sold", "raised", "usdcDust", "collateralDust"] as const) eq(k, s[k], o[k]);
  eq("bids", s.model.length, o.bids.length);
  o.bids.forEach((b: any, i: number) => {
    for (const k of ["tick", "price", "budget", "collateral", "spent", "refund"] as const) eq(`bid ${i} ${k}`, s.model[i][k], b[k]);
  });
  eq("lots", s.settlements.length, o.settlements.length);
  o.settlements.forEach((x: any, i: number) => {
    for (const k of ["sold", "proceeds", "returned", "paid", "unpaid", "surplus"] as const) eq(`lot ${i} ${k}`, s.settlements[i][k], x[k]);
  });
  expect(got).toEqual(want);
  // the page's own comparison sees the same number of fields, all equal
  const cmp = compare(c, s, TESTNET_BOOK);
  expect({ n: cmp.fields.length, differ: cmp.differ, equal: cmp.equal }).toEqual({ n: got.length, differ: 0, equal: true });
  return got.length;
}

describe("the default simulation equals the testnet result", () => {
  const n: Record<string, number> = {};
  for (const [dir, scenario] of [["2020-03-13", "2020-03-13"], ["2025-04-04", "2025-04-04"], ["f10-acceptance-2025-04-04", "2025-04-04"]])
    for (const a of ["TSLA", "AMZN"])
      it(`${dir} ${a}`, () => {
        n[`${dir} ${a}`] = gate(dir, cross(scenario, a));
      });
  it("compared 90 fields over the simulator's four crosses and 48 over window 90000006", () => {
    expect(n).toEqual({
      "2020-03-13 TSLA": 24, "2020-03-13 AMZN": 18, "2025-04-04 TSLA": 24, "2025-04-04 AMZN": 24,
      "f10-acceptance-2025-04-04 TSLA": 24, "f10-acceptance-2025-04-04 AMZN": 24,
    });
  });
});

// Spec §7, computed with py/scripts/ref_cross.py before the build. Typed from the spec's table.
type W = [string, string, string, boolean, number, bigint, string, bigint, bigint, bigint, [bigint, bigint, bigint], Record<string, Record<string, bigint>>];
const WORKED: W[] = [
  ["W1", "2020-03-13", "TSLA", true, 0, 591809194n, "PRO_RATA", 31365829399n, 1886795931771386590n, 591809194n, [1886795931771386590n, 591809194n, 0n], { b2: { surplus: 20056465n, returned: 0n }, b1: { surplus: 32993489n, returned: 0n } }],
  ["W2", "2020-03-13", "TSLA", true, 0, 591809193n, "UNDER", 31365829399n, 1886795931558780841n, 591809193n, [1886795931558780841n, 591809193n, 0n], { b2: { surplus: 20056464n, returned: 81591100n }, b1: { surplus: 32993489n, returned: 131014649n } }],
  ["W3", "2020-03-13", "TSLA", true, 0, 100000000n, "UNDER", 31365829399n, 318818287021570623n, 100000000n, [318818287021570623n, 100000000n, 0n], { b2: { paid: 38376713n, unpaid: 168683741n }, b1: { paid: 61623287n, unpaid: 270075499n } }],
  ["W4", "2020-03-13", "AMZN", true, 0, 277573568n, "PRO_RATA", 23282624685n, 1192191906448832099n, 277573568n, [1192191906448832099n, 277573568n, 0n], { b4: { surplus: 13709854n } }],
  ["W5", "2025-04-04", "TSLA", true, 60, 200000000n, "PRO_RATA", 32732428360n, 1064961610233482096n, 348587797n, [611014855972024191n, 200000000n, 0n], { b1: { surplus: 16889011n } }],
  ["W6", "2025-04-04", "TSLA", true, 60, 400000000n, "PRO_RATA", 33468289339n, 1064961610233482096n, 356424434n, [1064961610233482096n, 356424434n, 43575566n], { b1: { surplus: 24725648n } }],
  ["W7", "2025-04-04", "TSLA", false, 0, 400000000n, "PRO_RATA", 31365829399n, 1064961610233482096n, 334034042n, [1064961610233482096n, 334034042n, 65965958n], { b1: { surplus: 2335256n } }],
  ["W8", "2025-04-04", "TSLA", true, 0, 400000000n, "PRO_RATA", 32732428360n, 1064961610233482096n, 348587797n, [0n, 0n, 400000000n], { b1: { surplus: 16889011n } }],
];

describe("the worked examples W1–W8 (spec §7)", () => {
  for (const [id, scenario, asset, modelOn, tick, budget, mode, price, sold, raised, [collateral, spent, refund], lots] of WORKED)
    it(`${id}: ${scenario} ${asset}, model ${modelOn ? "on" : "off"}, tick ${tick}, budget ${budget}`, () => {
      const s = runCross(cross(scenario, asset), K, { modelOn, bids: [{ id: 1, tick, budget }] });
      expect([MODE_NAME[s.mode], s.price, s.sold, s.raised]).toEqual([mode, price, sold, raised]);
      expect(s.visitor[0]).toMatchObject({ collateral, spent, refund });
      expect(s.settlements.map((x) => x.role)).toEqual(Object.keys(lots));
      for (const x of s.settlements) expect(x).toMatchObject(lots[x.role]);
    });
});
