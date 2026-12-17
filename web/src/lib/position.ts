// Position maths for /market (F10 plan §5), mirroring contracts/src/market/LiquidationMath.sol accountData /
// marketAccountData with GapguardMarket's inputs: value = amount · price · 10^(18 − decimals) (USD × 1e26), debt valued
// at DEBT_PRICE 1e8 with 6 decimals and RAY scaling; HF = ⌊bpsToWad(Σ cf·value) · RAY / debtValueRay⌋.
import { HF_NO_DEBT } from "./format";

const RAY = 10n ** 27n;
const DEBT_PRICE = 10n ** 8n; // GapguardMarket.DEBT_PRICE (MockUSDC at $1)
const USDC_DECIMALS = 6n;

export const RISK = { NORMAL: 0, STRESS: 1, PAUSED: 2 } as const;
export const RISK_NAME = ["NORMAL", "STRESS", "PAUSED"] as const;

export interface Coll {
  amount: bigint;
  price: bigint; // 8 decimals
  decimals: number;
  cf: number; // bps
}

const value = (amount: bigint, decimals: bigint, price: bigint) => amount * price * 10n ** (18n - decimals);

function weighted(colls: readonly Coll[]): bigint {
  let w = 0n;
  for (const c of colls) if (c.cf > 0 && c.amount > 0n) w += BigInt(c.cf) * value(c.amount, BigInt(c.decimals), c.price);
  return w;
}

/** WAD health factor; type(uint256).max without debt. */
export function healthFactor(colls: readonly Coll[], debt: bigint): bigint {
  if (debt === 0n) return HF_NO_DEBT;
  const debtValueRay = value(debt * RAY, USDC_DECIMALS, DEBT_PRICE);
  return (weighted(colls) * 10n ** 14n * RAY) / debtValueRay;
}

/** Largest extra debt (USDC units) keeping the HF >= 1: ⌊Σ cf·value / 1e24⌋ − debt − pending, at least 0. */
export function borrowCapacity(colls: readonly Coll[], debt: bigint, pending: bigint): bigint {
  const max = weighted(colls) / 10n ** 24n;
  const c = max - debt - pending;
  return c > 0n ? c : 0n;
}

/** GapguardMarket._riskCf: NORMAL full, STRESS cf · multiplier / 1e4 (floor), PAUSED 0. */
export function riskCf(cf: number, level: number, stressMultBps: number): number {
  if (level === RISK.PAUSED) return 0;
  if (level === RISK.STRESS) return Math.floor((cf * stressMultBps) / 10_000);
  return cf;
}
