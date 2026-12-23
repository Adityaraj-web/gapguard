// /simulator's maths and rules (F10b, docs/specs/F10b-plan.md §2, §5). Pure. A simulated cross is lib/cross.ts's clear
// and fills on a committed closure's inputs, then the settlement of each lot as GapguardMarket.settleFromCross does it.
import { CrossMathError, fill, lotShare, MAX_TICKS, MODE, minTickFor, priceToTick, solve, tickPrice, type Solved } from "./cross";
import { MODE_WORDS } from "./crossview";
import { cut, fixed, pct2, usd8 } from "./format";
import type { Asset, BidResult, CrossFields, Scenario, SimConst, SimCross, Settlement } from "./simtypes";

export interface VisitorBid {
  id: number;
  tick: number;
  budget: bigint;
}
/** The visitor's side of one cross: whether the model's own bids take part, and the visitor's bids. */
export interface Book {
  modelOn: boolean;
  bids: readonly VisitorBid[];
}
export const TESTNET_BOOK: Book = { modelOn: true, bids: [] };

export interface VisitorResult extends BidResult {
  id: number;
}
export interface Sim extends CrossFields {
  solved: Solved;
  /** The model's bids that took part, in the run's order. */
  model: BidResult[];
  visitor: VisitorResult[];
  settlements: Settlement[];
}

/** GapguardMarket.settleFromCross: proceeds repay the lot's debt first, the rest is the borrower's surplus. */
export function settle(repay: bigint, proceeds: bigint) {
  const paid = proceeds < repay ? proceeds : repay;
  return { paid, unpaid: repay - paid, surplus: proceeds - paid };
}

export function runCross(c: SimCross, k: SimConst, book: Book): Sim {
  const model = book.modelOn ? c.modelBids : [];
  const solved = solve({
    collateralDecimals: k.collateralDecimals, usdcDecimals: k.usdcDecimals, lo: c.lo, anchor: c.anchor, tickBps: k.tickBps,
    maxBonus: c.maxBonus, oraclePrice: c.resume, reopened: true, expired: false,
    bids: [...model, ...book.bids].map((b) => ({ tick: b.tick, budget: b.budget })), lots: c.lots.map((l) => l.seized),
  });
  const r = solved.result;
  const result = (role: string, b: { tick: number; budget: bigint }): BidResult => ({
    role, tick: b.tick, price: tickPrice(solved.floor, solved.tickSize, b.tick), budget: b.budget, ...fill(r, b.tick, b.budget, solved.k),
  });
  const modelOut = model.map((b) => result(b.role, b));
  const visitor = book.bids.map((b) => ({ id: b.id, ...result("you", b) }));
  let cum = 0n;
  const settlements = c.lots.map((l) => {
    const s = lotShare(cum, cum + l.seized, r.supply, r.sold, r.raised);
    cum += l.seized;
    return { role: l.role, ...s, ...settle(l.repay, s.proceeds) };
  });
  const all = [...modelOut, ...visitor];
  return {
    solved, model: modelOut, visitor, settlements,
    supply: r.supply, floor: solved.floor, tickSize: solved.tickSize, reserve: solved.reserve, mode: r.mode, price: r.price,
    sold: r.sold, raised: r.raised,
    usdcDust: all.reduce((a, b) => a + b.spent, 0n) - r.raised,
    collateralDust: r.sold - all.reduce((a, b) => a + b.collateral, 0n),
  };
}

/** The clearing mode in plain words for /simulator and /timeline (H19); `atPrice` = the bids at the clearing price. */
export function modeWords(mode: number, atPrice: number): string {
  if (mode !== MODE.PRO_RATA) return MODE_WORDS[mode];
  return atPrice === 1 ? "the one bid at the clearing price buys what is left" : "bids at the clearing price share what is left in proportion to their budgets";
}

// ---------------------------------------------------------------- the comparison with the testnet result (H3)
export const CROSS_KEYS = ["supply", "floor", "tickSize", "reserve", "mode", "price", "sold", "raised", "usdcDust", "collateralDust"] as const;
export const BID_KEYS = ["tick", "price", "budget", "collateral", "spent", "refund"] as const;
export const LOT_KEYS = ["sold", "proceeds", "returned", "paid", "unpaid", "surplus"] as const;

