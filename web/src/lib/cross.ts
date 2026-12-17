// Opening-cross clearing in bigint: a port of contracts/src/cross/CrossMath.sol (F06, D-022), operation for
// operation, plus the clear() case split of OpeningCross (expired / no supply / not reopened / walk). The site uses it
// for the "if it cleared now" preview; it is tested against all 47 vectors of contracts/test/vectors/cross.json.
// Units: prices 8 decimals; USDC in its units; collateral in token units; k = 10^(cDec + 8 − uDec).

export const BPS = 10_000n;
export const MAX_TICKS = 512;
export const NONE = (1n << 256n) - 1n;

export const MODE = {
  NONE: 0, NO_SUPPLY: 1, NO_DEMAND: 2, PRO_RATA: 3, BETWEEN: 4, EXACT: 5, UNDER: 6, EXPIRED: 7, NOT_REOPENED: 8,
} as const;
export const MODE_NAME: Record<number, string> = Object.fromEntries(Object.entries(MODE).map(([k, v]) => [v, k]));

export class CrossMathError extends Error {}

const mulDiv = (a: bigint, b: bigint, d: bigint) => (a * b) / d;
const mulDivUp = (a: bigint, b: bigint, d: bigint) => {
  const p = a * b;
  return p / d + (p % d === 0n ? 0n : 1n);
};
const ceilDiv = (a: bigint, b: bigint) => (a === 0n ? 0n : (a - 1n) / b + 1n);

export function unitFactor(cDec: number, uDec: number): bigint {
  if (cDec + 8 < uDec || cDec + 8 - uDec > 38) throw new CrossMathError(`BadUnits(${cDec}, ${uDec})`);
  return 10n ** BigInt(cDec + 8 - uDec);
}

/** floor = ⌈lo · (20_000 − maxBonus) / 10_000⌉ */
export function floorPrice(lo: bigint, maxBonus: bigint): bigint {
  if (maxBonus < BPS || maxBonus >= 2n * BPS) throw new CrossMathError(`BadBonus(${maxBonus})`);
  return mulDivUp(lo, 2n * BPS - maxBonus, BPS);
}

/** reserve = max(floor, ⌈P · 10_000 / maxBonus⌉) */
export function reservePrice(floor: bigint, p: bigint, maxBonus: bigint): bigint {
  if (maxBonus < BPS) throw new CrossMathError(`BadBonus(${maxBonus})`);
  const aave = mulDivUp(p, BPS, maxBonus);
  return aave > floor ? aave : floor;
}

export function tickSize(anchor: bigint, tickBps: bigint): bigint {
  const d = (anchor * tickBps) / BPS;
  if (d === 0n) throw new CrossMathError(`BadTick(${d})`);
  return d;
}

export const tickPrice = (floor: bigint, delta: bigint, i: number): bigint => floor + BigInt(i) * delta;

export function priceToTick(floor: bigint, delta: bigint, maxPrice: bigint): number {
  if (maxPrice < floor) throw new CrossMathError(`BelowFloor(${maxPrice}, ${floor})`);
  const top = floor + BigInt(MAX_TICKS - 1) * delta;
  if (maxPrice >= top) return MAX_TICKS - 1;
  const off = maxPrice - floor;
  if (off % delta !== 0n) throw new CrossMathError(`OffTick(${maxPrice})`);
  return Number(off / delta);
}

export function minTickFor(floor: bigint, delta: bigint, reserve: bigint): number {
  if (reserve <= floor) return 0;
  const i = ceilDiv(reserve - floor, delta);
  return i > BigInt(MAX_TICKS) ? MAX_TICKS : Number(i);
}

export interface Result {
  mode: number;
  price: bigint;
  fullFrom: number;
  proTick: bigint; // NONE when there is no pro-rata tick
  supply: bigint;
  qAbove: bigint;
  aAbove: bigint;
  qTick: bigint;
  rTick: bigint;
  bTick: bigint;
  sold: bigint;
  raised: bigint;
}

const emptyResult = (supply: bigint): Result => ({
  mode: MODE.NONE, price: 0n, fullFrom: 0, proTick: NONE, supply, qAbove: 0n, aAbove: 0n, qTick: 0n, rTick: 0n,
  bTick: 0n, sold: 0n, raised: 0n,
});

interface Walk {
  supply: bigint;
  k: bigint;
  reserve: bigint;
  minTick: number;
  a: bigint;
  done: boolean;
  r: Result;
}

function startWalk(supply: bigint, k: bigint, reserve: bigint, minTick: number): Walk {
  const w: Walk = { supply, k, reserve, minTick, a: 0n, done: false, r: emptyResult(supply) };
  if (supply === 0n) {
    w.done = true;
    w.r.mode = MODE.NO_SUPPLY;
    w.r.fullFrom = MAX_TICKS;
  }
  return w;
}

function full(w: Walk, mode: number, price: bigint, fullFrom: number, a: bigint) {
  w.done = true;
  const r = w.r;
  r.mode = mode;
  r.price = price;
  r.fullFrom = fullFrom;
  r.aAbove = a;
  r.qAbove = mulDiv(a, w.k, price);
  r.sold = r.qAbove;
  r.raised = a;
}

