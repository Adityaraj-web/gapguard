"""F09 runner pieces (offline): guards, the forwarder header, ABI decoding, CRE log parsing, forge arguments,
the exact compare, gas budget and preflight, the workflow config."""
from __future__ import annotations

import pytest
from eth_abi import encode

from gapguard.demo import chain as CH
from gapguard.demo import compare as CMP
from gapguard.demo import gas as GS
from gapguard.demo import steps as ST
from gapguard.demo import wconfig as WC

A = "0x" + "11" * 20
B = "0x" + "22" * 20


# ---------------------------------------------------------------- guards (E7, D-019, Q11)
def test_dry_run_guard():
    CH.guard_dry("http://127.0.0.1:8545", "anvil/v1.8.7", 46630)
    CH.guard_dry("http://127.0.0.1:8545", "anvil/v1.8.7", 31337)
    for url, client, cid in [("http://localhost.evil.com:8545", "anvil/v1", 46630),
                             ("https://rpc.testnet.chain.robinhood.com", "anvil/v1", 46630),
                             ("http://127.0.0.1:8545", "Geth/v1.13", 46630),
                             ("http://127.0.0.1:8545", "anvil/v1", 8453),
                             ("http://127.0.0.1:8545", "anvil/v1", 1)]:
        with pytest.raises(CH.GuardError):
            CH.guard_dry(url, client, cid)


def test_testnet_guard():
    CH.guard_testnet("https://rpc.testnet.example", "nitro/v3", 46630)
    for url, client, cid in [("http://127.0.0.1:8545", "nitro/v3", 46630), ("https://x", "anvil/v1", 46630),
                             ("https://x", "nitro/v3", 8453), ("https://x", "nitro/v3", 1)]:
        with pytest.raises(CH.GuardError):
            CH.guard_testnet(url, client, cid)


def test_url_is_never_in_errors():
    with pytest.raises(CH.GuardError) as e:
        CH.guard_dry("https://secret-host.example/v2/KEY123", "anvil/v1", 46630)
    assert "KEY123" not in str(e.value) and "secret-host" not in str(e.value)


# ---------------------------------------------------------------- forwarder header (D2)
def test_raw_report_layout():
    rep = bytes.fromhex("ab" * 40)
    raw = CH.raw_report(rep, owner=A, name=b"gapguard\x00\x00", execution_id=b"\x01" * 32, timestamp=7)
    assert len(raw) == 109 + 40
    assert raw[109:] == rep
    meta = raw[45:109]
    assert meta[32:42] == b"gapguard\x00\x00" and meta[42:62] == bytes.fromhex(A[2:])


# ---------------------------------------------------------------- ABI
def test_abi_round_trip_and_log_decode():
    reg = CH.Abi.load("BandRegistry")
    data = reg.call("bandFor", A, 7)
    assert data.startswith("0x") and len(data) == 2 + 8 + 128
    ev = reg.events_by_name["BandUpdated"]
    log = {"address": B, "topics": [ev.topic0, "0x" + "00" * 12 + A[2:], "0x" + (7).to_bytes(32, "big").hex()],
           "data": "0x" + encode(["uint256", "uint256", "uint256", "uint256", "uint8", "uint8", "bool"],
                                 [1, 2, 3, 4, 0, 1, False]).hex(), "blockNumber": "0x5", "transactionHash": "0x" + "aa" * 32,
           "logIndex": "0x0"}
    d = reg.decode_log(log)
    assert d["event"] == "BandUpdated" and d["asset"].lower() == A and d["closureId"] == 7
    assert (d["anchor"], d["lo"], d["hi"], d["fallbackLo"], d["checkpoint"]) == (1, 2, 3, 4, 1)


def test_bytes32_hex_string_round_trips_into_calls():
    cx = CH.Abi.load("OpeningCross")
    xid = "0x" + "2f" * 32                                   # how ret()/decode_log shape a bytes32
    data = cx.call("tickBudget", xid, 7)
    assert data == cx.call("tickBudget", bytes.fromhex("2f" * 32), 7)
    assert data[10:74] == "2f" * 32
    for bad in ("0x" + "2f" * 31, "0x" + "2f" * 33, "0x" + "zz" * 32):
        with pytest.raises(ValueError):
            cx.call("tickBudget", bad, 7)


