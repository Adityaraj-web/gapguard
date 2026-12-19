import { describe, expect, it } from "vitest";
import { M3_ROWS } from "@/generated/m3_per_closure";
import { HEADLINE_JSON } from "@/generated/headline";
import { selectM3 } from "@/lib/m3";

const RAW = JSON.parse(HEADLINE_JSON);
type Row = readonly [string, number, number];

describe("selectM3: the drawn closures are the n largest by max(status quo, Gapguard)", () => {
  it("picks by the larger of the two costs, not by status quo alone", () => {
    const rows: Row[] = [
      ["a", 10, 1],
      ["b", 1, 50], // Gapguard costs more: must be drawn although its status-quo cost is the lowest
      ["c", 5, 5],
      ["d", 2, 2],
    ];
    const s = selectM3(rows, 2);
    expect(s.drawn.map((r) => r[0])).toEqual(["b", "a"]);
    expect(s.rest.map((r) => r[0]).sort()).toEqual(["c", "d"]);
  });
  it("ties on the larger cost are ordered by closure id, so the selection is deterministic", () => {
    const s = selectM3([["z", 3, 0], ["y", 0, 3], ["x", 3, 3]], 2);
    expect(s.drawn.map((r) => r[0])).toEqual(["x", "y"]);
  });
  it("counts Gapguard above, status quo above and equal over all rows", () => {
    const s = selectM3([["a", 1, 2], ["b", 2, 1], ["c", 3, 1], ["d", 4, 4]], 1);
    expect([s.ggAbove, s.sqAbove, s.equal]).toEqual([1, 2, 1]);
  });
  it("on the real data: every drawn closure's max is ≥ every not-drawn closure's max", () => {
    const s = selectM3(M3_ROWS, 20);
    const m = (r: Row) => Math.max(r[1], r[2]);
    expect(s.drawn).toHaveLength(20);
    expect(s.rest).toHaveLength(M3_ROWS.length - 20);
    expect(Math.min(...s.drawn.map(m))).toBeGreaterThanOrEqual(Math.max(...s.rest.map(m)));
    expect(s.ggAbove + s.sqAbove + s.equal).toBe(M3_ROWS.length);
  });
  it("on the real data: drawn + not-drawn sums equal headline G (status quo) and H (Gapguard)", () => {
    const s = selectM3(M3_ROWS, 20);
    const sum = (rs: readonly Row[], i: 1 | 2) => rs.reduce((a, r) => a + r[i], 0);
    expect(Math.abs(sum(s.drawn, 1) + s.restSq - RAW.G_sq_borrower_cost_usd)).toBeLessThan(1e-6);
    expect(Math.abs(sum(s.drawn, 2) + s.restGg - RAW.H_gg_borrower_cost_usd)).toBeLessThan(1e-6);
    expect(Math.abs(s.restSq - sum(s.rest, 1))).toBeLessThan(1e-9);
    expect(Math.abs(s.restGg - sum(s.rest, 2))).toBeLessThan(1e-9);
  });
});
