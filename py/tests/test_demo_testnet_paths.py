"""F09 testnet send paths (offline, fake RPC; no testnet call):
T1 step accounting by tx hash (forge broadcast files + our own sends), never by block range;
T2 CRE writes: hash from the CLI log or the receiver's ReportAccepted log, receipt status 1 and ReportAccepted
   for the exact report hash in that receipt;
T3 the over-borrow evidence tx: sent (cast --async, explicit gas limit), receipt status 0, revert reason confirmed
   by eth_call at the prior block."""
from __future__ import annotations

import json
import os

import pytest
from eth_utils import keccak

from gapguard.demo import chain as CH
from gapguard.demo import runner as RN
from gapguard.demo import steps as ST

A = "0x" + "11" * 20          # our wallet
R = "0x" + "22" * 20          # a receiver
H1, H2, H3 = ("0x" + c * 64 for c in "abc")
ACC_T0 = "0x" + keccak(text="ReportAccepted(uint8,uint64,bytes32)").hex()


def receipt(h, status=1, logs=(), block=5, gas=21_000, created=None):
    return {"transactionHash": h, "from": A, "to": R, "contractAddress": created, "gasUsed": hex(gas),
            "status": hex(status), "blockNumber": hex(block), "logs": list(logs)}


def accepted_log(receiver, kind, report_hex, at=7):
    rh = keccak(bytes.fromhex(report_hex[2:]))
    return {"address": receiver, "topics": [ACC_T0, "0x" + kind.to_bytes(32, "big").hex()],
            "data": "0x" + at.to_bytes(32, "big").hex() + rh.hex(), "blockNumber": hex(5),
            "transactionHash": H1, "logIndex": "0x0"}


class FakeRpc:
    """Receipts by hash (a list per hash: returned in turn, the last one repeats). eth_blockNumber only when allowed."""

    def __init__(self, receipts=None, logs=None, head=100, allow_block_number=False):
        self.receipts = {h: list(v) for h, v in (receipts or {}).items()}
        self.logs, self.head, self.allow_bn = logs or [], head, allow_block_number
        self.calls: list[tuple] = []

    def call(self, m, p=None):
        self.calls.append((m, p))
        if m == "eth_getTransactionReceipt":
            q = self.receipts.get(p[0], [None])
            return q.pop(0) if len(q) > 1 else q[0]
        if m == "eth_blockNumber":
            assert self.allow_bn, "step accounting must not scan blocks"
            return hex(self.head)
        if m == "eth_getLogs":
            f = p[0]
            lo, hi = int(f["fromBlock"], 16), int(f["toBlock"], 16)
            assert hi - lo + 1 <= 10, "eth_getLogs window above 10 blocks"
            return [lg for lg in self.logs if lo <= int(lg["blockNumber"], 16) <= hi
                    and lg["address"].lower() == f["address"].lower() and lg["topics"][: len(f["topics"])] == f["topics"]]
        raise AssertionError(m)

    def block_number(self):
        return int(self.call("eth_blockNumber"), 16)


def ex(rpc, mode="testnet"):
    kw = {"tip": 10_000_000} if mode == "dry" else {}
    x = ST.Exec(mode, rpc, "http://127.0.0.1:8545" if mode == "dry" else "$RH_TESTNET_RPC_URL", "n", {"cre": A}, **kw)
    x.poll, x.receipt_timeout = 0, 0.05
    return x


# ---------------------------------------------------------------- T1
def test_forge_broadcast_file_path():
    p = ST.forge_broadcast_file("script/Demo.s.sol:Demo", "claims(string,address,uint256[])", 46630)
    assert p == ST.CONTRACTS / "broadcast" / "Demo.s.sol" / "46630" / "claims-latest.json"


