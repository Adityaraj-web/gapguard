"""Funding budget (E6, F4) and deployment verification.

budget: offline, gas per wallet from the Anvil dry runs (deploy + fund + the three scenarios, resets included) × a
gas price × 3 → runs/anvil/budget.json. With --live (read-only on 46630): per transaction, Anvil execution gas + the
live L1 gas of its committed calldata (NodeInterface, `l1`), × the live eth_gasPrice × 3, per wallet →
runs/testnet/budget.json. The Anvil gas alone misses the L1 posting cost, which dominates when the L1 price is up.
verify: runtime code hashes and the wiring of a deployment, read-only.
"""
from __future__ import annotations

import json
from pathlib import Path

from eth_abi import encode
from eth_utils import keccak

from gapguard import paths
from gapguard.demo import chain as CH
from gapguard.demo import gas as GS

RUNS = paths.PY / "demo" / "runs" / "anvil"
TESTNET_RUNS = paths.PY / "demo" / "runs" / "testnet"
SCENARIOS = ("2020-03-13", "2025-04-04", "2026-11-20")
DEPLOYER_HOLDS = 2 * 10**16        # F4: the deployer holds 0.02 ETH
DIAG_GAS = paths.DATA / "raw" / "diag" / "f09_gas.json"


def anvil_gas(runs=RUNS) -> dict:
    parts = {}
    for name in ("deploy", *SCENARIOS):
        p = runs / name / "gas.json"
        if p.exists():
            parts[name] = json.loads(p.read_text())["wallets"]
    tot: dict[str, int] = {}
    for w in parts.values():
        for r, g in w.items():
            tot[r] = tot.get(r, 0) + g
    return {"parts": parts, "total": tot}


def report(gas_price: int, runs=RUNS, have: int = DEPLOYER_HOLDS) -> dict:
    g = anvil_gas(runs)
    b = GS.budget(g["total"], gas_price)
    return {"gas_price_wei": gas_price, "margin": GS.MARGIN, "gas_per_wallet": g["total"],
            "budget_wei_per_wallet": b, "parts_present": sorted(g["parts"]), **GS.covers(b, have)}


def budget_path(live: bool) -> Path:
    """The live budget never overwrites the committed Anvil one."""
    return (TESTNET_RUNS if live else RUNS) / "budget.json"