def test_tuple_event_decodes_struct():
    cx = CH.Abi.load("OpeningCross")
    ev = cx.events_by_name["Cleared"]
    res = tuple(range(1, 13))
    log = {"address": B, "topics": [ev.topic0, "0x" + "cd" * 32],
           "data": "0x" + encode(["(uint8,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256)",
                                  "uint256", "uint256", "uint256"], [res, 9, 10, 11]).hex(),
           "blockNumber": "0x1", "transactionHash": "0x" + "aa" * 32, "logIndex": "0x0"}
    d = cx.decode_log(log)
    assert d["result"]["mode"] == 1 and d["result"]["raised"] == 12 and d["reserve"] == 11


# ---------------------------------------------------------------- CRE simulate output
def test_parse_cre_reports():
    out = "\n".join([
        "2026-12-15T10:00:00Z [USER LOG] at 1 target local phase FROZEN closure demo",
        "[USER LOG] report kind 1: BAND 2 asset(s)",
        "[USER LOG] report hex [1/2] 0xabcd",
        "[USER LOG] report hex [2/2] ef01",
        "[USER LOG] kind 1 → 0x1111111111111111111111111111111111111111 gasLimit 5000000: ok simulated",
        "[USER LOG] report kind 3: CLEAR TSLA closure 90000001",
        "[USER LOG] report hex [1/1] 0x0203",
    ])
    r = ST.parse_cre_reports(out)
    assert r == [(1, "0xabcdef01", "BAND 2 asset(s)"), (3, "0x0203", "CLEAR TSLA closure 90000001")]
    with pytest.raises(ValueError):
        ST.parse_cre_reports("[USER LOG] report kind 1: X\n[USER LOG] report hex [1/2] 0xab")


# ---------------------------------------------------------------- forge arguments (no secret ever)
def test_forge_args_dry_and_testnet():
    d = ST.forge_args("dry", "http://127.0.0.1:8545", [A, B], {}, tip=10_000_000)
    assert d[:4] == ["--rpc-url", "http://127.0.0.1:8545", "--broadcast", "--unlocked"] and "--sender" in d
    t = ST.forge_args("testnet", "https://rpc.example/v2/KEY", [A, B], {A: "gapguard-dev", B: "gapguard-b1"},
                      password_env="ETH_PASSWORD")
    assert t.count("--account") == 2 and t.count("--password-file") == 2
    assert "gapguard-dev" in t and "gapguard-b1" in t and "--unlocked" not in t
    with pytest.raises(CH.GuardError):
        ST.forge_args("dry", "https://remote", [A], {}, tip=1)
    with pytest.raises(ST.MissingAccount):
        ST.forge_args("testnet", "https://rpc.example/v2/KEY", [A], {})


# ---------------------------------------------------------------- dry-run fees: tip = live 46630 eth_gasPrice
def test_dry_fee_fields_use_live_price_as_tip():
    tip = 10_000_000                                  # 0.01 gwei, as read from 46630
    f = ST.dry_fee_fields(base_fee=767, tip=tip)
    assert f == {"maxPriorityFeePerGas": hex(tip), "maxFeePerGas": hex(767 + tip)}
    for bad in (None, 0, -1):
        with pytest.raises(ValueError):
            ST.dry_fee_fields(767, bad)


def test_forge_args_dry_priority_fee_and_testnet_never_hardcodes_a_tip():
    d = ST.forge_args("dry", "http://127.0.0.1:8545", [A], {}, tip=10_000_000)
    i = d.index("--priority-gas-price")
    assert d[i + 1] == "10000000"
    for bad in (None, 0):
        with pytest.raises(ValueError):
            ST.forge_args("dry", "http://127.0.0.1:8545", [A], {}, tip=bad)
    t = ST.forge_args("testnet", "https://rpc.example/v2/KEY", [A], {A: "gapguard-dev"})
    assert not any("price" in x or "fee" in x for x in t)      # testnet fees come from the RPC
    with pytest.raises(ValueError):
        ST.forge_args("testnet", "https://rpc.example/v2/KEY", [A], {A: "gapguard-dev"}, tip=1)


def test_dry_send_carries_fee_fields():
    sent = []

    class FakeRpc:
        def block(self, tag="latest"):
            return {"baseFeePerGas": hex(767)}

        def call(self, m, p=None):
            if m == "eth_getTransactionReceipt":
                return {"transactionHash": p[0], "status": "0x1"}
            sent.append((m, p))
            return "0x" + "ab" * 32

    x = ST.Exec("dry", FakeRpc(), "http://127.0.0.1:8545", "local-fork", {"cre": A}, tip=10_000_000)
    x.send(A, B, "0x", gas=21_000)
    tx = sent[-1][1][0]
    assert tx["maxPriorityFeePerGas"] == hex(10_000_000) and tx["maxFeePerGas"] == hex(767 + 10_000_000)
    with pytest.raises(ValueError):
        ST.Exec("dry", FakeRpc(), "http://127.0.0.1:8545", "local-fork", {"cre": A})