export interface Field {
  group: "cross" | "bid" | "lot";
  /** The model bidder's or borrower's role; "" for the cross. */
  role: string;
  key: string;
  /** null: not in this simulation (the model's bids are off). */
  sim: bigint | null;
  chain: bigint;
  equal: boolean;
}

/** Whether the bid book is the one the testnet run had. */
export const isTestnetBook = (c: SimCross, b: Book): boolean => b.bids.length === 0 && (b.modelOn || c.modelBids.length === 0);

/** The cross, the model's bids and the settlements, matched by role. The visitor's bids are never a field. */
export function compare(c: SimCross, sim: Sim, book: Book): { fields: Field[]; differ: number; equal: boolean } {
  const fields: Field[] = [];
  const add = (group: Field["group"], role: string, key: string, a: bigint | number | null, b: bigint | number) => {
    const [s, o] = [a === null ? null : BigInt(a), BigInt(b)];
    fields.push({ group, role, key, sim: s, chain: o, equal: s === o });
  };
  const match = <T extends { role: string }>(xs: readonly T[], role: string) => {
    const m = xs.filter((x) => x.role === role);
    if (m.length > 1) throw new Error(`${c.scenario} ${c.asset}: role ${role} twice`);
    return m[0] ?? null;
  };
  for (const k of CROSS_KEYS) add("cross", "", k, sim[k], c.observed[k]);
  add("cross", "", "modelBids", sim.model.length, c.observed.bids.length);
  for (const o of c.observed.bids) {
    const s = match(sim.model, o.role);
    for (const k of BID_KEYS) add("bid", o.role, k, s && s[k], o[k]);
  }
  add("cross", "", "lots", sim.settlements.length, c.observed.settlements.length);
  for (const o of c.observed.settlements) {
    const s = match(sim.settlements, o.role);
    for (const k of LOT_KEYS) add("lot", o.role, k, s && s[k], o[k]);
  }
  const differ = fields.filter((f) => !f.equal).length;
  return { fields, differ, equal: differ === 0 && isTestnetBook(c, book) };
}

// ---------------------------------------------------------------- entries (H5): text straight to bigint, no float
export type Parsed = { ok: true; value: bigint } | { ok: false; message: string };
const UINT256_MAX = (1n << 256n) - 1n;

export function parseUnits(text: string, decimals: number, what: string): Parsed {
  const t = text.trim();
  const m = /^(\d*)(?:\.(\d*))?$/.exec(t);
  if (!m || (!m[1] && !m[2])) return { ok: false, message: `Enter ${what} as digits with a point for decimals, for example 100.5.` };
  const frac = m[2] ?? "";
  if (frac.length > decimals) return { ok: false, message: `At most ${decimals} decimals in ${what}; nothing was rounded.` };
  const value = BigInt((m[1] || "0") + frac.padEnd(decimals, "0"));
  if (value > UINT256_MAX) return { ok: false, message: `That is larger than the contract can hold.` };
  return { ok: true, value };
}

export type PriceCheck =
  | { ok: true; tick: number; /** at or above the top tick: the contract clamps it */ clamped: boolean }
  | { ok: false; message: string; /** ticks offered instead */ fixes: number[] };

const exact = (p: bigint) => `$${fixed(p, 8, 8)}`;
export const TOP_TICK = MAX_TICKS - 1;
export const priceAt = (c: SimCross, tick: number): bigint => tickPrice(c.observed.floor, c.observed.tickSize, tick);

/** OpeningCross.bid's price rules (CrossMath.priceToTick) with its errors in plain words. */
export function checkPrice(c: SimCross, text: string): PriceCheck {
  const p = parseUnits(text, 8, "the price");
  if (!p.ok) return { ...p, fixes: [] };
  const { floor, tickSize } = c.observed;
  try {
    return { ok: true, tick: priceToTick(floor, tickSize, p.value), clamped: p.value > priceAt(c, TOP_TICK) };
  } catch (e) {
    if (!(e instanceof CrossMathError)) throw e;
    if (p.value < floor) return { ok: false, message: `Below the floor. The contract refuses any price under ${exact(floor)}.`, fixes: [0] };
    const under = Number((p.value - floor) / tickSize);
    return { ok: false, message: "The contract takes prices only on a tick. Nearest:", fixes: [under, under + 1] };
  }
}