def live_report(rows: list[dict], gas_price: int, balances: dict[str, int] | None = None,
                max_fee: int | None = None, cre_limits: dict | None = None) -> dict:
    """rows: l1.costs output. Per wallet Σ (Anvil exec + live L1) × gas price × 3 (budget), and what the preflight
    will require (the node's upfront check, gasLimit × maxFee): forge senders their largest step × 1.3 × maxFee;
    the CRE wallet, per scenario, l1.cre_floor at the run's start (gasLimit 10M per write × maxFee + the run's other
    writes). Fund target: the budget, at least the preflight need; for the CRE wallet the budget + one write's
    upfront (its floor plus margin). balances: each wallet's live balance by role (eth_getBalance at the gas price's
    block). As Fund.s.sol: each other wallet is topped up to its target, so the deployer needs Σ top-ups + its own
    target. Without balances (offline), the deployer is assumed to hold DEPLOYER_HOLDS and the others nothing.
    max_fee: maxFeePerGas now (l1.live_max_fee); without it, 2 × gas price is assumed. cre_limits: the workflow's
    gasLimit, by default what the runner writes (wconfig.GAS_LIMIT)."""
    from gapguard.demo import l1 as L1
    from gapguard.demo import wconfig as WC
    mf = max_fee if max_fee is not None else L1.max_fee(gas_price, 0)
    lim = dict(cre_limits or WC.GAS_LIMIT)
    tot: dict[str, int] = {}
    exe: dict[str, int] = {}
    for r in rows:
        tot[r["role"]] = tot.get(r["role"], 0) + r["total"]
        exe[r["role"]] = exe.get(r["role"], 0) + r["anvil_gas"]
    b = GS.budget(tot, gas_price)
    pre = L1.forge_need([r for r in rows if r["role"] != "cre"], mf)
    cre = [r for r in rows if r["role"] == "cre"]
    cre_runs = {s: L1.cre_floor([r for r in cre if r["run"] == s], L1.CRE_STEPS[0], gas_price, mf, lim)
                for s in SCENARIOS}
    up = max(L1.cre_limit(s, lim) for s in L1.CRE_STEPS) * mf
    if cre:
        pre["cre"] = max(cre_runs.values())
    target = {w: max(b[w], pre.get(w, 0)) for w in b}
    if "cre" in target:
        target["cre"] = b["cre"] + up
    l1 = sum(r["l1_gas"] for r in rows)
    bal = dict(balances) if balances is not None else {"deployer": DEPLOYER_HOLDS}
    top = {w: max(0, target[w] - bal.get(w, 0)) for w in target if w != "deployer"}
    need_dep = sum(top.values()) + target.get("deployer", 0)
    have = bal.get("deployer", 0)
    return {"gas_price_wei": gas_price, "margin": GS.MARGIN, "transactions": len(rows),
            "max_fee_wei": mf, "max_fee_source": "2 × base fee + eth_maxPriorityFeePerGas (live)" if max_fee is not None
            else "assumed 2 × gas price", "cre_gas_limits": lim, "cre_upfront_per_write_wei": up,
            "gas_per_wallet": tot, "exec_gas_per_wallet": exe, "l1_gas_total": l1,
            "l1_share": round(l1 / sum(tot.values()), 4) if tot else 0.0,
            "budget_wei_per_wallet": b, "preflight_need_wei_per_wallet": pre, "cre_floor_wei_per_run": cre_runs,
            "budget_covers_preflight": {w: b[w] >= pre.get(w, 0) for w in b},
            "fund_target_wei_per_wallet": target,
            "anvil_only_need_wei": sum(GS.budget(exe, gas_price).values()),
            "need_wei": sum(b.values()), "have_wei_per_wallet": bal if balances is not None else None,
            "balances_source": "eth_getBalance per wallet" if balances is not None else f"assumed {DEPLOYER_HOLDS} wei",
            "top_up_wei_per_wallet": top, "deployer_needs_wei": need_dep, "have_wei": have,
            "ok": have >= need_dep, "spare_wei": have - need_dep}


# ---------------------------------------------------------------- init code (for live eth_estimateGas)
def _bytecode(file: str, name: str) -> bytes:
    j = json.loads((CH.OUT / f"{file}.sol" / f"{name}.json").read_text())
    return bytes.fromhex(j["bytecode"]["object"][2:])


def init_codes(dep: dict) -> dict[str, bytes]:
    c = {n: v["address"] for n, v in dep["contracts"].items()}
    fwd, sel, me = dep["forwarder"], int(dep["chainSelector"]), dep["deployer"]
    lc = json.loads(dep["marketConfig"])["liquidationConfig"] if isinstance(dep["marketConfig"], str) \
        else dep["marketConfig"]["liquidationConfig"]
    cfg = (int(lc["targetHealthFactor"]), int(lc["healthFactorForMaxBonus"]), int(lc["liquidationBonusFactor"]))
    spec = {
        "MockUSDC": ("MockUSDC", "MockUSDC", [], []),
        "FeedTSLA": ("ReplayFeed", "ReplayFeed", ["string"], ["TSLA"]),
        "FeedAMZN": ("ReplayFeed", "ReplayFeed", ["string"], ["AMZN"]),
        "BandRegistry": ("BandRegistry", "BandRegistry", ["address", "uint64"], [fwd, sel]),
        "ShadowBandRegistry": ("BandRegistry", "BandRegistry", ["address", "uint64"], [fwd, sel]),
        "GapguardOracle": ("GapguardOracle", "GapguardOracle", ["address"], [c["BandRegistry"]]),
        "GapguardMarket": ("GapguardMarket", "GapguardMarket", ["address", "address", "address", "(uint256,uint256,uint256)"],
                           [c["MockUSDC"], c["GapguardOracle"], me, cfg]),
        "OpeningCross": ("OpeningCross", "OpeningCross", ["address"] * 5,
                         [c["GapguardMarket"], c["BandRegistry"], c["GapguardOracle"], c["MockUSDC"], me]),
        "CrossKeeper": ("CrossKeeper", "CrossKeeper", ["address", "uint64", "address"], [fwd, sel, c["OpeningCross"]]),
    }
    out = {}
    for n, (f, k, t, v) in spec.items():
        code = _bytecode(f, k) + (encode(t, v) if t else b"")
        if "0x" + keccak(code).hex() != dep["contracts"][n]["initCodeHash"].lower():
            raise RuntimeError(f"{n}: rebuilt init code does not match the recorded initCodeHash")
        out[n] = code
    return out


