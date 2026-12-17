// What the /cross page needs beyond the raw reads: the cross's terms (from the cross once opened, otherwise exactly
// what OpeningCross._open will fix from the window's first band and the market's collateral config), the bid form's
// tick choices, and an "if it cleared now" preview from the book on chain.
import { floorPrice, solve, tickSize, tickPrice, unitFactor, MAX_TICKS, type Solved } from "./cross";
import type { Band, CollateralConfig, CrossState } from "./reads";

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
