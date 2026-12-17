"""F09: what a sender must hold before a testnet send (the node's upfront check, balance ≥ gasLimit × maxFeePerGas +
value, per transaction), offline with fake RPCs.

Testnet run 2026-11-20 stopped at its first CRE band write: "insufficient funds for gas * price + value: address
<cre> have 199888420000000 want 200000000000000". The CRE simulator (chainlink core/capabilities/fakes/evm_chain.go)
sets only GasLimit (the workflow config's gasLimit, 10M); go-ethereum's bind (v1.17.4 base.go createDynamicTx) sets
maxFeePerGas = tip + 2 × the latest base fee (tip 0 on 46630): 10,000,000 × 2 × 0.01 gwei = 2e14 wei. The preflight
had checked estimated gas × 1.3 × 2 × price, about 0.5M × 2.6 × 0.01 gwei, so it passed."""
from __future__ import annotations

import json

import pytest

from gapguard.demo import budget as BG
from gapguard.demo import gas as GS
from gapguard.demo import l1 as L1
from gapguard.demo import runner as RN
from gapguard.demo import wconfig as WC

GP = 10_000_000                       # eth_gasPrice and base fee on 46630 (0.01 gwei)
CRE = "0x" + "c0" * 20
DEP = "0x" + "d0" * 20
TB = "0x" + "7b" * 20
HAVE_AT_STOP = 199_888_420_000_000    # the cre wallet's balance in the owner's stop message
WANT_AT_STOP = 200_000_000_000_000


class FeeRpc:
    """gas price, latest base fee, eth_maxPriorityFeePerGas, balances. No NodeInterface (pricer below)."""

    def __init__(self, base=GP, tip=0, gp=GP, balances=None):
        self.base, self.tip, self.gp, self.balances = base, tip, gp, balances or {}

    def gas_price(self):
        return self.gp

    def block(self, tag="latest"):
        return {"number": "0x10", "timestamp": "0x20", "baseFeePerGas": hex(self.base)}

    def call(self, m, p=None):
        assert m == "eth_maxPriorityFeePerGas", m
        return hex(self.tip)

    def balance(self, a):
        return self.balances.get(a.lower(), 0)


class ZeroL1:
    def l1(self, *a):
        return 0


def _limits(band=10_000_000, enlist=10_000_000, clear=10_000_000):
    return {"band": str(band), "enlist": str(enlist), "clear": str(clear)}


# ---------------------------------------------------------------- the rule
def test_max_fee_is_twice_the_base_fee_plus_tip_and_reproduces_the_stop():
    assert L1.max_fee(GP, 0) == 2 * GP
    assert L1.max_fee(GP, 3) == 2 * GP + 3
    assert int(WC.GAS_LIMIT["band"]) * L1.max_fee(GP, 0) == WANT_AT_STOP     # the node's "want"
    f = L1.live_max_fee(FeeRpc(base=GP, tip=0))
    assert f == {"baseFee": GP, "tip": 0, "maxFee": 2 * GP}


def test_upfront_floor_is_the_worst_point_of_the_sequence():
    # each send needs its upfront on top of what the earlier sends spent
    assert L1.upfront_floor([]) == 0
    assert L1.upfront_floor([(5, 100)]) == 100
    assert L1.upfront_floor([(5, 100), (7, 100), (9, 100)]) == 5 + 7 + 100
    assert L1.upfront_floor([(50, 60), (1, 10)]) == 60                        # first send dominates


