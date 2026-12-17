import { describe, expect, it } from "vitest";
import {
  type Window, windowAt, phaseAt, nextWindowAfter, displayWindow, boundaries, nextBoundary, biddingState,
  withdrawOpen, enlistOpen, clearAtOf,
} from "@/lib/schedule";

// The four demo windows on BandRegistry (diag_f10_public_rpc.py, 2026-12-17; 90000003 abandoned, DEMO.md dev. 6)
const W: Window[] = [
  { closureId: 90000001n, freezeStart: 1797497813, resumeAt: 1797499013, crossEndsAt: 1797500213 },
  { closureId: 90000002n, freezeStart: 1797503471, resumeAt: 1797504671, crossEndsAt: 1797505871 },
  { closureId: 90000003n, freezeStart: 1797506834, resumeAt: 1797508034, crossEndsAt: 1797509234 },
  { closureId: 90000004n, freezeStart: 1797515442, resumeAt: 1797516642, crossEndsAt: 1797517842 },
];
const SB = 600;

describe("windowAt / phaseAt mirror BandRegistry (freezeStart <= t < crossEndsAt; FROZEN until resumeAt)", () => {
  const w = W[1];
  it.each([
    [w.freezeStart - 1, null, "OPEN"],
    [w.freezeStart, 1, "FROZEN"],
    [w.resumeAt - 1, 1, "FROZEN"],
    [w.resumeAt, 1, "RESUMING"],
    [w.crossEndsAt - 1, 1, "RESUMING"],
    [w.crossEndsAt, null, "OPEN"],
  ])("t=%i → window %s, %s", (t, idx, ph) => {
    expect(windowAt(W, t)).toBe(idx);
    expect(phaseAt(W, t)).toBe(ph);
  });
  it("no windows → OPEN", () => {
    expect(windowAt([], 5)).toBeNull();
    expect(phaseAt([], 5)).toBe("OPEN");
  });
  it("nextWindowAfter: first window with freezeStart > t", () => {
    expect(nextWindowAfter(W, W[0].crossEndsAt)).toBe(1);
    expect(nextWindowAfter(W, W[3].freezeStart)).toBeNull();
    expect(nextWindowAfter(W, 0)).toBe(0);
  });
});

describe("displayWindow: the current window, else the last one that ended", () => {
  it("idle after 90000004 → last ended, not current", () =>
    expect(displayWindow(W, 1797530103)).toEqual({ index: 3, current: false }));
  it("inside a window → current", () => expect(displayWindow(W, W[2].resumeAt)).toEqual({ index: 2, current: true }));
  it("before any window → none", () => expect(displayWindow(W, 1)).toBeNull());
});

describe("boundaries and countdown", () => {
  const w = W[3];
  it("clearAt = crossEndsAt − settleBuffer", () => expect(clearAtOf(w, SB)).toBe(w.crossEndsAt - 600));
  it("four boundaries in order", () =>
    expect(boundaries(w, SB).map((b) => b.name)).toEqual(["freeze", "resume", "clearAt", "crossEndsAt"]));
  it("next boundary is the first strictly after t", () => {
    expect(nextBoundary(W, SB, w.freezeStart)?.name).toBe("resume");
    expect(nextBoundary(W, SB, w.resumeAt + 1)?.name).toBe("clearAt");
    expect(nextBoundary(W, SB, w.crossEndsAt - 600)?.name).toBe("crossEndsAt");
  });
  it("OPEN with a scheduled window → its freeze; idle with none → null", () => {
    expect(nextBoundary(W, SB, W[0].crossEndsAt + 10)).toEqual({ name: "freeze", t: W[1].freezeStart, closureId: 90000002n });
    expect(nextBoundary(W, SB, W[3].crossEndsAt)).toBeNull();
  });
});

describe("biddingState (OpeningCross.bid: current window, first band exists, t < clearAt, asset listed)", () => {
  const w = W[1];
  const base = { windows: W, settleBuffer: SB, hasFirstBand: true, listed: true };
  it("idle testnet → no window scheduled", () => {
    const s = biddingState({ ...base, t: 1797530103 });
    expect(s.open).toBe(false);
    expect(s.reason).toMatch(/^No demo window is scheduled/);
  });
  it("before freeze of a scheduled window → not yet frozen", () => {
    const s = biddingState({ ...base, t: w.freezeStart - 30 });
    expect(s).toMatchObject({ open: false });
    expect(s.reason).toMatch(/not frozen yet/);
  });
  it("frozen without a first band → no band yet", () => {
    const s = biddingState({ ...base, t: w.freezeStart + 5, hasFirstBand: false });
    expect(s.reason).toMatch(/no band yet/);
  });
  it("frozen with a band → open", () => expect(biddingState({ ...base, t: w.freezeStart + 5 })).toEqual({ open: true, reason: null }));
  it("RESUMING before clearAt → still open (bids allowed until clearAt)", () =>
    expect(biddingState({ ...base, t: clearAtOf(w, SB) - 1 }).open).toBe(true));
  it("at clearAt → closed", () => {
    const s = biddingState({ ...base, t: clearAtOf(w, SB) });
    expect(s.open).toBe(false);
    expect(s.reason).toMatch(/Bidding closed at clearAt/);
  });
  it("asset not listed", () => expect(biddingState({ ...base, t: w.freezeStart + 5, listed: false }).reason).toMatch(/not listed/));
});

describe("withdraw and enlist windows", () => {
  const w = W[1];
  it("withdraw only before resumeAt", () => {
    expect(withdrawOpen(w, w.resumeAt - 1)).toBe(true);
    expect(withdrawOpen(w, w.resumeAt)).toBe(false);
  });
  it("enlist in [resumeAt, clearAt)", () => {
    expect(enlistOpen(w, SB, w.resumeAt - 1)).toBe(false);
    expect(enlistOpen(w, SB, w.resumeAt)).toBe(true);
    expect(enlistOpen(w, SB, clearAtOf(w, SB))).toBe(false);
  });
});
