// Window, phase and boundary logic (F10 plan §5), mirroring BandRegistry (windowAt, phaseAt, nextWindowAfter) and
// OpeningCross (clearAt = crossEndsAt − settleBuffer; bid until clearAt; withdraw until resumeAt; enlist in
// [resumeAt, clearAt)). Pure: `t` is chain time (the read block's timestamp + the seconds since it was read).
import { et, utc } from "./format";

export interface Window {
  closureId: bigint;
  freezeStart: number;
  resumeAt: number;
  crossEndsAt: number;
}

export type Phase = "OPEN" | "FROZEN" | "RESUMING";
export const PHASES: readonly Phase[] = ["OPEN", "FROZEN", "RESUMING"]; // the contract's enum order

/** Number of windows with freezeStart <= t (BandRegistry._countStartedBy). */
function countStartedBy(ws: readonly Window[], t: number): number {
  let lo = 0;
  let hi = ws.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (ws[mid].freezeStart <= t) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

/** Index of the window containing t (freezeStart <= t < crossEndsAt), else null. */
export function windowAt(ws: readonly Window[], t: number): number | null {
  const n = countStartedBy(ws, t);
  if (n === 0) return null;
  return t < ws[n - 1].crossEndsAt ? n - 1 : null;
}

export function phaseAt(ws: readonly Window[], t: number): Phase {
  const i = windowAt(ws, t);
  if (i === null) return "OPEN";
  return t < ws[i].resumeAt ? "FROZEN" : "RESUMING";
}

export function nextWindowAfter(ws: readonly Window[], t: number): number | null {
  const n = countStartedBy(ws, t);
  return n < ws.length ? n : null;
}

/** The window a page shows: the current one, else the last that started (it has ended). */
export function displayWindow(ws: readonly Window[], t: number): { index: number; current: boolean } | null {
  const i = windowAt(ws, t);
  if (i !== null) return { index: i, current: true };
  const n = countStartedBy(ws, t);
  return n === 0 ? null : { index: n - 1, current: false };
}

export const clearAtOf = (w: Window, settleBuffer: number): number => w.crossEndsAt - settleBuffer;

export interface Boundary {
  name: "freeze" | "resume" | "clearAt" | "crossEndsAt";
  t: number;
  closureId?: bigint;
}

export const boundaries = (w: Window, settleBuffer: number): Boundary[] => [
  { name: "freeze", t: w.freezeStart },
  { name: "resume", t: w.resumeAt },
  { name: "clearAt", t: clearAtOf(w, settleBuffer) },
  { name: "crossEndsAt", t: w.crossEndsAt },
];

/** The next boundary strictly after t: inside a window, its next one; while OPEN, the next window's freeze. */
export function nextBoundary(ws: readonly Window[], settleBuffer: number, t: number): Boundary | null {
  const i = windowAt(ws, t);
  if (i !== null) return boundaries(ws[i], settleBuffer).find((b) => b.t > t) ?? null;
  const n = nextWindowAfter(ws, t);
  return n === null ? null : { name: "freeze", t: ws[n].freezeStart, closureId: ws[n].closureId };
}

export interface BidStateInput {
  windows: readonly Window[];
  settleBuffer: number;
  t: number;
  hasFirstBand: boolean; // BandRegistry.firstBandFor(asset, closureId).updatedAt != 0 (for the window at t)
  listed: boolean; // registry.isAsset && market.collateralConfig(asset).listed
}

const when = (t: number) => `${utc(t)} (${et(t)})`;

/** Whether the chain accepts a bid at t, with a plain reason when it does not (wallet checks are in lib/bid). */
export function biddingState(s: BidStateInput): { open: boolean; reason: string | null } {
  const i = windowAt(s.windows, s.t);
  if (i === null) {
    const n = nextWindowAfter(s.windows, s.t);
    if (n === null) {
      const last = s.windows.at(-1);
      return {
        open: false,
        reason:
          "No demo window is scheduled on the BandRegistry, so no cross is accepting bids." +
          (last ? ` The last window (${last.closureId}) ended ${when(last.crossEndsAt)}.` : ""),
      };
    }
    return {
      open: false,
      reason: `Window ${s.windows[n].closureId} is scheduled but not frozen yet: bids open at its freeze, ${when(s.windows[n].freezeStart)}.`,
    };
  }
  const w = s.windows[i];
  const clearAt = clearAtOf(w, s.settleBuffer);
  if (s.t >= clearAt) return { open: false, reason: `Bidding closed at clearAt, ${when(clearAt)}.` };
  if (!s.listed) return { open: false, reason: "This asset is not listed on the registry and the market." };
  if (!s.hasFirstBand)
    return { open: false, reason: `Window ${w.closureId} is frozen but has no band yet; the cross opens with the first band.` };
  return { open: true, reason: null };
}

export const withdrawOpen = (w: Window, t: number): boolean => t < w.resumeAt;
export const enlistOpen = (w: Window, settleBuffer: number, t: number): boolean =>
  t >= w.resumeAt && t < clearAtOf(w, settleBuffer);