# ---------------------------------------------------------------- dry sends wait for the receipt and check status
H = "0x" + "ab" * 32


class _ReceiptRpc:
    def __init__(self, receipts):
        self.receipts, self.polls = list(receipts), 0

    def block(self, tag="latest"):
        return {"baseFeePerGas": hex(767)}

    def call(self, m, p=None):
        if m == "eth_sendTransaction":
            return H
        assert m == "eth_getTransactionReceipt" and p == [H]
        self.polls += 1
        return self.receipts.pop(0) if len(self.receipts) > 1 else self.receipts[0]


def _exec(rpc):
    return ST.Exec("dry", rpc, "http://127.0.0.1:8545", "local-fork", {"cre": A}, tip=10_000_000)


def test_dry_send_polls_null_receipts_until_mined():
    ok = {"transactionHash": H, "status": "0x1"}
    rpc = _ReceiptRpc([None, None, ok])
    assert _exec(rpc).send(A, B, "0x", poll=0) == ok and rpc.polls == 3


def test_dry_send_times_out_with_hash_and_last_response():
    rpc = _ReceiptRpc([None])
    with pytest.raises(ST.ReceiptTimeout) as e:
        _exec(rpc).send(A, B, "0x", poll=0, timeout=0.01)
    assert H in str(e.value) and "last response: None" in str(e.value) and rpc.polls >= 1


def test_dry_send_status_zero_raises_with_hash():
    bad = {"transactionHash": H, "status": "0x0"}
    with pytest.raises(ST.Reverted) as e:
        _exec(_ReceiptRpc([None, bad])).send(A, B, "0x", poll=0)
    assert H in str(e.value)
    assert _exec(_ReceiptRpc([bad])).send(A, B, "0x", poll=0, allow_revert=True) == bad   # the over-borrow evidence tx


# ---------------------------------------------------------------- compare (E4)
def test_compare_is_exact_and_lists_every_field():
    p = {"crosses": {"TSLA": {"price": 5, "lots": [{"repay": 1, "seized": 2}]}}, "badDebt": 0}
    assert CMP.diff(p, p) == []
    o = {"crosses": {"TSLA": {"price": 6, "lots": [{"repay": 1, "seized": 3}]}}, "badDebt": 0}
    d = CMP.diff(p, o)
    assert {x["path"] for x in d} == {"crosses.TSLA.price", "crosses.TSLA.lots[0].seized"}
    assert CMP.diff(p, {"crosses": {"TSLA": {"price": 5, "lots": []}}, "badDebt": 0})[0]["path"] == "crosses.TSLA.lots"
    assert CMP.diff({"a": 1}, {"a": True})                    # bool is not int here
    assert CMP.diff({"a": 1}, {})[0]["observed"] == CMP.MISSING


# ---------------------------------------------------------------- gas (E6, F4)
def test_gas_per_wallet_and_budget():
    steps = [{"step": "deploy", "txs": [{"from": A, "gasUsed": 1_000_000}, {"from": A, "gasUsed": 500_000}]},
             {"step": "bids", "txs": [{"from": B, "gasUsed": 200_000}]}]
    w = GS.per_wallet(steps)
    assert w == {A.lower(): 1_500_000, B.lower(): 200_000}
    b = GS.budget(w, gas_price=10**7, margin=3)
    assert b[A.lower()] == 1_500_000 * 10**7 * 3
    assert GS.covers(b, 2 * 10**16)["ok"] is True
    assert GS.covers(b, 10**12)["ok"] is False


def test_preflight_stops_before_a_short_step():
    with pytest.raises(GS.Short) as e:
        GS.preflight("seed", {A: 300_000}, gas_price=10**7, balances={A: 10**9}, factor=1.3)
    assert "seed" in str(e.value)
    GS.preflight("seed", {A: 300_000}, gas_price=10**7, balances={A: 10**13}, factor=1.3)


