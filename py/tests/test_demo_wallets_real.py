"""F09 testnet-only paths against the real committed deployments/wallets.robinhood-testnet.json (public addresses
and keystore names only). No RPC, no send: arguments are built and checked, never run."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from eth_utils import to_checksum_address

from gapguard.demo import book as BK
from gapguard.demo import chain as CH
from gapguard.demo import budget as BG
from gapguard.demo import gas as GS
from gapguard.demo import runner as RN
from gapguard.demo import steps as ST

URL = "https://rpc.example/v2/KEY"
WALLETS = RN.DEPLOYMENTS / "wallets.robinhood-testnet.json"
pytestmark = pytest.mark.skipif(not WALLETS.exists(), reason="the owner's wallets file is not present")


def real():
    w, acc = RN.testnet_wallets()
    return w, acc


def ex():
    w, acc = real()
    return ST.Exec("testnet", None, "https://rpc.example/v2/KEY", "robinhood-testnet", w, acc)


def forms(a: str) -> list[str]:
    return [to_checksum_address(a), a.lower(), "0x" + a[2:].upper()]


def accounts_of(args: list[str]) -> list[str]:
    return [args[i + 1] for i, x in enumerate(args) if x == "--account"]


# ---------------------------------------------------------------- the wallets file itself
def test_wallets_file_roles_and_keystores():
    w, acc = real()
    assert set(w) == set(BK.ROLES)
    j = json.loads(WALLETS.read_text())
    assert j["keystores"] == BK.keystores()                          # deployer = gapguard-dev, no cre keystore
    assert w["deployer"] == "0x450ca57667615ea704d0dC1e0A297C43d79F60be"   # CONTEXT: the owner's dev wallet
    assert len({a.lower() for a in w.values()}) == len(w)            # 12 distinct addresses
    assert set(acc.values()) == set(BK.keystores().values())


# ---------------------------------------------------------------- forge and cast arguments for every step
def _steps() -> list[tuple[str, list[str]]]:
    """(step, sender roles in order of first appearance) from every committed dry-run step; msg.sender first."""
    dry = {a.lower(): r for r, a in RN.dry_wallets().items()}
    out = []
    for f in sorted((RN.RUNS / "anvil").glob("*/txs.json")):
        by: dict[str, list[str]] = {}
        for t in json.loads(f.read_text()):
            rs = by.setdefault(t["step"], [])
            r = dry[t["from"].lower()]
            if r not in rs:
                rs.append(r)
        out += [(f"{f.parent.name}/{s}", rs) for s, rs in by.items()]
    return out


def test_every_forge_step_maps_each_sender_to_its_keystore():
    w, _ = real()
    x = ex()
    steps = [(s, rs) for s, rs in _steps() if not s.split("/", 1)[1].startswith(("cre ", "over-borrow"))]
    assert len(steps) >= 39
    for s, roles in steps:
        for form in range(3):
            senders = [forms(w[r])[form] for r in roles]
            args = ST.forge_args("testnet", "https://rpc.example/v2/KEY", senders, x.accounts, roles=x.roles)
            assert args[args.index("--sender") + 1] == senders[0], s
            assert accounts_of(args) == [BK.keystores()[r] for r in roles], s


def test_over_borrow_cast_args_use_the_tb_keystore():
    x = ex()
    tb = [(s, rs) for s, rs in _steps() if "over-borrow" in s]
    assert tb and all(rs == ["tb"] for _, rs in tb)
    args = ST.cast_send_args(x.account_for(x.role("tb")), "/pw", 1_402_459, "0x" + "11" * 20, "0x", URL)
    assert args[args.index("--account") + 1] == "gapguard-tb"


def test_cre_steps_send_from_the_cre_wallet_which_has_no_keystore():
    w, _ = real()
    x = ex()
    cre = [(s, rs) for s, rs in _steps() if s.split("/", 1)[1].startswith("cre ")]
    assert cre and all(rs == ["cre"] for _, rs in cre)
    with pytest.raises(ST.MissingAccount, match="role cre"):
        ST.forge_args("testnet", "https://rpc.example/v2/KEY", [w["cre"]], x.accounts, roles=x.roles)


def test_unknown_sender_fails_with_a_clear_message():
    x = ex()
    with pytest.raises(ST.MissingAccount, match="not a wallet in deployments/wallets.robinhood-testnet.json"):
        ST.forge_args("testnet", "https://rpc.example/v2/KEY", ["0x" + "ab" * 20], x.accounts, roles=x.roles)


def test_preflight_with_real_wallets_accepts_any_address_form():
    w, _ = real()

    class R:
        def __init__(self):
            self.asked = []

        def gas_price(self):
            return 10_000_000

        def block(self, tag="latest"):
            return {"baseFeePerGas": hex(10_000_000)}

        def call(self, m, p=None):
            assert m == "eth_maxPriorityFeePerGas"
            return "0x0"

        def balance(self, a):
            self.asked.append(a)
            return 10**18

    rows = [{"role": "deployer", "run": "deploy", "step": "deploy", "anvil_gas": 1000, "to": None, "create": True,
             "input": "0x00", "source": "broadcast"},
            {"role": "bid1", "run": "s", "step": "bids TSLA", "anvil_gas": 1000, "to": "0x" + "11" * 20,
             "create": False, "input": "0x00", "source": "broadcast"}]

    class P:
        def l1(self, *a):
            return 0
    r = R()
    pf = RN.testnet_preflight(r, w, rows, pricer=P())
    for form in range(3):
        pf("bids TSLA", [forms(w["bid1"])[form], forms(w["deployer"])[form]])
    assert {a.lower() for a in r.asked} == {w["bid1"].lower(), w["deployer"].lower()}
    r.balance = lambda a: 0
    with pytest.raises(GS.Short, match="bid1"):
        pf("bids TSLA", [w["bid1"]])


# ---------------------------------------------------------------- live budget: each wallet's real balance
def test_live_report_uses_each_wallets_balance_like_fund():
    rows = [{"role": "deployer", "run": "d", "step": "deploy", "anvil_gas": 1_000_000, "l1_gas": 0, "total": 1_000_000},
            {"role": "b1", "run": "s", "step": "seed", "anvil_gas": 100_000, "l1_gas": 0, "total": 100_000},
            {"role": "cre", "run": "s", "step": "cre band", "anvil_gas": 200_000, "l1_gas": 0, "total": 200_000}]
    gp = 10_000_000
    bal = {"deployer": 3 * 10**16, "b1": 10**15, "cre": 0}
    rep = BG.live_report(rows, gp, balances=bal)
    b = rep["budget_wei_per_wallet"]
    assert rep["have_wei_per_wallet"] == bal and rep["have_wei"] == 3 * 10**16
    t = rep["fund_target_wei_per_wallet"]
    assert t["cre"] == b["cre"] + 10_000_000 * 2 * gp                # budget + one CRE write's upfront
    assert rep["top_up_wei_per_wallet"] == {"b1": max(0, t["b1"] - 10**15), "cre": t["cre"]}
    assert rep["deployer_needs_wei"] == t["deployer"] + t["cre"] + max(0, t["b1"] - 10**15)
    assert rep["ok"] is True
    rep = BG.live_report(rows, gp, balances={**bal, "deployer": 0})
    assert rep["ok"] is False and rep["spare_wei"] < 0


# ---------------------------------------------------------------- dry and testnet never share forge files
def test_dry_and_testnet_use_separate_forge_dirs():
    assert ST.forge_dirs("dry") == {"FOUNDRY_BROADCAST": "broadcast-dry", "FOUNDRY_CACHE_PATH": "cache-dry"}
    assert ST.forge_dirs("testnet") == {}
    assert ST.forge_broadcast_file("script/Deploy.s.sol:Deploy", "run(string)", 46630, mode="dry") == \
        ST.CONTRACTS / "broadcast-dry" / "Deploy.s.sol" / "46630" / "run-latest.json"
    assert ST.forge_broadcast_file("script/Deploy.s.sol:Deploy", "run(string)", 46630, mode="testnet") == \
        ST.CONTRACTS / "broadcast" / "Deploy.s.sol" / "46630" / "run-latest.json"


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj))


def test_foreign_forge_files_are_found(tmp_path):
    w, _ = real()
    c = tmp_path / "contracts"
    dry_from = RN.dry_wallets()["deployer"]
    _write(c / "broadcast/Deploy.s.sol/46630/run-latest.json", {"transactions": [{"transaction": {"from": dry_from}}]})
    (c / "broadcast/Deploy.s.sol/46630/run-latest.recovery.lock").write_text("")
    _write(c / "broadcast/Seed.s.sol/46630/run-latest.json", {"transactions": [{"transaction": {"from": w["deployer"].lower()}}]})
    _write(c / "cache/Seed.s.sol/46630/run-latest.json", {"transactions": [{"rpc": "https://x.example/v2/k"}]})
    _write(c / "cache/Deploy.s.sol/46630/run-latest.json", {"transactions": [{"rpc": "http://127.0.0.1:8545"}]})
    _write(c / "broadcast/Deploy.s.sol/31337/run-latest.json", {"transactions": [{"transaction": {"from": dry_from}}]})
    got = ST.foreign_forge_dirs(w.values(), root=c)
    assert got == [c / "broadcast/Deploy.s.sol/46630", c / "cache/Deploy.s.sol/46630"]


def test_testnet_refuses_to_start_with_foreign_forge_files(tmp_path):
    w, _ = real()
    c = tmp_path / "contracts"
    _write(c / "broadcast/Fund.s.sol/46630/run-latest.json",
           {"transactions": [{"transaction": {"from": RN.dry_wallets()["deployer"]}}]})
    with pytest.raises(SystemExit, match="broadcast/Fund.s.sol/46630"):
        RN.refuse_foreign_forge_files(w, root=c)
    RN.refuse_foreign_forge_files(w, root=tmp_path / "empty")


# ---------------------------------------------------------------- every testnet forge / cast argv targets 46630 explicitly
def _flag(argv: list[str], f: str) -> str:
    assert argv.count(f) == 1, (f, argv)
    return argv[argv.index(f) + 1]


def test_every_testnet_forge_argv_has_rpc_url_chain_and_keystores(monkeypatch):
    monkeypatch.setenv("ETH_PASSWORD", "/secret/pw")
    w, _ = real()
    x = ex()
    steps = [(s, rs) for s, rs in _steps() if not s.split("/", 1)[1].startswith(("cre ", "over-borrow"))]
    for s, roles in steps:
        senders = [w[r] for r in roles]
        argv, env = x.forge_cmd("script/Demo.s.sol:Demo", "push(string,string,int256)", ["robinhood-testnet"], senders)
        assert argv[:3] == ["forge", "script", "script/Demo.s.sol:Demo"], s
        assert _flag(argv, "--rpc-url") == URL and _flag(argv, "--chain") == "46630", s
        assert "--broadcast" in argv and "--slow" in argv and "--unlocked" not in argv, s
        assert _flag(argv, "--sender") == senders[0], s
        assert accounts_of(argv) == [BK.keystores()[r] for r in roles], s
        assert argv.count("--password-file") == len(roles) and "/secret/pw" in argv, s
        assert "FOUNDRY_BROADCAST" not in env and "FOUNDRY_CACHE_PATH" not in env


def test_testnet_cast_argv_has_rpc_url_and_chain(monkeypatch):
    monkeypatch.setenv("ETH_PASSWORD", "/secret/pw")
    x = ex()
    argv = x.cast_cmd("tb", 1_402_459, "0x" + "11" * 20, "0xc5ebeaec" + "00" * 32)
    assert argv[:2] == ["cast", "send"]
    assert _flag(argv, "--rpc-url") == URL and _flag(argv, "--chain") == "46630"
    assert _flag(argv, "--account") == "gapguard-tb" and _flag(argv, "--gas-limit") == "1402459"


def test_testnet_needs_a_real_url():
    w, acc = real()
    for bad in ("", "$RH_TESTNET_RPC_URL", None):
        with pytest.raises(CH.GuardError):
            ST.Exec("testnet", None, bad, "robinhood-testnet", w, acc)
    for bad in ("", "$RH_TESTNET_RPC_URL"):
        with pytest.raises(CH.GuardError):
            ST.forge_args("testnet", bad, [w["deployer"]], {w["deployer"]: "gapguard-dev"})
        with pytest.raises(CH.GuardError):
            ST.cast_send_args("gapguard-tb", "/pw", 1, "0x" + "11" * 20, "0x", bad)


def test_testnet_url_checks_chain_id_read_only():
    calls = []

    def chain_id(url):
        calls.append(url)
        return {URL: 46630}.get(url, 8453)
    assert RN.testnet_url({"RH_TESTNET_RPC_URL": URL}, chain_id) == URL and calls == [URL]
    with pytest.raises(SystemExit, match="RH_TESTNET_RPC_URL is not set"):
        RN.testnet_url({}, chain_id)
    with pytest.raises(SystemExit, match="8453, not 46630"):
        RN.testnet_url({"RH_TESTNET_RPC_URL": "https://other.example/v2/KEY"}, chain_id)


def test_forge_failure_output_never_shows_the_url():
    x = ex()
    assert x.redact(f"error sending request for url ({URL}/abc)") == "error sending request for url (<RH_TESTNET_RPC_URL>/abc)"


# ---------------------------------------------------------------- the CRE config the testnet runner writes and run.sh reads
def test_testnet_runner_config_has_band_gas_limit_10m(tmp_path):
    from gapguard.demo import wconfig as WC
    dep = json.loads((RN.DEPLOYMENTS / "robinhood-testnet.json").read_text())
    w, cps, _ = WC.demo_window(90000004, 1_800_000_000)
    p = WC.write("demo", WC.workflow_config("demo", dep, w, cps), cfg_dir=tmp_path)   # exactly as runner.run (testnet)
    assert p == tmp_path / "demo.json"
    g = json.loads(p.read_text())["gasLimit"]
    assert g == {"band": "10000000", "enlist": "10000000", "clear": "10000000"}
    shadow = json.loads((WC.CRE_CONFIG / "shadow.json").read_text())["gasLimit"]
    assert shadow["band"] == "10000000"


def test_run_sh_demo_reads_the_file_the_runner_writes():
    from gapguard.demo import wconfig as WC
    run_sh = (WC.CRE_CONFIG.parent.parent / "scripts" / "run.sh").read_text()
    assert 'demo) cfg="$WF/config/demo.json"' in run_sh and 'shadow) cfg="$WF/config/shadow.json"' in run_sh
    wf = (WC.CRE_CONFIG.parent / "workflow.yaml").read_text()
    assert 'config-path: "./config/demo.json"' in wf and 'config-path: "./config/shadow.json"' in wf
    assert WC.config_path("demo") == WC.CRE_CONFIG / "demo.json"
    assert WC.config_path("local") == WC.CRE_CONFIG / "demo.local.json"
