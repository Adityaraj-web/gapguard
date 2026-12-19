import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { parseHeadline } from "../../src/lib/headline";
import { scoreRows, verdictOf } from "../../src/lib/scorecard";

const RAW = readFileSync(new URL("../../../py/results/f08/headline.json", import.meta.url), "utf8");
const h = parseHeadline(RAW);

describe("scorecard verdicts come from headline.json and agree with its lists", () => {
  const rows = scoreRows(h);
  const by = Object.fromEntries(rows.map((r) => [r.id, r]));
  it("borrower cost (M3) is better: Gapguard strictly lower, and M3 is in neither list", () => {
    expect(h.H_gg_borrower_cost_usd).toBeLessThan(h.G_sq_borrower_cost_usd);
    expect(h.not_better_on).not.toContain("M3");
    expect(h.equal_on).not.toContain("M3");
    expect(by.M3.verdict).toBe("better");
  });
  it("lender loss (M4) and unresolved (M2b) are equal, as equal_on says", () => {
    for (const id of ["M4", "M2b"]) {
      expect(h.equal_on).toContain(id);
      expect(by[id].sq).toBe(by[id].gg);
      expect(by[id].verdict).toBe("equal");
    }
  });
  it("stuck at the reopen (M2a) is not better, as not_better_on says", () => {
    expect(h.not_better_on).toContain("M2a");
    expect(by.M2a.gg).toBeGreaterThan(by.M2a.sq);
    expect(by.M2a.verdict).toBe("not better");
  });
  it("every row's values are the JSON fields it names", () => {
    const j = JSON.parse(RAW);
    for (const r of rows) expect([r.sq, r.gg]).toEqual([j[r.src[0]], j[r.src[1]]]);
  });
  it("only rows whose values are strictly lower are called better", () => {
    for (const r of rows) expect(r.verdict === "better").toBe(r.gg < r.sq);
  });
});

describe("a claim the JSON cannot back fails the build", () => {
  const with_ = (nb: string[], eq: string[]) => ({ ...h, not_better_on: nb, equal_on: eq });
  it("values lower but the metric is listed as not better", () =>
    expect(() => verdictOf(with_(["M3"], []), "M3", 2, 1)).toThrow(/listed as "not better"/));
  it("values equal but the metric is in neither list", () => expect(() => verdictOf(with_([], []), "M4", 0, 0)).toThrow(/neither list/));
  it("values higher but the metric is in neither list", () => expect(() => verdictOf(with_([], []), "M2a", 0, 5)).toThrow(/neither list/));
  it("listed equal but values differ", () => expect(() => verdictOf(with_([], ["M2b"]), "M2b", 1, 2)).toThrow(/listed as "equal"/));
  it("listed in both", () => expect(() => verdictOf(with_(["M4"], ["M4"]), "M4", 0, 0)).toThrow(/both/));
});