# ---------------------------------------------------------------- workflow config (Q2, Q14)
def test_workflow_config_has_one_closure_and_all_addresses():
    dep = {"contracts": {n: {"address": "0x" + f"{i:040x}"} for i, n in enumerate(
        ["BandRegistry", "GapguardOracle", "GapguardMarket", "OpeningCross", "CrossKeeper", "FeedTSLA", "FeedAMZN"], 1)},
           "stocks": {"TSLA": A, "AMZN": B}}
    w = {"closureId": 90000001, "freezeStart": 1000, "resumeAt": 2200, "crossEndsAt": 3400}
    c = WC.workflow_config("local", dep, w, checkpoints={"freeze": 1000, "mid": 1300, "late": 1600, "resume": 1900})
    assert c["target"] == "local" and c["registry"] == c["bandReceiver"] == dep["contracts"]["BandRegistry"]["address"]
    s = c["schedule"]
    assert len(s) == 1 and s[0]["closureId"] == 90000001 and [k["name"] for k in s[0]["checkpoints"]] == \
        ["freeze", "mid", "late", "resume"]
    assert c["keeper"]["keeper"] == dep["contracts"]["CrossKeeper"]["address"]
    assert [a["asset"] for a in c["assets"]] == [A, B]
    with pytest.raises(ValueError):
        WC.workflow_config("local", dep, {**w, "resumeAt": 900}, checkpoints={"freeze": 1000})


def test_window_timeline():
    w, cp, t = WC.demo_window(90000003, now=1_000_000)
    assert w["freezeStart"] == 1_000_000 + 300 and w["resumeAt"] == 1_000_000 + 1500
    assert w["crossEndsAt"] == 1_000_000 + 2700 and t["clearAt"] == w["crossEndsAt"] - 600
    assert [cp[k] - 1_000_000 for k in ("freeze", "mid", "late", "resume")] == [300, 600, 900, 1200]


# ---------------------------------------------------------------- observe ↔ project round trip (offline)
class _FakeChain:
    def __init__(self, stocks):
        self.stocks = stocks
        self.asset_ticker = {a.lower(): t for t, a in stocks.items()}


def _events_from(pred: dict, stocks: dict, cid: int) -> list[dict]:
    """The events a chain run that matches `pred` exactly would emit (decoded form)."""
    ev, bid_id = [], 0
    cps = ("freeze", "mid", "late", "resume")
    for t, bd in pred["bands"].items():
        for k, b in bd.items():
            ev.append({"event": "BandUpdated", "asset": stocks[t].lower(), "closureId": cid, "checkpoint": cps.index(k),
                       **{f: b[f] for f in ("anchor", "lo", "hi", "fallbackLo", "mode")}})
    for t, c in pred["crosses"].items():
        xid = f"x{t}"
        if t == "TSLA" or c["lots"]:
            ev.append({"event": "CrossOpened", "crossId": xid, "asset": stocks[t].lower(), "closureId": cid,
                       "floor": c["floor"], "tickSize": c["tickSize"]})
        if t == "TSLA":
            bid_id += 1
            fb = pred["frozenBid"]
            ev += [{"event": "BidPlaced", "crossId": xid, "bidId": bid_id, "bidder": fb["bidder"].lower(), "tick": 0,
                    "price": fb["price"], "budget": fb["budget"]}, {"event": "BidWithdrawn", "bidId": bid_id}]
        for i, lt in enumerate(c["lots"]):
            ev.append({"event": "LotEnlisted", "crossId": xid, "lotIndex": i, "user": lt["who"].lower(),
                       "repay": lt["repay"], "seized": lt["seized"], "protocolFee": lt["protocolFee"]})
        for b in c["bids"]:
            bid_id += 1
            ev.append({"event": "BidPlaced", "crossId": xid, "bidId": bid_id, "bidder": b["bidder"].lower(),
                       "tick": b["tick"], "price": b["price"], "budget": b["budget"]})
            ev.append({"event": "Claimed", "bidId": bid_id, "collateral": b["collateral"], "spent": b["spent"],
                       "refund": b["refund"]})
        if c["lots"]:
            ev.append({"event": "Cleared", "crossId": xid, "reserve": c["reserve"],
                       "result": {"mode": c["mode"], "price": c["price"], "sold": c["sold"], "raised": c["raised"]}})
            ev.append({"event": "DustSwept", "crossId": xid, "usdc": c["usdcDust"], "collateral": c["collateralDust"]})
            for lt in c["lots"]:
                ev.append({"event": "LotSettled", "crossId": xid, "user": lt["who"].lower(), "sold": lt["sold"],
                           "proceeds": lt["proceeds"], "returned": lt["returned"]})
                ev.append({"event": "Settled", "user": lt["who"].lower(), "asset": stocks[t].lower(), "closureId": cid,
                           "repaid": lt["paid"], "unpaid": lt["unpaid"], "surplus": lt["surplus"]})
                if lt["surplus"]:
                    ev.append({"event": "SurplusWithdrawn", "user": lt["who"].lower(), "amount": lt["surplus"]})
    for f in pred["fallback"]:
        ev.append({"event": "Liquidated", "user": f["who"].lower(), "asset": stocks[f["asset"]].lower(),
                   "repay": f["repay"], "seized": f["seized"], "toLiquidator": f["toLiquidator"],
                   "protocolFee": f["protocolFee"], "liquidationBonus": f["bonus"]})
    return ev


