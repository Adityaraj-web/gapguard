"""Funding budget (E6, F4) and deployment verification.

budget: gas per wallet from the Anvil dry runs (deploy + fund + the three scenarios, resets included) × a gas price
× 3. With --live, the gas price is the testnet's eth_gasPrice and every contract creation is also estimated on 46630
with eth_estimateGas (read-only; init code rebuilt from contracts/out and checked against the recorded
initCodeHash), so any L1 component would show up as a difference from the Anvil gas.
verify: runtime code hashes and the wiring of a deployment, read-only.
"""
from __future__ import annotations

import json
import math
from fractions import Fraction

from eth_abi import encode
from eth_utils import keccak

from gapguard import paths
from gapguard.demo import chain as CH
from gapguard.demo import gas as GS

RUNS = paths.PY / "demo" / "runs" / "anvil"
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


def estimate_creations(rpc, codes: dict[str, bytes], anvil_used: dict[str, int], frm: str) -> list[dict]:
    """Read-only eth_estimateGas of each creation. A creation whose constructor calls contracts that exist only on
    the fork (GapguardMarket, OpeningCross) reverts in estimation; it is derived as ceil(Anvil gas × the highest
    live/Anvil ratio observed) and labelled "derived"."""
    out, ratios = [], []
    for n, code in codes.items():
        used = anvil_used[n]
        try:
            est = int(rpc.call("eth_estimateGas", [{"from": frm, "data": "0x" + code.hex()}]), 16)
        except CH.RpcError:
            out.append({"contract": n, "source": "derived", "live_estimate": None, "anvil_gas_used": used})
            continue
        ratios.append(Fraction(est, used))
        out.append({"contract": n, "source": "live", "live_estimate": est, "anvil_gas_used": used,
                    "ratio": round(est / used, 4)})
    if not ratios:
        raise RuntimeError("no creation could be estimated live: nothing to derive the others from")
    top = max(ratios)
    for r in out:
        if r["source"] == "derived":
            r["derived_estimate"] = math.ceil(r["anvil_gas_used"] * top)
            r["ratio"] = round(float(top), 4)
            r["note"] = ("derived: the constructor calls dependencies that exist only on the fork, so live estimation "
                         "reverts; Anvil gas × the highest live/Anvil ratio")
    return out


def fee_reads(rpc, frm: str) -> dict:
    """Read-only: a plain value-0 call (the account need not hold ETH) and the RPC's suggested tip."""
    tr = int(rpc.call("eth_estimateGas", [{"from": frm, "to": "0x" + "00" * 19 + "01", "value": "0x0"}]), 16)
    return {"plain_transfer_estimate": tr,
            "eth_maxPriorityFeePerGas_wei": int(rpc.call("eth_maxPriorityFeePerGas", []), 16)}


def live_estimates(rpc: CH.Rpc, dep: dict, deploy_txs: list[dict]) -> list[dict]:
    """Read-only on 46630: every creation's estimate next to the gas the Anvil fork used for it."""
    created = {t["created"]: t["gasUsed"] for t in deploy_txs if t.get("created")}
    used = {n: created[dep["contracts"][n]["address"].lower()] for n in dep["contracts"]
            if dep["contracts"][n]["address"].lower() in created}
    codes = {n: c for n, c in init_codes(dep).items() if n in used}
    return estimate_creations(rpc, codes, used, dep["deployer"])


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