def test_forge_hashes_fresh_stale_and_empty(tmp_path):
    p = tmp_path / "run-latest.json"
    assert ST.forge_hashes(p, None, "...\nNo transactions to broadcast.\n") == []
    with pytest.raises(RuntimeError):
        ST.forge_hashes(p, None, "ONCHAIN EXECUTION COMPLETE & SUCCESSFUL.")       # missing file
    p.write_text(json.dumps({"transactions": [{"hash": H1}, {"hash": H2}]}))
    m = os.stat(p).st_mtime_ns
    with pytest.raises(RuntimeError):
        ST.forge_hashes(p, m, "ONCHAIN EXECUTION COMPLETE & SUCCESSFUL.")           # stale: not this run's file
    assert ST.forge_hashes(p, m - 1, "ONCHAIN EXECUTION COMPLETE & SUCCESSFUL.") == [H1, H2]
    p.write_text(json.dumps({"transactions": [{"hash": None}]}))
    with pytest.raises(RuntimeError):
        ST.forge_hashes(p, None, "ok")


def test_step_accounts_by_hash_without_block_scanning():
    rpc = FakeRpc({H1: [None, None, receipt(H1, gas=50_000, block=9)], H2: [receipt(H2, gas=70_000, block=10)]})
    x = ex(rpc)

    def fn():
        x.track(H1)
        x.track(H2)
        return "done"

    assert x.step("s", fn) == "done"
    r = x.records[-1]
    assert [t["hash"] for t in r["txs"]] == [H1, H2] and [t["gasUsed"] for t in r["txs"]] == [50_000, 70_000]
    assert r["txs"][0]["block"] == 9 and r["txs"][0]["status"] == 1
    assert not any(m == "eth_blockNumber" for m, _ in rpc.calls)


def test_step_timeout_names_the_hash():
    x = ex(FakeRpc({H1: [None]}))
    with pytest.raises(ST.ReceiptTimeout) as e:
        x.step("s", lambda: x.track(H1))
    assert H1 in str(e.value)


def test_step_status_zero_raises_unless_allowed():
    x = ex(FakeRpc({H1: [receipt(H1, status=0)]}))
    with pytest.raises(ST.Reverted) as e:
        x.step("s", lambda: x.track(H1))
    assert H1 in str(e.value)
    x = ex(FakeRpc({H1: [receipt(H1, status=0)]}))
    x.step("s", lambda: x.track(H1, allow_revert=True))
    assert x.records[-1]["txs"][0]["status"] == 0


# ---------------------------------------------------------------- T2
CLI = "\n".join([
    "[USER LOG] report kind 1: 2 band(s), closure 9, checkpoint freeze",
    "[USER LOG] report hex [1/1] 0x0102",
    f"[USER LOG] kind 1 → {R} gasLimit 5000000: ok txStatus 2 receiverStatus 0 tx {H1}",
    "[USER LOG] report kind 3: CLEAR TSLA closure 9",
    "[USER LOG] report hex [1/1] 0x0304",
    f"[USER LOG] kind 3 → {R} gasLimit 10000000: ok txStatus 2 receiverStatus 0 tx none",
])


def test_parse_cre_writes():
    w = ST.parse_cre_writes(CLI)
    assert w == [{"kind": 1, "receiver": R.lower(), "ok": True, "txStatus": 2, "tx": H1},
                 {"kind": 3, "receiver": R.lower(), "ok": True, "txStatus": 2, "tx": None}]


def test_accepted_in_matches_the_exact_report_hash():
    rec = receipt(H1, logs=[accepted_log(R, 1, "0x0102")])
    assert ST.accepted_in(rec, R, 1, "0x0102")
    assert not ST.accepted_in(rec, R, 1, "0x0103")            # another report
    assert not ST.accepted_in(rec, "0x" + "33" * 20, 1, "0x0102")
    assert not ST.accepted_in(rec, R, 2, "0x0102")


def test_cre_receipt_by_cli_hash_requires_status_and_accepted():
    w = {"kind": 1, "receiver": R, "ok": True, "txStatus": 2, "tx": H1}
    x = ex(FakeRpc({H1: [None, receipt(H1, logs=[accepted_log(R, 1, "0x0102")])]}))
    assert x.cre_receipt(R, 1, "0x0102", w, from_block=1)["transactionHash"] == H1
    x = ex(FakeRpc({H1: [receipt(H1)]}))                                   # mined, receiver swallowed a revert
    with pytest.raises(RuntimeError, match="ReportAccepted"):
        x.cre_receipt(R, 1, "0x0102", w, from_block=1)
    x = ex(FakeRpc({H1: [receipt(H1, status=0)]}))
    with pytest.raises(ST.Reverted):
        x.cre_receipt(R, 1, "0x0102", w, from_block=1)
    with pytest.raises(RuntimeError, match="txStatus"):
        ex(FakeRpc()).cre_receipt(R, 1, "0x0102", {**w, "ok": False, "txStatus": 1}, from_block=1)


