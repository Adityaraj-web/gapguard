import { describe, expect, it } from "vitest";
import {
  money, hf4, isLiquidatable, fixed, usd8, gtusdc, tokenAmt, pct1, shortAddr, utc, et, HF_NO_DEBT,
} from "@/lib/format";

describe("money: port of py replay/report.py money()", () => {
  // Expected strings printed by the Python function itself (2026-12-17), incl. its half-even ties.
  const cases: [number, string][] = [
    [0, "$0"], [101214.60142627615, "$101.2k"], [8035.885945985807, "$8.0k"], [5278.24720653501, "$5.3k"],
    [456851.62398822466, "$456.9k"], [448205.8670199372, "$448.2k"], [403928.6631735147, "$403.9k"],
    [444835.2997929848, "$444.8k"], [449224.26996155776, "$449.2k"], [157049.2497306353, "$157.0k"],
    [34347.34072311141, "$34.3k"], [101182.68836322961, "$101.2k"], [-1907.1464179133436, "-$1.9k"],
    [693.367583534416, "$693"], [0.4516931791924, "$0"], [0.7519667639143532, "$1"], [34.32196335353028, "$34"],
    [2.5, "$2"], [0.5, "$0"], [1500.05, "$1.5k"], [1234567.0, "$1.23M"], [999.5, "$1,000"], [250, "$250"],
    [1e6, "$1.00M"], [999999.0, "$1,000.0k"],
  ];
  it.each(cases)("money(%s) = %s", (x, s) => expect(money(x)).toBe(s));
  it("NaN renders as an em dash (no eligible position), null as n/a", () => {
    expect(money(NaN)).toBe("—");
    expect(money(null)).toBe("n/a");
  });
});

describe("hf4 and isLiquidatable (A2: round down, 4 decimals, status from the raw value)", () => {
  const WAD = 10n ** 18n;
  it("0.99999 → 0.9999 and liquidatable", () => {
    const hf = 999_990_000_000_000_000n;
    expect(hf4(hf)).toBe("0.9999");
    expect(isLiquidatable(hf)).toBe(true);
  });
  it("0.99999999… never rounds up to 1.0000; still liquidatable", () => {
    const hf = WAD - 1n;
    expect(hf4(hf)).toBe("0.9999");
    expect(isLiquidatable(hf)).toBe(true);
  });
  it("exactly 1.0 is not liquidatable", () => {
    expect(hf4(WAD)).toBe("1.0000");
    expect(isLiquidatable(WAD)).toBe(false);
  });
  it("1.03456 → 1.0345 (down, not nearest)", () => expect(hf4(1_034_569_999_999_999_999n)).toBe("1.0345"));
  it("max uint (no debt) reads as no debt", () => {
    expect(hf4(HF_NO_DEBT)).toBe("no debt");
    expect(isLiquidatable(HF_NO_DEBT)).toBe(false);
  });
});

describe("fixed-point amounts (bigint, exact or rounded down)", () => {
  it("fixed groups and rounds toward zero", () => {
    expect(fixed(32732428360n, 8, 2)).toBe("327.32");
    expect(fixed(123456789012345n, 8, 8)).toBe("1,234,567.89012345");
    expect(fixed(-150n, 2, 1)).toBe("-1.5");
    expect(fixed(199n, 2, 0)).toBe("1");
  });
  it("usd8: replayed scenario prices, 2 decimals shown", () => expect(usd8(32732428360n)).toBe("$327.32"));
  it("gtusdc: 6 decimals exact, labelled as the test token", () =>
    expect(gtusdc(16889011n)).toBe("16.889011 gtUSDC"));
  it("tokenAmt: 18 decimals, 4 shown, rounded down", () =>
    expect(tokenAmt(1_500_000_000_000_000_000n, "TSLA")).toBe("1.5000 TSLA"));
  it("pct1", () => {
    expect(pct1(0.95817)).toBe("95.8%");
    expect(pct1(-0.0362)).toBe("-3.6%");
  });
});

describe("addresses and time", () => {
  it("shortAddr", () => expect(shortAddr("0xba94C4e610f9Cb2CE334f8FFDE4Cc6Db801B086E")).toBe("0xba94…086E"));
  it("utc and et", () => {
    // ground truth: `date -u -d @1797515442` and `TZ=America/New_York date -d @1797515442`
    expect(utc(1797515442)).toBe("2026-12-17 13:50:42 UTC");
    expect(et(1797515442)).toBe("2026-12-17 08:50:42 ET");
  });
});

describe("bps1 and ratio1: percentages to one decimal (spec §5), half up on the tenth, integer maths", () => {
  it("bps1", async () => {
    const { bps1 } = await import("@/lib/format");
    expect([6500, 550, 1000, 8000, 490, 986, 985, 984, 0].map(bps1)).toEqual([
      "65.0%", "5.5%", "10.0%", "80.0%", "4.9%", "9.9%", "9.9%", "9.8%", "0.0%",
    ]);
  });
  it("ratio1 on bigints (band width / anchor), checked on the live AMZN and TSLA bands of window 90000004", async () => {
    const { ratio1 } = await import("@/lib/format");
    expect(ratio1(25_659_000_000n - 24_429_000_000n, 25_087_000_000n)).toBe("4.9%"); // 4.903%
    expect(ratio1(36_651_000_000n - 33_195_000_000n, 35_045_000_000n)).toBe("9.9%"); // 9.861%
    expect(ratio1(1n, 20n)).toBe("5.0%");
    expect(ratio1(1n, 2000n)).toBe("0.1%"); // 0.05% rounds half up
    expect(ratio1(1n, 0n)).toBe("—");
  });
});
