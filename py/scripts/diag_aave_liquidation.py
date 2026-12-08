"""F05 D2 (spec L1 probe): the live Aave V4 liquidation configuration on the Base "Coinbase Stocks" spoke.

At a recorded block (default 65,944,386, the F01 verification block) it prints:
  - spoke.getLiquidationConfig(): targetHealthFactor, healthFactorForMaxBonus, liquidationBonusFactor
  - per reserve: getReserve (underlying, hub, assetId, decimals, collateralRisk, flags, dynamicConfigKey) and
    getDynamicReserveConfig(id, key) (collateralFactor, maxLiquidationBonus, liquidationFee)
  - AaveOracle.getReserveSource(id), getReservePrice(id), and the source's latestAnswer() and latestRoundData().answer.
    Amendment 3: they must be equal, so F04's GapguardOracle (latestRoundData) and Aave (latestAnswer, AaveOracle.sol
    L84 at c1856d5) read the same number. The USDC source "Capped USDC/USD" has no latestRoundData (F01).
  - hub.getAssetDrawnIndex(USDC assetId)
Checks against docs/CONTEXT.md and research/spike/data/aave_reserves.csv; differences are printed as DEVIATION
(they do not fail the build, per the plan) and the exit code is 1 only if a stock source's two getters disagree.
Read-only (eth_call). Usage: uv run python scripts/diag_aave_liquidation.py [--block N]
"""
from __future__ import annotations

import argparse
import csv
import sys

from _diag import Tee
from spike.chain import rpc as R

from gapguard import paths

SPOKE = "0x17905Db0e4A3514467539956c084180616AE7B8D"
CSV = paths.SPIKE / "data" / "aave_reserves.csv"
EXPECT_CFG = (1_240_000_000_000_000_000, 900_000_000_000_000_000, 9000)  # CONTEXT (F01): 1.24, 0.90, 90 %


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", type=int, default=65_944_386)
    b = ap.parse_args().block
    t = Tee(f"aave_liquidation_{b}")
    r = R.base()
    t(f"block {b} ts {r.block_ts(b)}  spoke {SPOKE}")
    cfg = r.call_fn(SPOKE, "getLiquidationConfig()", ["(uint128,uint64,uint16)"], block=b)[0]
    t(f"liquidationConfig: targetHF {cfg[0]}  hfForMaxBonus {cfg[1]}  bonusFactor {cfg[2]}  expected {EXPECT_CFG} "
      f"{'OK' if tuple(cfg) == EXPECT_CFG else 'DEVIATION'}")
    oracle = R.checksum(r.call_fn(SPOKE, "ORACLE()", ["address"], block=b)[0])
    n = r.call_fn(SPOKE, "getReserveCount()", ["uint256"], block=b)[0]
    rows = {row["reserve_id"]: row for row in csv.DictReader(open(CSV))}
    getter_mismatch = False
    for rid in range(n):
        res = r.call_fn(SPOKE, "getReserve(uint256)", ["(address,address,uint16,uint8,uint24,uint8,uint32)"],
                        ["uint256"], [rid], block=b)[0]
        und, hub, asset_id, dec, crisk, flags, key = res
        dyn = r.call_fn(SPOKE, "getDynamicReserveConfig(uint256,uint32)", ["(uint16,uint32,uint16)"],
                        ["uint256", "uint32"], [rid, key], block=b)[0]
        src = R.checksum(r.call_fn(oracle, "getReserveSource(uint256)", ["address"], ["uint256"], [rid], block=b)[0])
        price = r.call_fn(oracle, "getReservePrice(uint256)", ["uint256"], ["uint256"], [rid], block=b)[0]
        la = r.call_fn(src, "latestAnswer()", ["int256"], block=b)[0]
        try:
            lrd = r.call_fn(src, "latestRoundData()", ["uint80", "int256", "uint256", "uint256", "uint80"], block=b)[1]
        except R.RPCError:
            lrd = None
        sym = rows.get(str(rid), {}).get("symbol", "?")
        line = (f"reserve {rid} {sym:6s} dec {dec} key {key} risk {crisk} flags {flags:#04x} | CF {dyn[0]} maxBonus {dyn[1]} "
                f"fee {dyn[2]} | source {src} price {price} latestAnswer {la} latestRoundData {lrd}")
        notes = []
        if lrd is not None and lrd != la:
            notes.append("DEVIATION latestAnswer != latestRoundData.answer")
            getter_mismatch |= sym != "USDC"
        if la != price:
            notes.append("DEVIATION getReservePrice != latestAnswer")
        row = rows.get(str(rid))
        if row and sym != "USDC":
            cf_csv, mb_csv, fee_csv = (round(float(row[k]) * 1e4) for k in ("collateral_factor", "max_liquidation_bonus",
                                                                              "liquidation_fee"))
            if (dyn[0], dyn[1], dyn[2]) != (cf_csv, 10_000 + mb_csv, fee_csv):
                notes.append(f"DEVIATION vs csv (CF {cf_csv}, maxBonus {10_000 + mb_csv}, fee {fee_csv})")
        if sym == "USDC":
            idx = r.call_fn(hub, "getAssetDrawnIndex(uint256)", ["uint256"], ["uint256"], [asset_id], block=b)[0]
            notes.append(f"hub {R.checksum(hub)} assetId {asset_id} drawnIndex {idx}")
        t(line + ("  " + "; ".join(notes) if notes else "  OK"))
    t(f"AMENDMENT 3 (stock sources latestAnswer == latestRoundData.answer): {'FAIL' if getter_mismatch else 'PASS'}")
    t.save()
    return 1 if getter_mismatch else 0


if __name__ == "__main__":
    sys.exit(main())
