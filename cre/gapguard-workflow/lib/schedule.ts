// Closure schedule lookup (D-015): the phase comes from the bundled schedule, never from a time-zone database.
// All times are unix seconds, converted from ISO at sync time (scripts/sync.ts), so the WASM never parses dates.
import type { Hex } from "viem";
import { selectCheckpoint } from "./bandmath";
import { encodeWindows as encode } from "./report";

export type Closure = {
  id: string; // py closure_id, e.g. 2026-12-04_2026-12-07
  closureId: number; // yyyymmdd of d_prev (contracts/test/utils/Schedule.sol)
  freezeStart: number;
  resumeAt: number;
  crossEndsAt: number;
  hlCloseAt: number; // HL_close = d_prev 16:00 ET (research/spike/src/spike/timeutil.py hl_reference_times)
  checkpoints: { name: string; t: number }[];
};

export type Phase = "OPEN" | "FROZEN" | "RESUMING";

/** Cron slots (Q5): :05 (band; enlist after the reopen) and :52 (CLEAR). With crossEndsAt = resumeAt + 60 min,
 *  :52 lies in [clearAt, crossEndsAt) iff settleBuffer ≥ 480 s, and :05 < clearAt iff settleBuffer < 3300 s. */
export const SLOT_MINUTES = [5, 52] as const;

/** Types.sol:153: checkpoint 0 freeze, 1 mid, 2 late, 3 resume (255 fallback-only is never sent by F07). */
export const CHECKPOINT_INDEX: Record<string, number> = { freeze: 0, mid: 1, late: 2, resume: 3 };

/** The closure whose window [freezeStart, crossEndsAt) contains `at`, else null. */
export function closureAt(schedule: readonly Closure[], at: number): Closure | null {
  for (const c of schedule) {
    if (c.freezeStart <= at && at < c.crossEndsAt) return c;
  }
  return null;
}

/** Same rule as BandRegistry.phaseAt: OPEN outside a window, FROZEN before resumeAt, else RESUMING. */
export function phaseAt(schedule: readonly Closure[], at: number): { phase: Phase; closure: Closure | null } {
  const c = closureAt(schedule, at);
  if (c === null) return { phase: "OPEN", closure: null };
  return { phase: at < c.resumeAt ? "FROZEN" : "RESUMING", closure: c };
}

/** The F03 checkpoint in force at `at` (band.select_checkpoint), or null outside [freezeStart, resumeAt). */
export function checkpointAt(c: Closure, at: number): string | null {
  return selectCheckpoint(c.checkpoints, c.freezeStart, c.resumeAt, at);
}

export function encodeWindows(schedule: readonly Closure[]): Hex {
  return encode(schedule.map((c) => ({ closureId: c.closureId, freezeStart: c.freezeStart, resumeAt: c.resumeAt, crossEndsAt: c.crossEndsAt })));
}
