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

// ---- the strip as drawn: one model for the generic weekend (every page's masthead) and for the real window (/weekend)

export interface StripTick {
  name: string;
  /** Position, 0–100 % of the strip. */
  at: number;
  label: string;
  /** Label alignment class: freeze (starts at its tick), mid / late (centred, hidden below 1100 px), resume (starts at
   *  its tick, ends at it below 1100 px), end (ends at its tick). */
  cls: "freeze" | "mid" | "late" | "resume" | "end";
}
export interface StripModel {
  band: { from: number; to: number };
  bandLabel: string;
  ticks: StripTick[];
  key: string;
  desc: string;
  /** Chain time now, 0–100 %, when it falls on the strip. */
  now: number | null;
  /** Points on the line, 0–100 % (/timeline: one per step). */
  marks?: { name: string; at: number }[];
}

const toPct = (h: number) => (h / STRIP_HOURS) * 100;

/** The typical weekend in ET: the freeze and F02's four checkpoints. */
export function weekendStrip(): StripModel {
  return {
    band: { from: toPct(FREEZE.from), to: toPct(FREEZE.to) },
    bandLabel: FREEZE_LABEL,
    ticks: TICKS.map((t) => ({ name: t.name, at: toPct(t.h), label: tickLabel(t), cls: t.name })),
    key: TICKS_KEY,
    desc: STRIP_DESC,
    now: null,
  };
}

const hm = (ts: number) => new Date(ts * 1000).toISOString().slice(11, 16);

export interface StripWindow {
  closureId: bigint;
  freezeStart: number;
  resumeAt: number;
  crossEndsAt: number;
}

/** What /timeline changes: a past window named as itself, its source, and a mark per step. */
export interface StripOptions {
  label: string;
  source: string;
  marks: { name: string; t: number }[];
}

/** A demo window on testnet time, in UTC: frozen from freezeStart to resumeAt (hatched), with its boundaries as ticks
 *  (clearAt only when the settle buffer was read) and the chain's time now. `current` false labels it as the last
 *  window. Padding: a quarter of the window on each side (room for the key before the freeze tick). */
export function windowStrip(w: StripWindow, settleBuffer: number | null, t: number, current: boolean, o?: StripOptions): StripModel {
  const pad = Math.max(60, Math.round((w.crossEndsAt - w.freezeStart) / 4));
  const a = w.freezeStart - pad;
  const b = w.crossEndsAt + pad;
  const at = (x: number) => ((x - a) / (b - a)) * 100;
  const clearAt = settleBuffer === null ? null : w.crossEndsAt - settleBuffer;
  const ticks: StripTick[] = [
    { name: "freeze", at: at(w.freezeStart), label: `freeze ${hm(w.freezeStart)}`, cls: "freeze" },
    { name: "resume", at: at(w.resumeAt), label: `resume ${hm(w.resumeAt)}`, cls: "mid" },
    ...(clearAt === null ? [] : [{ name: "clearAt", at: at(clearAt), label: `clearAt ${hm(clearAt)}`, cls: "late" as const }]),
    { name: "cross ends", at: at(w.crossEndsAt), label: `cross ends ${hm(w.crossEndsAt)}`, cls: "end" },
  ];
  const which = o?.label ?? (current ? "Demo window" : "Last demo window");
  return {
    band: { from: at(w.freezeStart), to: at(w.resumeAt) },
    bandLabel: `${o || current ? "window" : "last window"} ${w.closureId} · oracle frozen ${hm(w.freezeStart)} → ${hm(w.resumeAt)} UTC`,
    ticks,
    key: "testnet time (UTC)",
    desc:
      `${which} ${w.closureId} on Robinhood Chain testnet, ${o?.source ?? "read from the BandRegistry"}, in UTC: oracle frozen ` +
      `${hm(w.freezeStart)} → ${hm(w.resumeAt)} (hatched); ${ticks.map((x) => x.label).join(", ")}.` +
      (t >= a && t <= b ? ` Chain time now ${hm(t)}.` : ""),
    now: t >= a && t <= b ? at(t) : null,
    ...(o && { marks: o.marks.map((m) => ({ name: m.name, at: at(m.t) })) }),
  };
}
