// DEX price D (8 decimals) of a c-token from its Aero CL pool's slot0 (D-011: it can only widen the band).
// USDC is token0 (6 decimals) and the c-token token1 (8 decimals) in every c-token/USDC pool (docs/CONTEXT.md, F02;
// test/fixtures/dex_slot0.json, Base block 67,074,121). sqrtPriceX96² / 2^192 = raw token1 per raw token0, so
//   price(token1 in token0) = 2^192 · 10^dec1 / (sqrtP² · 10^dec0)   and   D = floor(price · 10^8)   (exact integers).
export const USDC_DECIMALS = 6;
export const CTOKEN_DECIMALS = 8;

export function sqrtPriceToD(sqrtPriceX96: bigint, dec0 = USDC_DECIMALS, dec1 = CTOKEN_DECIMALS): bigint {
  if (sqrtPriceX96 <= 0n) throw new Error("sqrtPriceX96 must be positive");
  const num = (1n << 192n) * 10n ** BigInt(dec1 + 8);
  const den = sqrtPriceX96 * sqrtPriceX96 * 10n ** BigInt(dec0);
  return num / den;
}

/** First word of slot0's return data (uint160 sqrtPriceX96), as F02's slot0_raw reads it. */
export function sqrtPriceFromSlot0(ret: `0x${string}`): bigint {
  if (ret.length < 2 + 64) throw new Error("slot0 return too short");
  return BigInt("0x" + ret.slice(2, 66)) & ((1n << 160n) - 1n);
}
