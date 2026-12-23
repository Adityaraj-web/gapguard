"""F10b diagnostic: the pure checks of scripts/diag_f10b_tx_times.py. Offline; every value is synthetic but the source."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from eth_abi import encode
from gapguard import paths

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import diag_f10b_tx_times as D  # noqa: E402

CROSS = "0x" + "ab" * 20
WANT = {"step": "over-borrow", "hash": "0x01", "from": "0x" + "11" * 20, "to": "0x" + "22" * 20, "status": 0, "block": 7}
SEL = {v: k for k, v in D.SELECTORS.items()}


def tx(**kw):
    return {"blockNumber": "0x7", "from": WANT["from"].upper().replace("0X", "0x"), "to": WANT["to"],
            "input": SEL["borrow"] + encode(["uint256"], [110_877_575]).hex()} | kw


def receipt(**kw):
    return {"transactionHash": "0x01", "blockNumber": "0x7", "status": "0x0", "logs": []} | kw


def cleared(xid="0x" + "cd" * 32, address=CROSS):
    r = (3, 100, 0, 0, 50, 0, 0, 0, 0, 0, 40, 30)
    data = encode([D.RESULT_T, "uint256", "uint256", "uint256"], [r, 90, 101, 95]).hex()
    return {"address": address, "topics": [D.CLEARED_TOPIC, xid], "data": "0x" + data}


def test_source_constants():
    sol = (paths.REPO / "contracts/src/cross/OpeningCross.sol").read_text()
    assert D.source_constants(sol) == {"tickBps": 10, "settleBuffer": 600, "maxBidsPerCross": 256, "minBidBudget": 10**7}
    with pytest.raises(D.Differs, match="tickBps"):
        D.source_constants(sol.replace("tickBps = 10;", "tickBps = 10 ;"))


def test_known_selectors():
    assert SEL["approve"] == "0x095ea7b3" and SEL["transfer"] == "0xa9059cbb"
    assert len(D.SELECTORS) == len(D.SIGS)


def test_check_tx_ok():
    assert D.check_tx(WANT, tx(), receipt()) == {"hash": "0x01", "block": 7, "selector": SEL["borrow"], "fn": "borrow"}


@pytest.mark.parametrize("t,r,what", [
    (None, receipt(), "not found"), (tx(), None, "not found"),
    (tx(), receipt(blockNumber="0x8"), "block"), (tx(), receipt(status="0x1"), "status"),
    (tx(to="0x" + "33" * 20), receipt(), "to"), (tx(input="0xdeadbeef"), receipt(), "selector"),
])
def test_check_tx_differences(t, r, what):
    with pytest.raises(D.Differs, match=what):
        D.check_tx(WANT, t, r)


def test_cleared_log():
    xid, v = D.cleared_log(receipt(logs=[cleared(), cleared(address="0x" + "00" * 20)]), CROSS)
    assert xid == "0x" + "cd" * 32
    assert v == {"mode": 3, "price": 100, "supply": 50, "sold": 40, "raised": 30, "floor": 90, "oraclePrice": 101, "reserve": 95}
    for logs in ([], [cleared(), cleared()]):
        with pytest.raises(D.Differs, match="Cleared logs"):
            D.cleared_log(receipt(logs=logs), CROSS)


def test_borrow_amount():
    assert D.borrow_amount(tx()["input"]) == 110_877_575
    with pytest.raises(D.Differs):
        D.borrow_amount(SEL["mint"] + "00" * 64)


def test_times_never_go_backwards():
    D.ordered([{"hash": "a", "time": 1}, {"hash": "b", "time": 1}, {"hash": "c", "time": 2}])
    with pytest.raises(D.Differs, match="backwards"):
        D.ordered([{"hash": "a", "time": 2}, {"hash": "b", "time": 1}])


def test_differs_shows_both_values():
    with pytest.raises(D.Differs, match="chain 11, committed 10"):
        D.same("tickBps", 11, 10)