def fee_reads(rpc, frm: str) -> dict:
    """Read-only: a plain value-0 call (the account need not hold ETH) and the RPC's suggested tip."""
    tr = int(rpc.call("eth_estimateGas", [{"from": frm, "to": "0x" + "00" * 19 + "01", "value": "0x0"}]), 16)
    return {"plain_transfer_estimate": tr,
            "eth_maxPriorityFeePerGas_wei": int(rpc.call("eth_maxPriorityFeePerGas", []), 16)}


# ---------------------------------------------------------------- verify
def verify(rpc: CH.Rpc, dep: dict) -> list[dict]:
    res = []

    def ok(name, cond, detail=""):
        res.append({"check": name, "ok": bool(cond), "detail": detail})

    for n, v in dep["contracts"].items():
        code = rpc.call("eth_getCode", [v["address"], "latest"])
        h = "0x" + keccak(bytes.fromhex(code[2:])).hex()
        ok(f"code {n}", code != "0x" and h == v["codehash"].lower(), v["address"])
    c = {n: v["address"].lower() for n, v in dep["contracts"].items()}

    def view(abi, addr, fn, *a):
        A = CH.Abi.load(abi)
        return A.ret(fn, rpc.eth_call(addr, A.call(fn, *a)))

    ok("oracle.registry", view("GapguardOracle", c["GapguardOracle"], "registry").lower() == c["BandRegistry"])
    ok("market.oracle", view("GapguardMarket", c["GapguardMarket"], "oracle").lower() == c["GapguardOracle"])
    ok("market.crossVenue", view("GapguardMarket", c["GapguardMarket"], "crossVenue").lower() == c["OpeningCross"])
    ok("cross.market", view("OpeningCross", c["OpeningCross"], "market").lower() == c["GapguardMarket"])
    ok("keeper.cross", view("CrossKeeper", c["CrossKeeper"], "cross").lower() == c["OpeningCross"])
    for r in ("BandRegistry", "ShadowBandRegistry", "CrossKeeper"):
        ok(f"{r}.forwarder", view("BandRegistry" if "Registry" in r else "CrossKeeper", c[r], "forwarder").lower()
           == dep["forwarder"].lower())
    for t, a in dep["stocks"].items():
        ok(f"registry.isAsset({t})", view("BandRegistry", c["BandRegistry"], "isAsset", a))
        ok(f"oracle.feedOf({t})", view("GapguardOracle", c["GapguardOracle"], "feedOf", a).lower() == c[f"Feed{t}"])
        cc = view("GapguardMarket", c["GapguardMarket"], "collateralConfig", a)
        ok(f"market listed {t}", cc["listed"], f"cf {cc['collateralFactor']} bonus {cc['maxLiquidationBonus']} "
                                               f"fee {cc['liquidationFee']}")
    for a in dep["shadowAssets"]:
        ok(f"shadow.isAsset({a[:8]})", view("BandRegistry", c["ShadowBandRegistry"], "isAsset", a))
    return res