def test_cre_receipt_falls_back_to_receiver_logs_in_10_block_windows():
    lg = accepted_log(R, 3, "0x0304")
    lg["blockNumber"] = hex(57)
    rpc = FakeRpc({H1: [receipt(H1, logs=[lg], block=57)]}, logs=[lg], head=60, allow_block_number=True)
    x = ex(rpc)
    rec = x.cre_receipt(R, 3, "0x0304", {"kind": 3, "receiver": R, "ok": True, "txStatus": 2, "tx": None}, from_block=31)
    assert rec["transactionHash"] == H1
    wins = [(int(p[0]["fromBlock"], 16), int(p[0]["toBlock"], 16)) for m, p in rpc.calls if m == "eth_getLogs"]
    assert wins[0][0] == 31 and all(b - a < 10 for a, b in wins)


def test_cre_receipt_fallback_times_out_with_a_clear_error():
    x = ex(FakeRpc(head=40, allow_block_number=True))
    with pytest.raises(ST.ReceiptTimeout, match="ReportAccepted"):
        x.cre_receipt(R, 3, "0x0304", {"kind": 3, "receiver": R, "ok": True, "txStatus": 2, "tx": None}, from_block=31)


# ---------------------------------------------------------------- T3
def test_cast_send_args_async_with_gas_limit_and_keystore():
    a = ST.cast_send_args("gapguard-tb", "/pw", 400_000, R, "0xabcd")
    assert a[:2] == ["cast", "send"] and "--async" in a and a[a.index("--gas-limit") + 1] == "400000"
    assert a[a.index("--account") + 1] == "gapguard-tb" and a[a.index("--password-file") + 1] == "/pw"
    assert "--unlocked" not in a and "--private-key" not in a and a[-2:] == [R, "0xabcd"]


def test_parse_cast_hash():
    assert ST.parse_cast_hash(0, f"{H2}\n") == H2
    with pytest.raises(RuntimeError):
        ST.parse_cast_hash(1, f"Error: something {H2}")      # non-zero exit is a failure even with a hash
    with pytest.raises(RuntimeError):
        ST.parse_cast_hash(0, "no hash here")


def test_expect_revert_needs_status_zero():
    x = ex(FakeRpc({H3: [receipt(H3, status=1)]}))
    with pytest.raises(RuntimeError, match="did not revert"):
        x.step("ob", lambda: x.check_reverted(H3), expect_revert=True)
    x = ex(FakeRpc({H3: [None, receipt(H3, status=0, block=12)]}))
    rec = x.step("ob", lambda: x.check_reverted(H3), expect_revert=True)
    assert int(rec["blockNumber"], 16) == 12


def test_over_borrow_evidence_from_receipt_and_prior_block_call():
    m = CH.Abi.load("GapguardMarket")
    sel = [k for k, e in m.errors.items() if e["name"] == "HealthFactorBelowOne"][0]
    hf_data = sel + (972891949055072678).to_bytes(32, "big").hex()

    class Rpc:
        def __init__(self, data):
            self.data, self.at = data, None

        def eth_call(self, to, data, frm=None, block="latest"):
            self.at = block
            raise CH.RpcError({"code": 3, "message": "execution reverted", "data": self.data})

    rpc = Rpc(hf_data)
    ev = RN.revert_evidence(rpc, m, R, "0x", A, receipt(H3, status=0, block=12))
    assert ev == {"reverted": True, "hash": H3, "error": "HealthFactorBelowOne", "hf": 972891949055072678}
    assert rpc.at == 11
    with pytest.raises(RuntimeError):
        RN.revert_evidence(rpc, m, R, "0x", A, receipt(H3, status=1, block=12))
    with pytest.raises(RuntimeError):
        RN.revert_evidence(Rpc("0x" + "00" * 4), m, R, "0x", A, receipt(H3, status=0, block=12))


