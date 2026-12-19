// The first-screen scorecard on / (owner's design review, 2026-12-18): status quo vs Gapguard per measure, one verdict
// word each. Every measure here is a loss (USD summed over the replayed closures), so lower is better. The verdict
// is derived from the two values and must agree with headline.json's own lists: "not better" exactly when the metric
// is in not_better_on, "equal" exactly when it is in equal_on, and "better" only when Gapguard's value is strictly
// lower and the metric is in neither list. Any disagreement throws, so `next build` fails rather than print a claim
// the JSON does not back (test/unit/scorecard.test.ts).
import type { Headline } from "./headline";

export type Verdict = "better" | "equal" | "not better";

export interface ScoreRow {
  id: "M3" | "M4" | "M2b" | "M2a";
  measure: string;
  plain: string;
  sq: number;
  gg: number;
  src: [string, string];
  verdict: Verdict;
}

export function verdictOf(h: Headline, id: string, sq: number, gg: number): Verdict {
  const listedWorse = h.not_better_on.includes(id);
  const listedEqual = h.equal_on.includes(id);
  const fromValues: Verdict = gg < sq ? "better" : gg === sq ? "equal" : "not better";
  const fromLists: Verdict | null = listedWorse ? "not better" : listedEqual ? "equal" : null;
  if (listedWorse && listedEqual) throw new Error(`headline.json: ${id} is in both not_better_on and equal_on`);
  if (fromLists === null && fromValues !== "better")
    throw new Error(`headline.json: ${id} is in neither list, but its values say "${fromValues}" (sq ${sq}, gg ${gg})`);
  if (fromLists !== null && fromLists !== fromValues)
    throw new Error(`headline.json: ${id} is listed as "${fromLists}", but its values say "${fromValues}" (sq ${sq}, gg ${gg})`);
  return fromValues;
}

export function scoreRows(h: Headline): ScoreRow[] {
  const r = (id: ScoreRow["id"], measure: string, plain: string, sqF: keyof Headline, ggF: keyof Headline): ScoreRow => {
    const sq = h[sqF] as number;
    const gg = h[ggF] as number;
    return { id, measure, plain, sq, gg, src: [sqF, ggF], verdict: verdictOf(h, id, sq, gg) };
  };
  return [
    r("M3", "Borrower cost", "what borrowers lose to liquidation", "G_sq_borrower_cost_usd", "H_gg_borrower_cost_usd"),
    r("M4", "Lender loss", "bad debt left with no collateral", "I_sq_bad_debt_usd", "J_gg_bad_debt_usd"),
    r("M2b", "Unresolved after the open", "liquidatable debt still open an hour after the market opens", "C_sq_unresolved_usd", "D_gg_unresolved_usd"),
    r("M2a", "Stuck at the reopen", "liquidatable debt nobody resolves when the oracle reopens", "A_sq_stuck_at_resume_usd", "B_gg_stuck_at_resume_usd"),
  ];
}
