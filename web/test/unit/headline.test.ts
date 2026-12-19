import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { HEADLINE_JSON } from "@/generated/headline";
import {
  parseHeadline, headlineSentence, equalLine, realWeekendsLine, floorBlockedLine, metricRows, m5Row, provenance,
} from "@/lib/headline";
import { money } from "@/lib/format";
import { M3_ROWS, M3_SOURCE } from "@/generated/m3_per_closure";

const REPORT = readFileSync(new URL("../../../py/results/f08/REPORT.md", import.meta.url), "utf8").split("\n");
const RAW = JSON.parse(HEADLINE_JSON);
const h = parseHeadline(HEADLINE_JSON);

describe("headline text equals REPORT.md (built from headline.json fields, not typed by hand)", () => {
  it("executive summary sentence = REPORT line 7", () => expect(headlineSentence(h)).toBe(REPORT[6]));
  it("equal-on line = REPORT line 9", () => expect(equalLine(h)).toBe(REPORT[8]));
  it("real-weekends line = REPORT line 10", () => expect(realWeekendsLine(h)).toBe(REPORT[9]));
  it("floor-blocked line = REPORT line 11", () => expect(floorBlockedLine(h)).toBe(REPORT[10]));
  it("says plainly Gapguard is not better on M2a, with the floor-blocked closures", () => {
    expect(headlineSentence(h)).toContain(
      "Gapguard is not better on: **M2a; M2a in the 7 closures with floor-blocked crosses (+$101.2k)**");
    expect(headlineSentence(h)).toContain("48 of 51 real liquidations through F01 were on weekdays");
  });
});

describe("metric rows", () => {
  const rows = metricRows(h);
  const by = Object.fromEntries(rows.map((r) => [r.id, r]));
  it("M1, M2a, M2b, M3, M4 side by side, in order", () => expect(rows.map((r) => r.id)).toEqual(["M1", "M2a", "M2b", "M3", "M4"]));
  it("every number equals headline.json", () => {
    expect([by.M2a.sq, by.M2a.gg]).toEqual([RAW.A_sq_stuck_at_resume_usd, RAW.B_gg_stuck_at_resume_usd]);
    expect([by.M2b.sq, by.M2b.gg]).toEqual([RAW.C_sq_unresolved_usd, RAW.D_gg_unresolved_usd]);
    expect([by.M3.sq, by.M3.gg]).toEqual([RAW.G_sq_borrower_cost_usd, RAW.H_gg_borrower_cost_usd]);
    expect([by.M4.sq, by.M4.gg]).toEqual([RAW.I_sq_bad_debt_usd, RAW.J_gg_bad_debt_usd]);
    expect([by.M1.sq, by.M1.gg]).toEqual([RAW.M1_liquidatable_usd, RAW.M1_liquidatable_usd]);
  });
  it("each row names its headline.json source fields", () => {
    expect(by.M2a.src).toEqual(["A_sq_stuck_at_resume_usd", "B_gg_stuck_at_resume_usd"]);
    expect(by.M4.src).toEqual(["I_sq_bad_debt_usd", "J_gg_bad_debt_usd"]);
  });
  it("tags come only from not_better_on and equal_on", () => {
    expect(by.M2a.tag).toBe("not better");
    expect(by.M2b.tag).toBe("equal");
    expect(by.M4.tag).toBe("equal");
    expect(by.M3.tag).toBeNull(); // the JSON has no better_on: no claim
    expect(by.M1.tag).toBeNull();
  });
  it("tags follow the arrays, not the numbers", () => {
    const alt = parseHeadline(JSON.stringify({ ...RAW, not_better_on: ["M3"], equal_on: [] }));
    const r = Object.fromEntries(metricRows(alt).map((x) => [x.id, x]));
    expect([r.M2a.tag, r.M2b.tag, r.M3.tag]).toEqual([null, null, "not better"]);
  });
  it("M5: mean, min–max, P5–P95 per weekend", () => {
    const m = m5Row(h);
    expect(m.mean).toBe(RAW.K_capacity_removed_usd_per_weekend.mean);
    expect([m.min, m.max, m.p5, m.p95].map(money)).toEqual(["$403.9k", "$456.9k", "$444.8k", "$449.2k"]);
  });
});

describe("provenance", () => {
  it("label, run, git, manifest, positions block", () => {
    const p = provenance(h);
    expect(p.label).toBe("Labelled historical replay · a model");
    expect(p.runId).toBe("c037b1e82e18");
    expect(p.git).toBe("2cb96cb");
    expect(p.manifest).toBe(RAW.data_manifest_sha256);
    expect(p.positionsBlock).toBe("69,234,122");
    expect(p.source).toBe("py/results/f08/headline.json");
    expect(p.realWeekendsRunId).toBe("92117fb492c9");
  });
});

describe("a missing field fails the build", () => {
  for (const f of ["B_gg_stuck_at_resume_usd", "not_better_on", "real_weekends", "floor_blocked"]) {
    it(`without ${f}`, () => {
      const bad = { ...RAW };
      delete bad[f];
      expect(() => parseHeadline(JSON.stringify(bad))).toThrow(f);
    });
  }
  it("a nested field too", () => {
    const bad = structuredClone(RAW);
    delete bad.K_capacity_removed_usd_per_weekend.p95;
    expect(() => parseHeadline(JSON.stringify(bad))).toThrow("K_capacity_removed_usd_per_weekend.p95");
  });
});

describe("M3 extract (chart data)", () => {
  it("244 closures with eligible positions of 653", () => {
    expect(M3_ROWS.length).toBe(244);
    expect(M3_SOURCE.closuresTotal).toBe(RAW.n_closures);
    expect(M3_SOURCE.runId).toBe(RAW.primary_run_id);
  });
  it("sums equal headline G and H", () => {
    const sq = M3_ROWS.reduce((a, r) => a + r[1], 0);
    const gg = M3_ROWS.reduce((a, r) => a + r[2], 0);
    expect(Math.abs(sq - RAW.G_sq_borrower_cost_usd)).toBeLessThan(1e-6);
    expect(Math.abs(gg - RAW.H_gg_borrower_cost_usd)).toBeLessThan(1e-6);
    expect([money(sq), money(gg)]).toEqual(["$8.0k", "$5.3k"]);
  });
  it("sorted by status-quo cost, largest first (REPORT chart 1)", () => {
    for (let i = 1; i < M3_ROWS.length; i++) expect(M3_ROWS[i - 1][1]).toBeGreaterThanOrEqual(M3_ROWS[i][1]);
    expect(M3_ROWS[0][0]).toBe("2020-03-13_2020-03-16");
  });
});
