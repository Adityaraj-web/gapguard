"""F09: generated script configs (gg demo params) come from their sources and are committed in sync."""
from __future__ import annotations

import json

from gapguard.demo import params as P


def test_market_from_csv_and_aave_params():
    m = P.market_config()
    assert m["collateral"]["TSLA"] == {"symbol": "TSLAc", "collateralFactor": 6500, "maxLiquidationBonus": 10550,
                                       "liquidationFee": 1000, "initialPrice": "41623000000"}
    assert m["collateral"]["AMZN"]["collateralFactor"] == 7300
    lc = m["liquidationConfig"]
    assert (lc["targetHealthFactor"], lc["healthFactorForMaxBonus"], lc["liquidationBonusFactor"]) == (
        str(124 * 10**16), str(9 * 10**17), 9000)
    assert "aave_reserves.csv" in m["_source"]


def test_chain_46630():
    c = P.chain_config(46630)
    assert c["chainId"] == 46630 and c["network"] == "robinhood-testnet"
    assert c["forwarder"] == "0x0b93082D9b3C7C97fAcd250082899BAcf3af3885"
    assert c["chainSelector"] == "2032988798112970440"
    assert c["stocks"]["TSLA"] == "0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E"
    assert c["stocks"]["AMZN"] == "0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02"
    assert len(c["shadowAssets"]) == 7 and all(a.lower().startswith("0xb2") for a in c["shadowAssets"])
    assert c["explorer"] == "https://explorer.testnet.chain.robinhood.com"


def test_chain_31337_deploys_mocks():
    c = P.chain_config(31337)
    assert c["stocks"] is None and c["forwarder"] is None


def test_committed_files_in_sync():
    assert P.check() == [], "run: uv run gg demo params"


def test_check_detects_drift(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "CONFIG_DIR", tmp_path)
    P.write()
    p = tmp_path / "market.json"
    d = json.loads(p.read_text())
    d["collateral"]["TSLA"]["collateralFactor"] = 1
    p.write_text(json.dumps(d))
    assert any("market.json" in x for x in P.check())
