import { describe, expect, it } from "vitest";
import { healthFactor, borrowCapacity, riskCf, RISK } from "@/lib/position";
import { HF_NO_DEBT } from "@/lib/format";

// Ground truth: the F09 testnet run 2025-04-04 (py/demo/runs/testnet/2025-04-04/{observed,prediction}.json), whose
// values were read from GapguardMarket on chain 46630 and matched the predictor exactly.
const TSLA_ANCHOR = 35_040_999_999n;
const BAND_BORROW_PRICE = 33_191_353_861n;

describe("healthFactor mirrors LiquidationMath.accountData (floor)", () => {
  it("b1 seeded: 1.5 TSLA at the anchor, CF 65%, debt 331.698786 → 1.030000001236814897", () => {
    expect(healthFactor([{ amount: 1_500_000_000_000_000_000n, price: TSLA_ANCHOR, decimals: 18, cf: 6500 }], 331_698_786n))
      .toBe(1_030_000_001_236_814_897n);
  });
  it("b4 seeded (AMZN anchor 25301999999, CF 73%) → 1.050000001095451874", () => {
    expect(healthFactor([{ amount: 1_500_000_000_000_000_000n, price: 25_301_999_999n, decimals: 18, cf: 7300 }], 263_863_714n))
      .toBe(1_050_000_001_095_451_874n);
  });
  it("tb at the band's borrowPrice after borrowing 110.877575 → riskHf 0.972891949055072678", () => {
    expect(healthFactor([{ amount: 500_000_000_000_000_000n, price: BAND_BORROW_PRICE, decimals: 18, cf: 6500 }], 110_877_575n))
      .toBe(972_891_949_055_072_678n);
  });
  it("no debt → max uint", () => expect(healthFactor([{ amount: 1n, price: 1n, decimals: 18, cf: 6500 }], 0n)).toBe(HF_NO_DEBT));
  it("zero CF or zero amount does not count", () =>
    expect(healthFactor([{ amount: 10n ** 18n, price: TSLA_ANCHOR, decimals: 18, cf: 0 }], 1n)).toBe(0n));
});

describe("borrowCapacity: the largest extra debt with riskHf >= 1", () => {
  const tb = [{ amount: 500_000_000_000_000_000n, price: BAND_BORROW_PRICE, decimals: 18, cf: 6500 }];
  it("tb at the band: 107.871900 gtUSDC (prediction capacityAtBand)", () => expect(borrowCapacity(tb, 0n, 0n)).toBe(107_871_900n));
  it("tb at the anchor: 113.883249 (capacityAtAnchor)", () =>
    expect(borrowCapacity([{ ...tb[0], price: TSLA_ANCHOR }], 0n, 0n)).toBe(113_883_249n));
  it("borrowing exactly the capacity keeps HF >= 1; one unit more does not", () => {
    const cap = borrowCapacity(tb, 0n, 0n);
    expect(healthFactor(tb, cap) >= 10n ** 18n).toBe(true);
    expect(healthFactor(tb, cap + 1n) < 10n ** 18n).toBe(true);
  });
  it("debt and pending count; never negative", () => {
    expect(borrowCapacity(tb, 100_000_000n, 7_871_900n)).toBe(0n);
    expect(borrowCapacity(tb, 200_000_000n, 0n)).toBe(0n);
  });
});

describe("riskCf (GapguardMarket._riskCf)", () => {
  it("NORMAL full, STRESS × multiplier (floor), PAUSED 0", () => {
    expect(riskCf(6500, RISK.NORMAL, 8000)).toBe(6500);
    expect(riskCf(7333, RISK.STRESS, 8000)).toBe(5866);
    expect(riskCf(6500, RISK.PAUSED, 8000)).toBe(0);
  });
});
