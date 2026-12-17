// The F08 headline view model (F10 plan §5, D-006, D-025). Every string is built from headline.json fields with the
// same code paths as py/src/gapguard/replay/report.py (headline_sentence and the summary bullets), so the page says
// exactly what REPORT.md says. The text is markdown-lite: **bold** and `code` (rendered by components/Md).
import { money, intGroup } from "./format";
import { missingFields } from "./headline-schema";

export interface Headline {
  label: string;
  data_manifest_sha256: string;
  git_commit: string;
  primary_run_id: string;
  positions_block: number;
  n_closures: number;
  A_sq_stuck_at_resume_usd: number;
  B_gg_stuck_at_resume_usd: number;
  C_sq_unresolved_usd: number;
  D_gg_unresolved_usd: number;
  E_sq_worst_closure_stuck: [string | null, number];
  F_gg_worst_closure_stuck: [string | null, number];
  G_sq_borrower_cost_usd: number;
  H_gg_borrower_cost_usd: number;
  I_sq_bad_debt_usd: number;
  J_gg_bad_debt_usd: number;
  K_capacity_removed_usd_per_weekend: { mean: number; min: number; max: number; p5: number; p95: number };
  M1_liquidatable_usd: number;
  floor_blocked: {
    closures: number;
    crosses: number;
    gg_minus_sq: { m2a_usd: number; m2b_usd: number; m3_usd: number; m4_usd: number };
  };
  not_better_on: string[];
  equal_on: string[];
  real_weekends: {
    n: number;
    closures_with_eligible: number;
    run_id: string;
    sq_m1_usd: number;
    sq_m2a_usd: number;
    gg_m2a_usd: number;
    sq_m3_usd: number;
    gg_m3_usd: number;
    sq_m4_usd: number;
    gg_m4_usd: number;
  };
  run_ids: Record<string, string>;
}

/** Strict parse: throws naming every missing field, so `next build` fails (plan §3). */
export function parseHeadline(text: string): Headline {
  const j = JSON.parse(text);
  const miss = missingFields(j);
  if (miss.length) throw new Error(`headline.json: missing field(s) the site renders: ${miss.join(", ")}`);
  return j as Headline;
}

const METRIC_SHORT: Record<string, string> = { m2a_usd: "M2a", m2b_usd: "M2b", m3_usd: "M3", m4_usd: "M4" };

/** report.py headline_sentence(h) + the " (run `…`)" suffix REPORT.md adds. */
export function headlineSentence(h: Headline): string {
  const worse = h.not_better_on.join("; ") || "none";
  const k = h.K_capacity_removed_usd_per_weekend;
  return (
    `${h.label}: applying the ${h.n_closures} weekend and holiday gaps of 2015–2026 to today's Aave V4 positions ` +
    `(Base block ${intGroup(h.positions_block)}) and today's measured pool depth, **${money(h.A_sq_stuck_at_resume_usd)}** ` +
    `of liquidatable debt would have been stuck at the reopen under the status quo, against ` +
    `**${money(h.B_gg_stuck_at_resume_usd)}** with Gapguard's opening cross (pool-arbitrage demand only, m = 1), ` +
    `and **${money(h.C_sq_unresolved_usd)}** vs **${money(h.D_gg_unresolved_usd)}** unresolved after the open, ` +
    `summed over all closures (worst closure **${money(h.E_sq_worst_closure_stuck[1])}** vs ` +
    `**${money(h.F_gg_worst_closure_stuck[1])}**). This is a model: 48 of 51 real liquidations through F01 were ` +
    `on weekdays. Borrowers would have paid **${money(h.G_sq_borrower_cost_usd)}** vs ` +
    `**${money(h.H_gg_borrower_cost_usd)}** in liquidation cost, lenders would have lost ` +
    `**${money(h.I_sq_bad_debt_usd)}** vs **${money(h.J_gg_bad_debt_usd)}**, and risk mode removes ` +
    `**${money(k.mean)}** of borrowing capacity on frozen prices per weekend (mean; min–max ` +
    `${money(k.min)}–${money(k.max)}, P5–P95 ${money(k.p5)}–${money(k.p95)}). ` +
    `Gapguard is not better on: **${worse}**. (run \`${h.primary_run_id}\`)`
  );
}

