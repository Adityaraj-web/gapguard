"""F09 L1 (parent-chain posting) gas on 46630, offline with a fake RPC: the committed calldata covers every dry-run
transaction, NodeInterface encoding, the per-transaction total (Anvil execution + live L1), the budget (Σ total ×
price × 3 per wallet), the upfront preflight, and where the live budget is written."""
from __future__ import annotations

import json

import pytest
from eth_abi import decode, encode

from gapguard.demo import book as BK
from gapguard.demo import budget as BG
from gapguard.demo import gas as GS
from gapguard.demo import l1 as L1
from gapguard.demo import runner as RN

A = "0x" + "11" * 20
B = "0x" + "22" * 20


class NodeRpc:
    """eth_call to NodeInterface → (l1 gas = per_byte × calldata bytes + base, basefee, l1BaseFeeEstimate)."""

    def __init__(self, per_byte=10, base=1000, basefee=10_000_000, gp=10_000_000, balances=None):
        self.per_byte, self.base, self.basefee, self.gp = per_byte, base, basefee, gp
        self.balances, self.calls = balances or {}, 0

    def call(self, m, p=None):
        if m == "eth_maxPriorityFeePerGas":
            return "0x0"
        assert m == "eth_call" and p[0]["to"].lower() == L1.NODE_INTERFACE.lower()
        assert p[0]["data"].startswith(L1.SEL_L1)
        self.calls += 1
        _, _, data = decode(["address", "bool", "bytes"], bytes.fromhex(p[0]["data"][10:]))
        g = self.per_byte * len(data) + self.base
        return "0x" + encode(["uint64", "uint256", "uint256"], [g, self.basefee, 7]).hex()

    def gas_price(self):
        return self.gp

    def block(self, tag="latest"):
        return {"baseFeePerGas": hex(self.basefee)}

    def balance(self, a):
        return self.balances.get(a.lower(), 0)


# ---------------------------------------------------------------- calldata coverage (committed)
def test_committed_calldata_covers_every_dry_run_transaction():
    rows = L1.transactions()
    hashes = {t["hash"] for f in (RN.RUNS / "anvil").glob("*/txs.json") for t in json.loads(f.read_text())}
    assert {r["hash"] for r in rows} == hashes and len(rows) == 248
    src = {r["source"] for r in rows}
    assert src == {"broadcast", "rebuilt:prediction", "rebuilt:band", "rebuilt:enlist", "rebuilt:clear"}
    ob = [r for r in rows if r["step"].startswith("over-borrow")]
    assert len(ob) == 3 and all(r["source"] == "rebuilt:prediction" and r["input"].startswith("0xc5ebeaec") for r in ob)
    cre = [r for r in rows if r["step"].startswith("cre ")]
    assert len(cre) == 21 and all(r["source"].startswith("rebuilt:") and r["to"] == L1.CH.FORWARDER.lower() for r in cre)
    assert all(r["source"] == "broadcast" for r in rows if not r["step"].startswith(("cre ", "over-borrow")))
    creates = [r for r in rows if r["create"]]
    assert len(creates) == 9 and all(r["to"] is None for r in creates)
    assert all(r["role"] in BK.ROLES for r in rows)


def test_node_interface_call_and_cache():
    rpc = NodeRpc(per_byte=10, base=1000)
    pr = L1.Pricer(rpc, ttl=60, clock=lambda: 0.0)
    assert pr.l1(A, False, "0x" + "ab" * 36) == 10 * 36 + 1000
    assert pr.l1(A, False, "0x" + "ab" * 36) == 1360 and rpc.calls == 1         # cached
    assert pr.l1(None, True, "0x" + "cd" * 100) == 2000                         # creation: to = 0x0
    assert pr.facts == {"basefee": 10_000_000, "l1BaseFeeEstimate": 7}


def test_pricer_refreshes_after_ttl():
    t = [0.0]
    rpc = NodeRpc()
    pr = L1.Pricer(rpc, ttl=60, clock=lambda: t[0])
    pr.l1(A, False, "0x01")
    t[0] = 61.0
    pr.l1(A, False, "0x01")
    assert rpc.calls == 2


# ---------------------------------------------------------------- budget = Σ (Anvil + live L1) × price × 3
def _rows():
    return [{"hash": "0x1", "role": "deployer", "run": "deploy", "step": "deploy", "anvil_gas": 1_000_000, "to": None,
             "create": True, "input": "0x" + "00" * 50, "source": "broadcast"},
            {"hash": "0x2", "role": "cre", "run": "s", "step": "cre band", "anvil_gas": 500_000, "to": A,
             "create": False, "input": "0x" + "00" * 10, "source": "fixture:band"},
            {"hash": "0x3", "role": "cre", "run": "s", "step": "cre clear", "anvil_gas": 600_000, "to": A,
             "create": False, "input": "0x" + "00" * 20, "source": "fixture:clear"}]


