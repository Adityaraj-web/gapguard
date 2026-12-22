// Shapes of src/generated/simulator.ts (written by scripts/sync.ts). Units: prices 8 decimals, USDC 6, tokens 18.
export type Scenario = "2020-03-13" | "2025-04-04";
export type Asset = "TSLA" | "AMZN";

export interface SimLot {
  /** The seeded borrower's role in the demo, b1–b6. */
  role: string;
  repay: bigint;
  seized: bigint;
}
export interface ModelBid {
  role: string;
  tick: number;
  budget: bigint;
}
export interface Settlement {
  role: string;
  sold: bigint;
  proceeds: bigint;
  returned: bigint;
  paid: bigint;
  unpaid: bigint;
  surplus: bigint;
}
export interface BidResult {
  role: string;
  tick: number;
  price: bigint;
  budget: bigint;
  collateral: bigint;
  spent: bigint;
  refund: bigint;
}
/** The cross fields the comparison counts. */
export interface CrossFields {
  supply: bigint;
  floor: bigint;
  tickSize: bigint;
  reserve: bigint;
  mode: number;
  price: bigint;
  sold: bigint;
  raised: bigint;
  usdcDust: bigint;
  collateralDust: bigint;
}
export interface Observed extends CrossFields {
  bids: readonly BidResult[];
  settlements: readonly Settlement[];
}
export interface SimCross {
  scenario: Scenario;
  asset: Asset;
  window: number;
  anchor: bigint;
  lo: bigint;
  hi: bigint;
  /** The reopened price: the scenario's gap applied to the anchor. */
  resume: bigint;
  maxBonus: bigint;
  lots: readonly SimLot[];
  modelBids: readonly ModelBid[];
  /** What the chain did (observed.json of the run). */
  observed: Observed;
  clearTx: string;
}
export interface SimConst {
  tickBps: bigint;
  minBidBudget: bigint;
  maxBids: number;
  settleBuffer: number;
  usdcDecimals: number;
  collateralDecimals: number;
}
/** F08's row for a closure (run CSV, world gg), USD. */
export interface F08Row {
  crosses: number;
  floorBlocked: number;
  offeredUsd: number;
  soldUsd: number;
  /** Collateral of the crosses without a bid, worth less than the smallest bid allowed; null when that is not why. */
  underMinBidUsd: number | null;
  /** Clearing mode per token, as the CSV has it. */
  modes: Readonly<Record<string, number>>;
}

// ---------------------------------------------------------------- src/generated/timeline.ts: testnet window 90000006
export type Checkpoint = "freeze" | "mid" | "late" | "resume";
export interface TlTx {
  /** The step's label in txs.json. */
  label: string;
  hash: string;
  block: number;
  /** Block time, Unix seconds (tx_times.json, read from the chain). */
  time: number;
  /** 1 succeeded, 0 reverted. */
  status: number;
  fn: string;
  /** For a clear: its asset, from the chain's Cleared event. */
  asset?: Asset;
}
export interface TlBand {
  anchor: bigint;
  lo: bigint;
  hi: bigint;
  fallbackLo: bigint;
}
export interface TlCross extends Observed {
  /** The reopened price in the clear transaction's Cleared event. */
  resume: bigint;
  lots: readonly SimLot[];
}
export interface Tl {
  window: { closureId: number; freezeStart: number; resumeAt: number; crossEndsAt: number };
  settleBuffer: number;
  /** When tx_times.json was read from the chain, Unix seconds. */
  readAt: number;
  seed: readonly { role: string; asset: Asset; amount: bigint; debt: bigint; hf: bigint }[];
  bands: Readonly<Record<Asset, Readonly<Record<Checkpoint, TlBand>>>>;
  frozenBid: { asset: Asset; price: bigint; budget: bigint; withdrawn: boolean };
  /** amount: from the refused transaction's calldata. hfAtAnchor: the model's, not observed. */
  refused: { asset: Asset; amount: bigint; price: bigint; hf: bigint; reverted: boolean; hfAtAnchor: bigint };
  crosses: Readonly<Record<Asset, TlCross>>;
  surplusPaid: readonly { role: string; amount: bigint }[];
  badDebt: bigint;
  check: { exact: boolean; fields: number; invariants: number; held: number };
}