# ---------------------------------------------------------------- budget --live (read-only estimates)
from gapguard.demo import budget as BG  # noqa: E402


class EstRpc:
    def __init__(self, est, tip=0):
        self.est, self.tip, self.calls = est, tip, []

    def call(self, m, p=None):
        self.calls.append((m, p))
        if m == "eth_estimateGas":
            tx = p[0]
            if "to" in tx:
                assert tx["value"] == "0x0"
                return hex(21_000)
            v = self.est[tx["data"]]
            if v is None:
                raise CH.RpcError({"code": 3, "message": "execution reverted", "data": "0x"})
            return hex(v)
        if m == "eth_maxPriorityFeePerGas":
            return hex(self.tip)
        raise AssertionError(m)


def test_estimate_creations_derives_the_reverting_ones_from_the_max_ratio():
    codes = {"A": b"\x01", "B": b"\x02", "M": b"\x03"}
    used = {"A": 1000, "B": 2000, "M": 4000}
    rpc = EstRpc({"0x01": 1010, "0x02": 2040, "0x03": None})
    out = {r["contract"]: r for r in BG.estimate_creations(rpc, codes, used, A)}
    assert out["A"] == {"contract": "A", "source": "live", "live_estimate": 1010, "anvil_gas_used": 1000, "ratio": 1.01}
    assert out["B"]["ratio"] == 1.02
    assert out["M"]["source"] == "derived" and out["M"]["live_estimate"] is None
    assert out["M"]["derived_estimate"] == 4080 and out["M"]["ratio"] == 1.02     # ceil(4000 × max ratio)
    assert "dependencies" in out["M"]["note"]


def test_estimate_creations_needs_one_live_estimate():
    with pytest.raises(RuntimeError):
        BG.estimate_creations(EstRpc({"0x01": None}), {"A": b"\x01"}, {"A": 10}, A)


def test_fee_reads_transfer_with_value_zero_and_the_tip():
    rpc = EstRpc({}, tip=0)
    assert BG.fee_reads(rpc, A) == {"plain_transfer_estimate": 21_000, "eth_maxPriorityFeePerGas_wei": 0}


# ---------------------------------------------------------------- E6 preflight before every testnet step
def test_max_step_gas_by_role_from_the_committed_dry_runs():
    from gapguard.demo import gas as GS
    m = RN.max_step_gas_by_role()
    assert m["deployer"] == 19_060_148            # the Deploy.s.sol step
    assert m["cre"] == 987_874                    # ENLIST TSLA, 2 users (2020-03-13)
    assert set(m) <= set(RN.BK.ROLES) and all(g > 0 for g in m.values())
    assert GS.MARGIN == 3


def test_forge_runs_the_preflight_with_its_senders_before_sending():
    from gapguard.demo import gas as GS
    x = ex(FakeRpc())
    seen = []

    def short(step, senders):
        seen.append((step, senders))
        raise GS.Short(f"stop before step {step}: {senders[0]} needs 1 wei, holds 0")

    x.preflight = short
    with pytest.raises(GS.Short, match="stop before step seed"):
        x.step("seed", x.forge, "script/Seed.s.sol:Seed", "run(string)", ["n"], [A.upper().replace("0X", "0x")])
    assert seen == [("seed", [A])] and x.records == []      # forge never ran: no subprocess, no record


def test_testnet_preflight_checks_only_the_senders():
    from gapguard.demo import gas as GS

    class R:
        def gas_price(self):
            return 10_000_000

        def balance(self, a):
            return {A: 10**15}.get(a, 0)

    C = "0x" + "44" * 20
    pf = RN.testnet_preflight(R(), {"deployer": A, "cre": C}, {"deployer": 19_060_148, "cre": 987_874})
    pf("deploy", [A])                                   # the unfunded cre wallet is not a sender: no stop
    with pytest.raises(GS.Short) as e:
        pf("cre clear", [C])
    assert C in str(e.value) and str(int(987_874 * 10_000_000 * 1.3)) in str(e.value)