function step(w: Walk, m: number, p: bigint, b: bigint) {
  if (w.done) return;
  const s = w.supply;
  const a = w.a;
  if (a * w.k >= s * p) {
    full(w, MODE.BETWEEN, ceilDiv(a * w.k, s), m + 1, a);
  } else if ((a + b) * w.k >= s * p) {
    full(w, MODE.PRO_RATA, p, m + 1, a);
    const r = w.r;
    const cap = mulDiv(b, w.k, p);
    let qt = s - r.qAbove;
    if (cap < qt) qt = cap;
    const rt = mulDivUp(qt, p, w.k);
    r.proTick = BigInt(m);
    r.qTick = qt;
    r.rTick = rt;
    r.bTick = b;
    r.sold = r.qAbove + qt;
    r.raised = a + rt;
  } else {
    w.a = a + b;
  }
}

function finish(w: Walk): Result {
  if (!w.done) {
    const a = w.a;
    if (a === 0n) {
      w.done = true;
      w.r.mode = MODE.NO_DEMAND;
      w.r.fullFrom = MAX_TICKS;
    } else if (a * w.k >= w.supply * w.reserve) {
      full(w, MODE.EXACT, ceilDiv(a * w.k, w.supply), w.minTick, a);
    } else {
      full(w, MODE.UNDER, w.reserve, w.minTick, a);
    }
  }
  return w.r;
}

/** CrossMath.clearTicks over per-tick budgets (index = tick). */
export function clearTicks(budgets: readonly bigint[], floor: bigint, delta: bigint, supply: bigint, k: bigint, reserve: bigint): Result {
  const minTick = minTickFor(floor, delta, reserve);
  const w = startWalk(supply, k, reserve, minTick);
  for (let i = budgets.length; i > minTick && !w.done; --i) {
    const b = budgets[i - 1] ?? 0n;
    if (b !== 0n) step(w, i - 1, tickPrice(floor, delta, i - 1), b);
  }
  return finish(w);
}

/** A bid's fill: collateral q, USDC spent, USDC refunded (spent + refund == budget). */
export function fill(r: Result, tick: number, budget: bigint, k: bigint): { collateral: bigint; spent: bigint; refund: bigint } {
  const m = r.mode;
  const filling = m === MODE.PRO_RATA || m === MODE.BETWEEN || m === MODE.EXACT || m === MODE.UNDER;
  let q = 0n;
  let spent = 0n;
  if (filling && m === MODE.PRO_RATA && BigInt(tick) === r.proTick) {
    q = mulDiv(budget, r.qTick, r.bTick);
    spent = mulDivUp(budget, r.rTick, r.bTick);
  } else if (filling && tick >= r.fullFrom) {
    q = mulDiv(budget, k, r.price);
    spent = budget;
  }
  return { collateral: q, spent, refund: budget - spent };
}

/** A lot's share by prefix floors over cumulative seized amounts. */
export function lotShare(cumPrev: bigint, cum: bigint, supply: bigint, sold: bigint, raised: bigint) {
  const seized = cum - cumPrev;
  if (sold === 0n || supply === 0n) return { sold: 0n, proceeds: 0n, returned: seized };
  const a = mulDiv(cumPrev, sold, supply);
  const b = mulDiv(cum, sold, supply);
  return { sold: b - a, proceeds: mulDiv(b, raised, sold) - mulDiv(a, raised, sold), returned: seized - (b - a) };
}

export interface SolveInput {
  collateralDecimals: number;
  usdcDecimals: number;
  lo: bigint;
  anchor: bigint;
  tickBps: bigint;
  maxBonus: bigint;
  oraclePrice: bigint;
  reopened: boolean;
  expired: boolean;
  bids: readonly { tick: number; budget: bigint }[];
  lots: readonly bigint[];
  tickSizeOverride?: bigint; // the tick size a cross already stored (then tickBps is not used)
}

export interface Solved {
  floor: bigint;
  tickSize: bigint;
  k: bigint;
  reserve: bigint; // 0 when not computed (expired, no supply, not reopened), as in the contract
  minTick: number;
  result: Result;
}

/** OpeningCross.clear()'s case split, then the walk (CrossVectors.t.sol _solve). */
export function solve(c: SolveInput): Solved {
  const floor = floorPrice(c.lo, c.maxBonus);
  const delta = c.tickSizeOverride ?? tickSize(c.anchor, c.tickBps);
  const k = unitFactor(c.collateralDecimals, c.usdcDecimals);
  const s = c.lots.reduce((a, b) => a + b, 0n);
  const base = { floor, tickSize: delta, k, reserve: 0n, minTick: 0 };
  const stopped = (mode: number): Solved => ({
    ...base, result: { ...emptyResult(s), mode, fullFrom: MAX_TICKS },
  });
  if (c.expired) return stopped(MODE.EXPIRED);
  if (s === 0n) return { ...base, result: finish(startWalk(0n, k, 0n, 0)) };
  if (!c.reopened) return stopped(MODE.NOT_REOPENED);
  const reserve = reservePrice(floor, c.oraclePrice, c.maxBonus);
  const book: bigint[] = new Array(MAX_TICKS).fill(0n);
  for (const b of c.bids) book[b.tick] += b.budget;
  return { ...base, reserve, minTick: minTickFor(floor, delta, reserve), result: clearTicks(book, floor, delta, s, k, reserve) };
}
