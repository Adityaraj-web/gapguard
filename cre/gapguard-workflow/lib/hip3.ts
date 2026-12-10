// HIP-3 signal r = HL_k / HL_close − 1 (py/src/gapguard/data/signals.py:48-49), from completed 5-minute candles of
// Hyperliquid's candleSnapshot (POST https://api.hyperliquid.xyz/info). A candle's close is valid at t + 5 min
// (docs/CONTEXT.md). Used only when the selected checkpoint has use_signal=true (Q3); with the shipped params, never.
// Simplification vs F02's hl.ref_price: 5m candles only (F02 falls back to 1h/4h); HL_close must be within 300 s.
export type Candle = { t: number; c: string }; // open time (ms), close price (decimal string)
export type CandleFetch = (coin: string, startSec: number, endSec: number) => Candle[];

export const INTERVAL_S = 300;
export const WINDOW_S = 1_200; // fetch the last 20 minutes before each target: small, identical across nodes

export function lastCompletedClose(cs: Candle[], target: number): { close: number; closeTime: number } | null {
  let best: { close: number; closeTime: number } | null = null;
  for (const k of cs) {
    const closeTime = k.t / 1000 + INTERVAL_S;
    if (closeTime > target) continue;
    const close = Number.parseFloat(k.c);
    if (!Number.isFinite(close) || close <= 0) continue;
    if (best === null || closeTime > best.closeTime) best = { close, closeTime };
  }
  return best;
}

export function candleRequestBody(coin: string, startSec: number, endSec: number): string {
  return JSON.stringify({ type: "candleSnapshot", req: { coin, interval: "5m", startTime: startSec * 1000, endTime: endSec * 1000 } });
}

/** r and the signal age in minutes, or throws (the caller turns that into F03's no_signal). */
export function signal(getCandles: CandleFetch, coin: string, hlCloseAt: number, at: number): { r: number; ageMin: number } {
  const hc = lastCompletedClose(getCandles(coin, hlCloseAt - WINDOW_S, hlCloseAt), hlCloseAt);
  if (hc === null || hlCloseAt - hc.closeTime > INTERVAL_S) throw new Error(`hip3 ${coin}: no HL_close candle`);
  const hk = lastCompletedClose(getCandles(coin, at - WINDOW_S, at), at);
  if (hk === null) throw new Error(`hip3 ${coin}: no completed candle before ${at}`);
  return { r: hk.close / hc.close - 1, ageMin: (at - hk.closeTime) / 60 };
}