export const equalLine = (h: Headline): string => `- Equal in both worlds: ${h.equal_on.join(", ")}.`;

export function realWeekendsLine(h: Headline): string {
  const rw = h.real_weekends;
  return (
    `- Real weekends since launch (run \`${rw.run_id}\`, reported separately, not part of the replay): ` +
    `${rw.n} closures, ${rw.closures_with_eligible} with eligible positions; liquidatable ` +
    `${money(rw.sq_m1_usd)}; stuck at resume ${money(rw.sq_m2a_usd)} (status quo) vs ` +
    `${money(rw.gg_m2a_usd)} (Gapguard); bad debt ${money(rw.sq_m4_usd)} vs ` +
    `${money(rw.gg_m4_usd)}.`
  );
}

export function floorBlockedLine(h: Headline): string {
  const fb = h.floor_blocked;
  const parts = Object.entries(fb.gg_minus_sq).map(
    ([m, v]) => `${METRIC_SHORT[m] ?? m} ${v > 0 ? "+" : ""}${money(v)}`,
  );
  return (
    `- Floor-blocked crosses (lots enlisted, freeze-band floor above P_resume, nothing sells; D-022): ` +
    `${fb.crosses} crosses in ${fb.closures} closures; Gapguard − status quo there: ${parts.join(", ")}.`
  );
}

export type Tag = "not better" | "equal" | null;

export interface MetricRow {
  id: "M1" | "M2a" | "M2b" | "M3" | "M4";
  name: string;
  definition: string;
  sq: number;
  gg: number;
  src: [string, string];
  tag: Tag;
}

/** The tag only as headline.json gives it: listed in not_better_on (exactly, as a metric id) or equal_on. */
function tagOf(h: Headline, id: string): Tag {
  if (h.not_better_on.includes(id)) return "not better";
  if (h.equal_on.includes(id)) return "equal";
  return null;
}

export function metricRows(h: Headline): MetricRow[] {
  const r = (
    id: MetricRow["id"], name: string, definition: string, sqF: keyof Headline, ggF: keyof Headline,
  ): MetricRow => ({
    id, name, definition, sq: h[sqF] as number, gg: h[ggF] as number, src: [sqF, ggF], tag: id === "M1" ? null : tagOf(h, id),
  });
  return [
    r("M1", "Liquidatable debt at resume", "Debt under HF 1 when the oracle reopens, summed over all closures (context: the same in both worlds).",
      "M1_liquidatable_usd", "M1_liquidatable_usd"),
    r("M2a", "Stuck at resume", "Liquidatable debt nobody resolves at the reopen.", "A_sq_stuck_at_resume_usd", "B_gg_stuck_at_resume_usd"),
    r("M2b", "Unresolved after the open", "Debt still liquidatable and unresolved one hour after the market open.",
      "C_sq_unresolved_usd", "D_gg_unresolved_usd"),
    r("M3", "Borrower cost", "What borrowers lose to liquidation (bonus and fee), summed over all closures.",
      "G_sq_borrower_cost_usd", "H_gg_borrower_cost_usd"),
    r("M4", "Bad debt", "Lender loss: debt left with no collateral behind it.", "I_sq_bad_debt_usd", "J_gg_bad_debt_usd"),
  ];
}

export const m5Row = (h: Headline) => ({ ...h.K_capacity_removed_usd_per_weekend });

export const provenance = (h: Headline) => ({
  label: `${h.label} · a model`,
  source: "py/results/f08/headline.json",
  runId: h.primary_run_id,
  git: h.git_commit,
  manifest: h.data_manifest_sha256,
  positionsBlock: intGroup(h.positions_block),
  realWeekendsRunId: h.real_weekends.run_id,
});