@pytest.mark.parametrize("sid", ["2020-03-13", "2025-04-04", "2026-11-20"])
def test_observe_of_a_matching_chain_equals_the_projection(sid):
    from gapguard.demo import observe as OB
    from gapguard.demo import predict as PR
    from gapguard.demo import scenario as SC
    from gapguard.demo.runner import dry_wallets
    w = dry_wallets()
    pred = PR.predict(SC.load(sid), w)
    stocks = {"TSLA": A, "AMZN": B}
    exp = OB.project(pred)
    ctx = {"closureId": 90000001, "seed": exp["seed"], "riskMode": exp["riskMode"], "final": exp["final"],
           "badDebtBefore": 5, "badDebtAfter": 5 + pred["badDebt"]}
    obs = OB.observe(_FakeChain(stocks), _events_from(pred, stocks, 90000001), ctx)
    assert CMP.diff(exp, obs) == []
    assert OB.lots(_FakeChain(stocks), _events_from(pred, stocks, 90000001)) == \
        {t: exp["crosses"][t]["lots"] for t in ("TSLA", "AMZN")}
    # a one-unit change anywhere is caught
    ev = _events_from(pred, stocks, 90000001)
    for e in ev:
        if e["event"] == "BandUpdated":
            e["lo"] += 1
            break
    assert CMP.diff(exp, OB.observe(_FakeChain(stocks), ev, ctx))


# ---------------------------------------------------------------- summary token amounts are exact integers
def test_summary_amounts_are_exact():
    from gapguard.demo import summary as SM
    assert SM.tok(1064961610233482096) == "1.064961610233482096"
    assert SM.tok(5 * 10**18) == "5" and SM.tok(1) == "0.000000000000000001" and SM.tok(0) == "0"
    assert SM.usdc(348587797) == "348.587797 USDC" and SM.usdc(100_000_000_000) == "100,000.000000 USDC"
    assert SM.usd8(32732428360) == "$327.32428360"
    assert SM.tok(-15) == "-0.000000000000000015"


def test_explorer_url_reads_the_generated_config():
    from gapguard.demo import params, runner
    assert runner._explorer_url() == params.EXPLORER_46630 == "https://explorer.testnet.chain.robinhood.com"


def test_testnet_summary_renders_with_explorer_links(tmp_path, monkeypatch):
    import shutil
    from gapguard.demo import runner
    src = runner.RUNS / "anvil" / "2025-04-04"
    shutil.copytree(src, tmp_path / "testnet" / "2025-04-04")
    monkeypatch.setattr(runner, "RUNS", tmp_path)
    md = runner.render_summary("2025-04-04", dry=False)
    assert "robinhood-testnet" in md and "https://explorer.testnet.chain.robinhood.com/tx/0x" in md
    assert "historical replay on testnet time; testnet values are not mainnet evidence" in md
    monkeypatch.setattr(runner, "RUNS", src.parents[1])     # the committed dry summary re-renders byte-identically
    assert runner.render_summary("2025-04-04", dry=True) == (src / "summary.md").read_text()


# ---------------------------------------------------------------- E9: the testnet deploy wires the shadow config
def test_wire_shadow_sets_only_registry_and_receiver(tmp_path):
    import json
    src = WC.CRE_CONFIG / "shadow.json"
    p = tmp_path / "shadow.json"
    p.write_text(src.read_text())
    before = json.loads(p.read_text())
    sh = "0x" + "5a" * 20
    WC.wire_shadow({"contracts": {"ShadowBandRegistry": {"address": sh}}}, path=p)
    after = json.loads(p.read_text())
    assert after["registry"] == after["bandReceiver"] == sh
    assert {k: v for k, v in after.items() if k not in ("registry", "bandReceiver")} == \
        {k: v for k, v in before.items() if k not in ("registry", "bandReceiver")}
    with pytest.raises(KeyError):
        WC.wire_shadow({"contracts": {}}, path=p)


def test_keystore_names():
    from gapguard.demo import book as BK
    ks = BK.keystores()
    assert ks["deployer"] == "gapguard-dev"                       # imported existing dev wallet (spec §3)
    assert ks["b1"] == "gapguard-b1" and ks["bid2"] == "gapguard-bid2" and "cre" not in ks
    assert len(ks) == 11 and len(set(ks.values())) == 11
