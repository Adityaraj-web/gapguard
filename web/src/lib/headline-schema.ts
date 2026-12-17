// The headline.json fields the site renders (F10 plan §3, §5). No imports: scripts/sync.ts loads this file with
// plain `node` (type stripping), and lib/headline.ts parses with it at build time, so a missing field fails both.

export const HEADLINE_NUMBER_FIELDS = [
  "A_sq_stuck_at_resume_usd",
  "B_gg_stuck_at_resume_usd",
  "C_sq_unresolved_usd",
  "D_gg_unresolved_usd",
  "G_sq_borrower_cost_usd",
  "H_gg_borrower_cost_usd",
  "I_sq_bad_debt_usd",
  "J_gg_bad_debt_usd",
  "M1_liquidatable_usd",
  "n_closures",
  "positions_block",
] as const;

export const HEADLINE_STRING_FIELDS = ["label", "data_manifest_sha256", "git_commit", "primary_run_id"] as const;

export const HEADLINE_REQUIRED: readonly string[] = [
  ...HEADLINE_NUMBER_FIELDS,
  ...HEADLINE_STRING_FIELDS,
  "E_sq_worst_closure_stuck",
  "F_gg_worst_closure_stuck",
  "K_capacity_removed_usd_per_weekend.mean",
  "K_capacity_removed_usd_per_weekend.min",
  "K_capacity_removed_usd_per_weekend.max",
  "K_capacity_removed_usd_per_weekend.p5",
  "K_capacity_removed_usd_per_weekend.p95",
  "floor_blocked.closures",
  "floor_blocked.crosses",
  "floor_blocked.gg_minus_sq.m2a_usd",
  "floor_blocked.gg_minus_sq.m2b_usd",
  "floor_blocked.gg_minus_sq.m3_usd",
  "floor_blocked.gg_minus_sq.m4_usd",
  "not_better_on",
  "equal_on",
  "real_weekends.n",
  "real_weekends.closures_with_eligible",
  "real_weekends.run_id",
  "real_weekends.sq_m1_usd",
  "real_weekends.sq_m2a_usd",
  "real_weekends.gg_m2a_usd",
  "real_weekends.sq_m3_usd",
  "real_weekends.gg_m3_usd",
  "real_weekends.sq_m4_usd",
  "real_weekends.gg_m4_usd",
];

/** Paths in `required` that are missing (undefined or null) in `obj`. */
export function missingFields(obj: unknown, required: readonly string[] = HEADLINE_REQUIRED): string[] {
  const out: string[] = [];
  for (const path of required) {
    let v: unknown = obj;
    for (const k of path.split(".")) v = v && typeof v === "object" ? (v as Record<string, unknown>)[k] : undefined;
    if (v === undefined || v === null) out.push(path);
  }
  return out;
}
