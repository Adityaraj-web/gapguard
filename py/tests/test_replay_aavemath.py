"""F08 A2: the integer Python port of F05 LiquidationMath reproduces every case in
contracts/test/vectors/liquidation.json exactly (every field, 0 wei, reverts included)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gapguard.replay import aavemath as AM

_V = json.loads((Path(__file__).parents[2] / "contracts" / "test" / "vectors" / "liquidation.json").read_text())
CASES = _V["cases"]
CFG = AM.LiquidationConfig(1_240_000_000_000_000_000, 900_000_000_000_000_000, 9000)


def _colls(inp):
    return [AM.MarketCollateral(int(c["amount"]), int(c["price"]), int(c["decimals"]), int(c["collateralFactor"]),
                                int(c["maxLiquidationBonus"]), int(c["liquidationFee"])) for c in inp["collaterals"]]


def _run(inp) -> dict:
    colls, idx, debt = _colls(inp), int(inp["collateralIndex"]), int(inp["debt"])
    dp, dd, mr = int(inp["debtPrice"]), int(inp["debtDecimals"]), int(inp["maxRepay"])
    try:
        a, acct = AM.market_liquidation(colls, idx, debt, dp, dd, mr, CFG)
    except AM.MustNotLeaveDust:
        acct = AM.market_account_data(colls, debt, dp, dd)
        return {"reverts": True, "error": "MustNotLeaveDust", "healthFactor": acct.health_factor,
                "totalCollateralValue": acct.total_collateral_value, "totalDebtValueRay": acct.total_debt_value_ray,
                "activeCollateralCount": acct.active_collateral_count}
    return {"reverts": False, "healthFactor": acct.health_factor, "totalCollateralValue": acct.total_collateral_value,
            "totalDebtValueRay": acct.total_debt_value_ray, "activeCollateralCount": acct.active_collateral_count,
            "liquidationBonus": a.liquidation_bonus, "repay": a.repay, "seized": a.seized,
            "toLiquidator": a.to_liquidator, "protocolFee": a.protocol_fee,
            "deficit": AM.is_deficit(a.collateral_shares_to_liquidate == colls[idx].amount,
                                     a.drawn_shares_to_liquidate == debt, acct.active_collateral_count,
                                     acct.borrow_count)}


def _expected(e: dict) -> dict:
    return {k: (v if isinstance(v, bool) or k == "error" else int(v)) for k, v in e.items()}


def test_vector_file():
    assert int(_V["count"]) == len(CASES) == 155
    assert _V["config"] == ("targetHealthFactor 1240000000000000000, healthFactorForMaxBonus 900000000000000000, "
                            "liquidationBonusFactor 9000")


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_liquidation_vector(case):
    assert _run(case["inputs"]) == _expected(case["expected"])


@pytest.mark.parametrize("case", [c for c in CASES if not c["expected"]["reverts"]][:40], ids=lambda c: c["id"])
def test_liquidator_receives_seized_minus_fee(case):
    e = case["expected"]
    assert int(e["toLiquidator"]) == int(e["seized"]) - int(e["protocolFee"])


def test_bonus_regions():
    mb = 10_550
    assert AM.liquidation_bonus(CFG.hf_for_max_bonus, CFG.bonus_factor, 900_000_000_000_000_000, mb) == mb
    assert AM.liquidation_bonus(CFG.hf_for_max_bonus, CFG.bonus_factor, 10**18 - 1, mb) == 10_495
    assert AM.liquidation_bonus(CFG.hf_for_max_bonus, CFG.bonus_factor, 95 * 10**16, mb) == 10_522


def test_no_debt_hf_is_max():
    acct = AM.market_account_data([AM.MarketCollateral(10**8, 10**10, 8, 7000, 10_550, 1000)], 0, 10**8, 6)
    assert acct.health_factor == 2**256 - 1 and acct.borrow_count == 0