def test_cre_floor_is_limit_times_max_fee_plus_the_remaining_writes():
    rows = [{"role": "cre", "run": "s", "step": s, "total": g} for s, g in (
        ("cre band freeze: 2 band(s)", 600_000), ("cre band mid: 2 band(s)", 200_000),
        ("cre band late: 2 band(s)", 200_000), ("cre band resume: 2 band(s)", 150_000),
        ("cre enlist: ENLIST TSLA 1 user(s)", 700_000), ("cre clear: CLEAR TSLA closure 9", 300_000))]
    mf = L1.max_fee(GP, 0)
    up = 10_000_000 * mf
    # at the first band: every write but the last is spent before the last one's upfront is checked
    assert L1.cre_floor(rows, "cre band freeze", GP, mf, _limits()) == (600_000 + 200_000 + 200_000 + 150_000
                                                                        + 700_000) * GP + up
    assert L1.cre_floor(rows, "cre enlist", GP, mf, _limits()) == 700_000 * GP + up
    assert L1.cre_floor(rows, "cre clear", GP, mf, _limits()) == up
    # a step with no dry-run write still needs one write's upfront at its own kind's limit
    assert L1.cre_floor([], "cre enlist", GP, mf, _limits(enlist=3_000_000)) == 3_000_000 * mf
    # each write's limit is its kind's (band 1, enlist 2, clear 3)
    lim = _limits(band=1_000_000, enlist=2_000_000, clear=9_000_000)
    assert L1.cre_floor(rows, "cre band resume", GP, mf, lim) == (150_000 + 700_000) * GP + 9_000_000 * mf
    with pytest.raises(ValueError, match="not a CRE step"):
        L1.cre_floor(rows, "seed", GP, mf, _limits())


def test_forge_need_is_the_largest_step_at_gas_limit_times_max_fee():
    rows = [{"role": "deployer", "run": "s", "step": "seed", "total": 100_001},
            {"role": "deployer", "run": "s", "step": "seed", "total": 200_000},
            {"role": "deployer", "run": "s", "step": "anchor TSLA", "total": 50_000}]
    mf = L1.max_fee(GP, 0)
    assert L1.forge_need(rows, mf) == {"deployer": (L1.gas_limit(100_001, 0) + L1.gas_limit(200_000, 0)) * mf}


# ---------------------------------------------------------------- the preflight
def _real_cre_rows():
    return [r for r in L1.transactions() if r["role"] == "cre"]


def test_preflight_would_have_stopped_2026_11_20_before_reset():
    """With the real committed dry-run writes and L1 = 0, the cre wallet's balance at the stop is short of the floor;
    the old rule (largest step × price × 2.6) passed it."""
    rows = L1.transactions()
    old_need = int(max(L1.step_totals([r for r in L1.costs(rows, ZeroL1()) if r["role"] == "cre"])["cre"].values())
                   * GP * 2.6)
    assert old_need < HAVE_AT_STOP                                   # why the old preflight let it through
    rpc = FeeRpc(balances={CRE: HAVE_AT_STOP})
    pf = RN.testnet_preflight(rpc, {"deployer": DEP, "cre": CRE}, rows, pricer=ZeroL1(),
                              cre_limits=lambda: WC.GAS_LIMIT)
    with pytest.raises(GS.Short, match=r"stop before step start of run 2026-11-20") as e:
        pf.run_start("2026-11-20", CRE)
    cre = [r for r in L1.costs(rows, ZeroL1()) if r["role"] == "cre" and r["run"] == "2026-11-20"]
    floor = L1.cre_floor(cre, "cre band freeze", GP, 2 * GP, WC.GAS_LIMIT)
    assert floor > WANT_AT_STOP and str(floor) in str(e.value) and "gasLimit 10,000,000" in str(e.value)
    with pytest.raises(GS.Short, match="stop before step cre band freeze"):
        pf("cre band freeze", [CRE])
    rpc.balances = {CRE: floor}
    pf("cre band freeze", [CRE])
    pf.run_start("2026-11-20", CRE)


