// What the /cross page needs beyond the raw reads: the cross's terms (from the cross once opened, otherwise exactly
// what OpeningCross._open will fix from the window's first band and the market's collateral config), the bid form's
// tick choices, and an "if it cleared now" preview from the book on chain.
import { floorPrice, MODE, solve, tickSize, tickPrice, unitFactor, MAX_TICKS, type Solved } from "./cross";
import type { Band, CollateralConfig, CrossState } from "./reads";
import type { Read } from "./state";

/** What a clearing mode did, after a clear and in general (also /simulator). */
export const MODE_PAST: Record<number, string> = {
  [MODE.PRO_RATA]: "The marginal tick filled pro rata",
  [MODE.BETWEEN]: "Demand above a tick bought everything",
  [MODE.EXACT]: "All demand at or above the reserve filled",
  [MODE.UNDER]: "Demand was short; everything bid filled at the reserve",
};

export const MODE_WORDS: Record<number, string> = {
  [MODE.NO_SUPPLY]: "nothing to sell (no lots)",
  [MODE.NO_DEMAND]: "no bid at or above the reserve",
  [MODE.PRO_RATA]: "the marginal tick fills pro rata",
  [MODE.BETWEEN]: "demand above a tick buys everything",
  [MODE.EXACT]: "all demand at or above the reserve fills",
  [MODE.UNDER]: "demand is short; everything bid fills at the reserve",
  [MODE.EXPIRED]: "expired without a clear",
  [MODE.NOT_REOPENED]: "the feed had not reopened",
};

export interface Terms {
  source: "cross" | "first band";
  anchor: bigint;
  lo: bigint;
  maxBonus: bigint;
  floor: bigint;
  tickSize: bigint;
  k: bigint;
  collateralDecimals: number;
}

export function crossTerms(a: {
  cross: CrossState | null;
  firstBand: Band | null;
  config: CollateralConfig | null;
  tickBps: bigint | null;
  usdcDecimals: number;
}): Terms | null {
  if (a.cross?.opened) {
    const digits = a.cross.k.toString().length - 1; // k = 10^(cDec + 8 − uDec)
    return {
      source: "cross",
      anchor: a.cross.anchor,
      lo: a.cross.lo,
      maxBonus: a.cross.maxBonus,
      floor: a.cross.floor,
      tickSize: a.cross.tickSize,
      k: a.cross.k,
      collateralDecimals: digits - 8 + a.usdcDecimals,
    };
  }
  if (!a.firstBand || !a.config || a.tickBps === null) return null;
  const maxBonus = BigInt(a.config.maxLiquidationBonus);
  const cDec = Number(a.config.decimals);
  return {
    source: "first band",
    anchor: a.firstBand.anchor,
    lo: a.firstBand.lo,
    maxBonus,
    floor: floorPrice(a.firstBand.lo, maxBonus),
    tickSize: tickSize(a.firstBand.anchor, a.tickBps),
    k: unitFactor(cDec, a.usdcDecimals),
    collateralDecimals: cDec,
  };
}

export const tickOptions = (t: Terms, n: number) =>
  Array.from({ length: Math.min(n, MAX_TICKS) }, (_, i) => ({ tick: i, price: tickPrice(t.floor, t.tickSize, i) }));

/** Clear the current book now. Before the feed reopens the reserve is unknown: the preview uses the floor. */
export function previewClear(a: {
  terms: Terms;
  usdcDecimals: number;
  ticks: readonly { tick: number; budget: bigint }[];
  lots: readonly bigint[];
  reopened: boolean;
  liquidationPrice: bigint;
}): { solved: Solved; reserveKnown: boolean } {
  const solved = solve({
    collateralDecimals: a.terms.collateralDecimals,
    usdcDecimals: a.usdcDecimals,
    lo: a.terms.lo,
    anchor: a.terms.anchor,
    tickBps: 0n, // unused: the tick size comes from the terms below
    maxBonus: a.terms.maxBonus,
    oraclePrice: a.reopened ? a.liquidationPrice : 0n,
    reopened: true,
    expired: false,
    bids: a.ticks,
    lots: a.lots,
    tickSizeOverride: a.terms.tickSize,
  });
  return { solved, reserveKnown: a.reopened };
}

// ---------------------------------------------------------------- after the clear (owner, 2026-12-18)
// Once a cross has cleared, the page shows what the chain did, never the "if it cleared now" preview. The tick
// ladder keeps the book as it cleared (claim does not remove a bid from its tick; only withdraw does), and the
// cross's activeBids keeps counting those bids (claim decrements only unclaimedBids), so neither may be called active.

export function ladderWords(cleared: boolean) {
  return cleared
    ? { header: "At the clear", full: "filled", partial: "filled in part", out: "not filled" }
    : { header: "If it cleared now", full: "fills", partial: "fills in part", out: "does not fill" };
}

export function booksLine(c: { activeBids: bigint; unclaimedBids: bigint }, cleared: boolean): string {
  if (!cleared) return `${c.activeBids} active`;
  return `${c.activeBids} in the book at the clear · ${c.unclaimedBids === 0n ? "all claimed" : `${c.unclaimedBids} unclaimed`}`;
}

export interface ClaimRecord {
  collateral: bigint;
  spent: bigint;
  refund: bigint;
  txHash: `0x${string}` | string;
  blockNumber: bigint;
}

type Amounts = { collateral: bigint; spent: bigint; refund: bigint };

export type BidOutcome =
  | { kind: "none" } // before the clear: no fill to show
  | { kind: "withdrawn" }
  | { kind: "claimable"; value: Amounts } // cleared, still active: previewClaim on the stored result = what claim pays
  | { kind: "claimed"; value: ClaimRecord } // from the Claimed event
  | { kind: "failed"; error: string };

const ACTIVE = 1;
const WITHDRAWN = 2;
const CLAIMED = 3;

export function bidOutcome(a: { status: number; cleared: boolean; preview: Read<Amounts>; claim: Read<ClaimRecord | undefined> | undefined }): BidOutcome {
  if (!a.cleared) return { kind: "none" };
  if (a.status === WITHDRAWN) return { kind: "withdrawn" };
  if (a.status === CLAIMED) {
    if (!a.claim) return { kind: "failed", error: "claimed on chain; its Claimed event was not read" };
    if (a.claim.status !== "ok") return { kind: "failed", error: a.claim.status === "failed" ? a.claim.error : a.claim.reason };
    if (!a.claim.value) return { kind: "failed", error: "claimed on chain; its Claimed event was not found in the scanned blocks" };
    return { kind: "claimed", value: a.claim.value };
  }
  if (a.status === ACTIVE) {
    if (a.preview.status !== "ok") return { kind: "failed", error: a.preview.status === "failed" ? a.preview.error : a.preview.reason };
    return { kind: "claimable", value: a.preview.value };
  }
  return { kind: "none" };
}
