// The masthead's rule: one weekend gap, Fri 12:00 → Mon 04:00 ET (64 hours), with the equity-oracle freeze
// Fri 20:00 → Sun 20:00 ET (docs/CONTEXT.md) and the four band checkpoints as ticks. Checkpoint wall-clock times are
// F02's definitions, py/src/gapguard/data/closures.py:22 (freeze d_prev 20:00, mid d_prev+1 20:00, late resume day
// 12:00, resume resume day 19:59, all ET); test/unit/gapstrip.test.ts checks them against every weekend closure in
// py/schedule/closures_upcoming.json, converted to New York time.
export interface Tick {
  name: "freeze" | "mid" | "late" | "resume";
  /** Hours after the strip's start, Fri 12:00 ET. */
  h: number;
  /** Day and ET wall-clock time, as the schedule gives it. */
  when: string;
}

export const STRIP_HOURS = 64;
export const STRIP_START = "Fri 12:00 ET";
/** The oracle freeze itself (CONTEXT): prices stop at Fri 20:00 ET and the oracle resumes at Sun 20:00 ET. This is
 *  not a checkpoint: the last checkpoint, "resume", is one minute earlier (Sun 19:59), as F02 defines it. */
export const FREEZE = { from: 8, to: 56, fromWhen: "Fri 20:00", toWhen: "Sun 20:00" } as const;
export const FREEZE_LABEL = `equity oracles frozen ${FREEZE.fromWhen} → ${FREEZE.toWhen} ET`;
export const TICKS: readonly Tick[] = [
  { name: "freeze", h: 8, when: "Fri 20:00" },
  { name: "mid", h: 32, when: "Sat 20:00" },
  { name: "late", h: 48, when: "Sun 12:00" },
  { name: "resume", h: 55 + 59 / 60, when: "Sun 19:59" },
];

/** A tick's label: F02's checkpoint name and its ET day and time, nothing else. */
export const tickLabel = (t: Tick): string => `${t.name} ${t.when}`;
export const TICKS_KEY = "checkpoints (ET)";

/** Position on the strip as a percentage of its width. */
export const pct = (h: number): string => `${((h / STRIP_HOURS) * 100).toFixed(3)}%`;

export const STRIP_DESC =
  `A weekend from ${STRIP_START} to Mon 04:00 ET. Equity oracle prices are frozen from ${FREEZE.fromWhen} to ` +
  `${FREEZE.toWhen} ET (hatched); band checkpoints (ET): ${TICKS.map(tickLabel).join(", ")}.`;