/** The budget rule (minBidBudget), then the bid cap over the model's and the visitor's bids. */
export function checkBudget(c: SimCross, k: SimConst, book: Book, text: string): Parsed {
  const b = parseUnits(text, k.usdcDecimals, "the budget");
  if (!b.ok) return b;
  if (b.value < k.minBidBudget) return { ok: false, message: `The smallest bid is ${cut(k.minBidBudget, k.usdcDecimals, 2, USDC)}.` };
  if ((book.modelOn ? c.modelBids.length : 0) + book.bids.length >= k.maxBids)
    return { ok: false, message: `This cross holds at most ${k.maxBids} bids.` };
  return b;
}
export const USDC = "test USDC";

// ---------------------------------------------------------------- quick picks (H4)
export interface Pick {
  /** Its reasons; two when both give the same price (H12). */
  ids: ("floor" | "reopened" | "beat")[];
  label: string;
  tick: number | null;
  /** Why the pick is disabled (tick null). */
  reason: string | null;
}
export function quickPicks(c: SimCross, book: Book): Pick[] {
  const { floor, tickSize } = c.observed;
  const picks: Pick[] = [{ ids: ["floor"], label: "the floor", tick: 0, reason: null }];
  const t = c.resume < floor ? null : minTickFor(floor, tickSize, c.resume);
  picks.push(
    t === null
      ? { ids: ["reopened"], label: "at the reopened price", tick: null, reason: `The reopened price, ${usd8(c.resume)}, is below the floor, ${usd8(floor)}, so no bid can be placed there.` }
      : { ids: ["reopened"], label: "just above the reopened price", tick: Math.min(t, TOP_TICK), reason: null },
  );
  if (book.modelOn && c.modelBids.length > 0) {
    const best = Math.max(...c.modelBids.map((b) => b.tick));
    const same = picks.find((p) => p.tick === best + 1);
    if (same) {
      same.ids.push("beat");
      same.label += ", one tick above the model";
    } else if (best < TOP_TICK) picks.push({ ids: ["beat"], label: "beat the model by one tick", tick: best + 1, reason: null });
  }
  return picks;
}

// ---------------------------------------------------------------- the premium over the reopened price (H6)
/** What a filled bid would pay above the reopened price, from the clearing price; null when it would not. */
export const premium = (clearing: bigint, reopened: bigint): string | null =>
  clearing > reopened ? pct2(clearing - reopened, reopened) : null;

export type Outcome = "filled" | "filled in part" | "not filled";
/** From the contract's fill: the whole budget was spent, part of it, or none. */
export const outcome = (b: BidResult): Outcome => (b.collateral === 0n ? "not filled" : b.refund === 0n ? "filled" : "filled in part");

// ---------------------------------------------------------------- the page's state: one book per cross, until reload
export interface State {
  scenario: Scenario;
  asset: Asset;
  books: Readonly<Record<string, Book>>;
  nextId: number;
}
export type Action =
  | { type: "scenario"; scenario: Scenario }
  | { type: "asset"; asset: Asset }
  | { type: "add"; tick: number; budget: bigint }
  | { type: "remove"; id: number }
  | { type: "model"; on: boolean }
  | { type: "reset" };

export const START: State = { scenario: "2025-04-04", asset: "TSLA", books: {}, nextId: 1 };
export const keyOf = (s: { scenario: Scenario; asset: Asset }) => `${s.scenario} ${s.asset}`;
export const bookOf = (s: State): Book => s.books[keyOf(s)] ?? TESTNET_BOOK;

export function reduce(s: State, a: Action): State {
  const b = bookOf(s);
  const put = (book: Book): State => ({ ...s, books: { ...s.books, [keyOf(s)]: book } });
  switch (a.type) {
    case "scenario":
      return { ...s, scenario: a.scenario };
    case "asset":
      return { ...s, asset: a.asset };
    case "add":
      return { ...put({ ...b, bids: [...b.bids, { id: s.nextId, tick: a.tick, budget: a.budget }] }), nextId: s.nextId + 1 };
    case "remove":
      return put({ ...b, bids: b.bids.filter((x) => x.id !== a.id) });
    case "model":
      return put({ ...b, modelOn: a.on });
    case "reset":
      return put(TESTNET_BOOK);
  }
}
