// F03 band maths, ported operation for operation from py/src/gapguard/model/band.py (D-023, supersedes spec W4).
// float64 with the same evaluation order and parenthesisation as Python; bigint only at the edges (prices with
// 8 decimals), guarded to ≤ 2^53 so every int→double conversion is exact, as Python's int*float is.
//
//   c = beta*r                                (fallback: c = 0.0)
//   s_lo = sigma*q_lo ; s_lo = s_lo*w ; lo_ret = c + s_lo      (same for hi)
//   if hi_ret - lo_ret < min_width: h = min_width/2 ; lo_ret = c - h ; hi_ret = c + h
//   lo = floor(P*(1 + lo_ret)) ; hi = ceil(P*(1 + hi_ret))
//   if D < lo: lo = floor(D*(1 - dex_pad)) ; if D > hi: hi = ceil(D*(1 + dex_pad))
//   fallbackLo: x = sigma*fallback.stress.q_lo ; x = x*fallback.widen_w ; y = 1 + x ; fallbackLo = floor(P*y)

export type Quantiles = { q_lo: number; q_hi: number };
export type CheckpointParams = {
  beta: number | Record<string, number>;
  beta_default?: number;
  normal: Quantiles;
  stress: Quantiles;
  use_signal: boolean;
  widen_w: number;
};
export type BandParams = {
  version: string;
  checkpoints: Record<string, CheckpointParams>;
  fallback: { widen_w: number; normal: Quantiles; stress: Quantiles };
  sigma: Record<string, number>;
  dex_pad: number;
  min_width: number;
  max_signal_age_min: number;
  price_decimals: number;
};
export type Mode = "normal" | "stress";
export type Kind = "signal" | "fallback";
export type Reason = "ok" | "no_signal" | "stale" | "use_signal_false";
export type Dex = "none" | "lo" | "hi";

export type BandInput = {
  P: bigint;
  ticker: string;
  checkpoint: string;
  mode: Mode;
  r: number | null;
  signalAgeMin: number | null;
  D: bigint | null;
};
export type Band = {
  lo: bigint;
  hi: bigint;
  loRet: number;
  hiRet: number;
  kind: Kind;
  reason: Reason;
  dex: Dex;
  minWidthClamped: boolean;
  fallbackLo: bigint;
};

export const MAX_SAFE_PRICE = BigInt(Number.MAX_SAFE_INTEGER); // 2^53 − 1

function num(x: bigint, what: string): number {
  if (x < 0n || x > MAX_SAFE_PRICE) throw new Error(`${what} out of range [0, 2^53): ${x}`);
  return Number(x);
}

function int(x: number, what: string): bigint {
  if (!Number.isSafeInteger(x)) throw new Error(`${what} is not a safe integer: ${x}`);
  return BigInt(x);
}

export function bandReturns(
  beta: number, r: number, sigma: number, qLo: number, qHi: number, w: number, minWidth: number,
): [number, number, boolean] {
  const c = beta * r;
  let sLo = sigma * qLo;
  sLo = sLo * w;
  let sHi = sigma * qHi;
  sHi = sHi * w;
  const lo = c + sLo;
  const hi = c + sHi;
  if (hi - lo < minWidth) {
    const h = minWidth / 2;
    return [c - h, c + h, true];
  }
  return [lo, hi, false];
}

export function toPrices(P: bigint, loRet: number, hiRet: number): [bigint, bigint] {
  const p = num(P, "P");
  return [int(Math.floor(p * (1 + loRet)), "lo"), int(Math.ceil(p * (1 + hiRet)), "hi")];
}

export function dexWiden(lo: bigint, hi: bigint, D: bigint | null, pad: number): [bigint, bigint, Dex] {
  if (D === null) return [lo, hi, "none"];
  const d = num(D, "D");
  if (D < lo) return [int(Math.floor(d * (1 - pad)), "lo"), hi, "lo"];
  if (D > hi) return [lo, int(Math.ceil(d * (1 + pad)), "hi"), "hi"];
  return [lo, hi, "none"];
}

