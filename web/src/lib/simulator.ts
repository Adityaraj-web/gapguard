// /simulator's maths and rules (F10b, docs/specs/F10b-plan.md §2, §5). Pure. A simulated cross is lib/cross.ts's clear
// and fills on a committed closure's inputs, then the settlement of each lot as GapguardMarket.settleFromCross does it.
import { fill, lotShare, solve, tickPrice, type Solved } from "./cross";
import type { BidResult, CrossFields, SimConst, SimCross, Settlement } from "./simtypes";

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