def test_preflight_cre_limit_comes_from_the_config_the_runner_writes(tmp_path):
    cfg = tmp_path / "demo.json"
    cfg.write_text(json.dumps({"gasLimit": _limits(band=4_000_000)}))
    rows = [{"hash": "0x1", "role": "cre", "run": "s", "step": "cre band freeze: 2 band(s)", "anvil_gas": 100_000,
             "to": CRE, "create": False, "input": "0x00", "source": "t"}]
    pf = RN.testnet_preflight(FeeRpc(balances={CRE: 4_000_000 * 2 * GP}), {"cre": CRE}, rows, pricer=ZeroL1(),
                              cre_limits=lambda: json.loads(cfg.read_text())["gasLimit"])
    pf.run = "s"
    pf("cre band freeze", [CRE])                                  # 4M × maxFee exactly
    cfg.write_text(json.dumps({"gasLimit": _limits(band=4_000_001)}))
    with pytest.raises(GS.Short):
        pf("cre band freeze", [CRE])


def test_default_cre_limits_read_the_written_demo_config():
    pf = RN.testnet_preflight(FeeRpc(), {"cre": CRE}, [], pricer=ZeroL1())
    assert pf.cre_limits() == json.loads(WC.config_path("demo").read_text())["gasLimit"]


def test_preflight_cre_step_outside_a_run_is_refused():
    pf = RN.testnet_preflight(FeeRpc(balances={CRE: 10**18}), {"cre": CRE}, [], pricer=ZeroL1(),
                              cre_limits=lambda: WC.GAS_LIMIT)
    with pytest.raises(RuntimeError, match="outside a scenario run"):
        pf("cre band freeze", [CRE])


def test_preflight_cast_send_checks_its_own_gas_limit():
    pf = RN.testnet_preflight(FeeRpc(balances={TB: 500_000 * 2 * GP}), {"tb": TB}, [], pricer=ZeroL1())
    pf("over-borrow (expected revert)", [TB], gas_limit=500_000)
    with pytest.raises(GS.Short, match=r"tb .*needs 1000000020000000"):
        pf("over-borrow (expected revert)", [TB], gas_limit=50_000_001)


def test_preflight_forge_uses_the_live_max_fee_not_twice_the_gas_price():
    rows = [{"hash": "0x1", "role": "deployer", "run": "d", "step": "deploy", "anvil_gas": 1_000_000, "to": None,
             "create": True, "input": "0x00", "source": "t"}]
    need = L1.gas_limit(1_000_000, 0) * L1.max_fee(3 * GP, 0)        # base fee rose; eth_gasPrice stale
    rpc = FeeRpc(base=3 * GP, gp=GP, balances={DEP: need - 1})
    pf = RN.testnet_preflight(rpc, {"deployer": DEP}, rows, pricer=ZeroL1())
    with pytest.raises(GS.Short):
        pf("deploy", [DEP])
    rpc.balances = {DEP: need}
    pf("deploy", [DEP])


# ---------------------------------------------------------------- budget --live and fund
def test_live_report_cre_floor_and_fund_target():
    rows = L1.costs(L1.transactions(), ZeroL1())
    mf = 2 * GP
    rep = BG.live_report(rows, GP, balances={"deployer": 3 * 10**16, "cre": HAVE_AT_STOP}, max_fee=mf,
                         cre_limits=WC.GAS_LIMIT)
    cre = [r for r in rows if r["role"] == "cre"]
    up = 10_000_000 * mf
    per_run = {s: L1.cre_floor([r for r in cre if r["run"] == s], "cre band freeze", GP, mf, WC.GAS_LIMIT)
               for s in BG.SCENARIOS}
    assert rep["max_fee_wei"] == mf and rep["cre_gas_limits"] == WC.GAS_LIMIT
    assert rep["cre_floor_wei_per_run"] == per_run
    assert rep["preflight_need_wei_per_wallet"]["cre"] == max(per_run.values())
    t = rep["fund_target_wei_per_wallet"]
    assert t["cre"] == rep["budget_wei_per_wallet"]["cre"] + up                # floor plus the 3× margin
    assert t["cre"] >= max(per_run.values())
    assert all(t[w] >= rep["preflight_need_wei_per_wallet"].get(w, 0) for w in t)
    assert rep["top_up_wei_per_wallet"]["cre"] == t["cre"] - HAVE_AT_STOP
    assert rep["deployer_needs_wei"] == sum(rep["top_up_wei_per_wallet"].values()) + t["deployer"]
    # the 3× session budget covers one run's floor at L1 price 0; the stop came after runs 1 and 2 had spent from it
    assert rep["budget_covers_preflight"]["cre"] is True
    assert HAVE_AT_STOP < per_run["2026-11-20"]