def test_costs_and_budget_per_wallet():
    rpc = NodeRpc(per_byte=10, base=1000, gp=10_000_000)
    rows = L1.costs(_rows(), L1.Pricer(rpc, clock=lambda: 0.0))
    assert [r["l1_gas"] for r in rows] == [1500, 1100, 1200]
    assert [r["total"] for r in rows] == [1_001_500, 501_100, 601_200]
    rep = BG.live_report(rows, gas_price=10_000_000, balances={"deployer": 2 * 10**16})
    assert rep["gas_per_wallet"] == {"deployer": 1_001_500, "cre": 1_102_300}
    assert rep["budget_wei_per_wallet"]["cre"] == 1_102_300 * 10_000_000 * 3
    assert rep["need_wei"] == (1_001_500 + 1_102_300) * 10_000_000 * 3
    assert rep["anvil_only_need_wei"] == (1_000_000 + 1_100_000) * 10_000_000 * 3
    assert rep["ok"] is True and rep["l1_share"] > 0


# ---------------------------------------------------------------- preflight: per-transaction totals, upfront
def test_rebuilt_cre_calls_have_the_delivered_shape():
    rows = {r["step"]: r for r in L1.transactions() if r["run"] == "2020-03-13"}
    band = rows["cre band freeze: 2 band(s), closure 90000001, checkpoint freeze"]
    enl = rows["cre enlist: ENLIST TSLA 2 user(s)"]
    clr = rows["cre clear: CLEAR TSLA closure 90000001"]
    _, raw, _, _ = decode(["address", "bytes", "bytes", "bytes[]"], bytes.fromhex(band["input"][10:]))
    rep = raw[109:]                                             # 109-byte forwarder header, then the report
    kind, _, _, payload = decode(["uint8", "uint64", "uint64", "bytes"], rep)
    ups = decode(["(address,uint64,uint256,uint256,uint256,uint256,uint8,uint8,bool)[]"], payload)[0]
    assert kind == 1 and len(ups) == 2 and {u[1] for u in ups} == {90000001}
    assert len(bytes.fromhex(enl["input"][2:])) > len(bytes.fromhex(clr["input"][2:]))


def test_preflight_forge_sender_needs_its_worst_step_at_gas_limit_times_max_fee():
    rows = _rows()
    rpc = NodeRpc(per_byte=10, base=1000, gp=10_000_000, balances={B: 10**18})
    pf = RN.testnet_preflight(rpc, {"deployer": A, "cre": B}, rows, pricer=L1.Pricer(rpc, clock=lambda: 0.0))
    need = L1.gas_limit(1_001_500, 0) * 2 * 10_000_000            # (exec + L1) × 1.3 × maxFee (2 × base fee)
    rpc.balances = {A.lower(): need - 1}
    with pytest.raises(GS.Short) as e:
        pf("deploy", [A])
    assert str(need) in str(e.value)
    rpc.balances = {A.lower(): need}
    pf("deploy", [A])
    pf("seed", [B.upper().replace("0X", "0x")[:2] + "ff" * 20])  # not one of our wallets: nothing to check


def test_upfront_rule_is_forge_and_bind_defaults():
    assert L1.BASEFEE_MULTIPLIER == 2                            # maxFee = 2 × base fee + tip
    assert L1.gas_limit(1000, 0) == 1300                         # forge -g 130


# ---------------------------------------------------------------- outputs: live budget never overwrites the Anvil one
def test_budget_output_paths():
    assert BG.budget_path(live=True) == RN.RUNS / "testnet" / "budget.json"
    assert BG.budget_path(live=False) == RN.RUNS / "anvil" / "budget.json"


# ---------------------------------------------------------------- gas limits: (execution + live L1) × 1.3
def test_gas_limit_rule():
    assert L1.gas_limit(132_345, 0) == 172_049                    # ceil(132,345 × 1.3)
    assert L1.gas_limit(135_615, 943_199) == 1_402_459            # ceil(1,078,814 × 1.3)
    assert L1.gas_limit(1, 1) == 3


def test_overborrow_execution_gas_from_the_committed_runs():
    assert RN.overborrow_exec_gas() == 135_615                     # max of 132,345 / 132,345 / 135,615


def test_overborrow_gas_limit_reads_l1_just_before_sending():
    rpc = NodeRpc(per_byte=10, base=1000)
    data = "0xc5ebeaec" + "00" * 32                                # borrow(uint256): 36 bytes
    g = RN.overborrow_gas(data, A, rpc=rpc, dry=False)
    assert g == {"exec": 135_615, "l1": 1360, "gasLimit": L1.gas_limit(135_615, 1360)} and rpc.calls == 1
    g2 = RN.overborrow_gas(data, A, rpc=rpc, dry=False)            # never cached: a fresh read per send
    assert rpc.calls == 2 and g2 == g


def test_overborrow_gas_limit_dry_has_no_l1():
    class NoNode:
        def call(self, *a):
            raise AssertionError("the Anvil fork has no NodeInterface: never called in a dry run")
    assert RN.overborrow_gas("0xc5ebeaec" + "00" * 32, A, rpc=NoNode(), dry=True) == \
        {"exec": 135_615, "l1": 0, "gasLimit": L1.gas_limit(135_615, 0)}


def test_no_fixed_overborrow_gas_constant_left():
    assert not hasattr(RN, "OVERBORROW_GAS")