export function sigmaOf(params: BandParams, ticker: string): number {
  const s = params.sigma;
  return Object.prototype.hasOwnProperty.call(s, ticker) && ticker !== "default" ? s[ticker]! : s["default"]!;
}

export function betaOf(cp: CheckpointParams, ticker: string): number {
  const b = cp.beta;
  if (typeof b === "object") {
    return Object.prototype.hasOwnProperty.call(b, ticker) ? b[ticker]! : (cp.beta_default as number);
  }
  return b;
}

export function fallbackLo(params: BandParams, P: bigint, ticker: string): bigint {
  const fb = params.fallback;
  let x = sigmaOf(params, ticker) * fb.stress.q_lo;
  x = x * fb.widen_w;
  const y = 1 + x;
  return int(Math.floor(num(P, "P") * y), "fallbackLo");
}

function checkpointOf(params: BandParams, checkpoint: string): CheckpointParams {
  if (!Object.prototype.hasOwnProperty.call(params.checkpoints, checkpoint)) throw new Error(`unknown checkpoint ${checkpoint}`);
  return params.checkpoints[checkpoint]!;
}

export function choose(params: BandParams, checkpoint: string, r: number | null, signalAgeMin: number | null): [Kind, Reason] {
  const cp = checkpointOf(params, checkpoint);
  if (!cp.use_signal) return ["fallback", "use_signal_false"];
  if (r === null) return ["fallback", "no_signal"];
  if (signalAgeMin === null || signalAgeMin > params.max_signal_age_min) return ["fallback", "stale"];
  return ["signal", "ok"];
}

export function compute(params: BandParams, input: BandInput): Band {
  const { P, ticker, checkpoint, mode, r, signalAgeMin, D } = input;
  const cp = checkpointOf(params, checkpoint);
  num(P, "P");
  if (D !== null) num(D, "D");
  const [kind, reason] = choose(params, checkpoint, r, signalAgeMin);
  const sig = sigmaOf(params, ticker);
  let q: Quantiles;
  let w: number;
  let beta: number;
  let rr: number;
  if (kind === "signal") {
    q = cp[mode];
    w = cp.widen_w;
    beta = betaOf(cp, ticker);
    rr = r as number;
  } else {
    const fb = params.fallback;
    q = fb[mode];
    w = reason === "use_signal_false" ? cp.widen_w : fb.widen_w;
    beta = 0.0;
    rr = 0.0;
  }
  const [loRet, hiRet, mw] = bandReturns(beta, rr, sig, q.q_lo, q.q_hi, w, params.min_width);
  let [lo, hi] = toPrices(P, loRet, hiRet);
  let dx: Dex;
  [lo, hi, dx] = dexWiden(lo, hi, D, params.dex_pad);
  return { lo, hi, loRet, hiRet, kind, reason, dex: dx, minWidthClamped: mw, fallbackLo: fallbackLo(params, P, ticker) };
}

/** Q4 (owner, 2026-12-10): STRESS only when the checkpoint uses the signal and the signal is missing or stale. */
export function modeFor(params: BandParams, checkpoint: string, reason: Reason): 0 | 1 {
  const cp = checkpointOf(params, checkpoint);
  return cp.use_signal && (reason === "no_signal" || reason === "stale") ? 1 : 0;
}

/** Port of band.select_checkpoint: latest kept checkpoint at or before tau, for freeze ≤ tau < resume; else null. */
export function selectCheckpoint(
  checkpoints: { name: string; t: number }[], freeze: number, resume: number, tau: number,
): string | null {
  if (tau < freeze || tau >= resume) return null;
  let best: string | null = null;
  const sorted = [...checkpoints].sort((a, b) => a.t - b.t);
  for (const { name, t } of sorted) {
    if (t <= tau) best = name;
  }
  return best;
}