def test_live_report_without_max_fee_assumes_twice_the_gas_price():
    rows = [{"role": "cre", "run": "2026-11-20", "step": "cre band freeze: x", "anvil_gas": 1, "l1_gas": 0, "total": 1}]
    rep = BG.live_report(rows, GP)
    assert rep["max_fee_wei"] == 2 * GP and rep["max_fee_source"].startswith("assumed")
    assert rep["cre_gas_limits"] == WC.GAS_LIMIT


# ---------------------------------------------------------------- rerun from a half-seeded state
def test_rerun_waits_for_the_previous_window_to_end():
    assert RN.rerun_wait(now=100, last_cross_ends=None) is None            # no window yet
    assert RN.rerun_wait(now=100, last_cross_ends=50) is None              # 90000003 already over
    assert RN.rerun_wait(now=100, last_cross_ends=100) is None             # windowAt: t < crossEndsAt
    assert RN.rerun_wait(now=100, last_cross_ends=101) == 101              # still current: wait
    # the window scheduled after the wait starts after the previous crossEndsAt (BandRegistry WindowOrder)
    w, _, _ = WC.demo_window(90000004, 101)
    assert w["freezeStart"] >= 101


class _Ch:
    """BandRegistry, market and tokens after the stopped 2026-11-20 attempt: positions seeded, window 90000003 in the
    past, no lots."""

    def __init__(self, windows, debt=True):
        self.windows, self.debt = windows, debt
        self.stocks = {"TSLA": "0x" + "a1" * 20, "AMZN": "0x" + "a2" * 20}

    def view(self, c, fn, *a):
        if c == "BandRegistry" and fn == "windowCount":
            return len(self.windows)
        if c == "BandRegistry" and fn == "windowAtIndex":
            return self.windows[a[0]]
        if c == "GapguardMarket":
            return {"debtOf": 5 if self.debt else 0, "surplusOf": 0, "collateralOf": 7 if self.debt else 0}[fn]
        raise AssertionError((c, fn))

    def token(self, a, fn, u):
        return 0


class _X:
    def __init__(self):
        self.calls = []

    def until(self, t):
        self.calls.append(("until", t))

    def step(self, name, *a, **k):
        self.calls.append(("step", name))

    def forge(self, *a):
        raise AssertionError("step() records; nothing is sent")


class _Cx:
    def __init__(self, now):
        self.x, self.logs = _X(), []
        self.rpc = type("R", (), {"now": lambda s: now})()
        self.wallets = {r: "0x" + f"{i:040x}" for i, r in enumerate(RN.BK.ROLES)}
        self.network = "robinhood-testnet"

    def w(self, r):
        return self.wallets[r]

    def log(self, m):
        self.logs.append(m)


def test_rerun_from_the_half_seeded_state_waits_then_resets():
    w3 = {"closureId": 90000003, "freezeStart": 1797506834, "resumeAt": 1797508034, "crossEndsAt": 1797509234}
    cx = _Cx(now=1797509000)                                           # inside 90000003: wait first
    RN._await_previous_window(cx, _Ch([w3]))
    RN._reset_if_needed(cx, _Ch([w3]))
    assert cx.x.calls == [("until", 1797509234), ("step", "reset")]
    cx = _Cx(now=1797513560)                                           # after it (now): no wait, reset
    RN._await_previous_window(cx, _Ch([w3]))
    RN._reset_if_needed(cx, _Ch([w3]))
    assert cx.x.calls == [("step", "reset")]
    cx = _Cx(now=1797513560)                                           # clean state: nothing
    RN._reset_if_needed(cx, _Ch([w3], debt=False))
    assert cx.x.calls == []
