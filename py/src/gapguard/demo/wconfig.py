"""The demo window timeline (F09 plan §4) and the CRE workflow config written from a deployment (Q2, Q14).

Window (relative to T, the chain time when the demo is scheduled):
  freeze T+5 min · checkpoints freeze/mid/late/resume at T+5/10/15/20 · resume T+25 · clearAt T+35 · crossEndsAt T+45
(clearAt = crossEndsAt − OpeningCross.settleBuffer 600).
"""
from __future__ import annotations

import json
from pathlib import Path

from gapguard import paths

MIN = 60
SETTLE_BUFFER = 600
CHECKPOINTS = ("freeze", "mid", "late", "resume")
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
CRE_CONFIG = paths.REPO / "cre" / "gapguard-workflow" / "config"
# Write gas limits of the demo config, which the runner rewrites per run (run.sh demo → config/demo.json). Band 10M,
# the CRE per-transaction maximum: on 46630 the write also pays L1 posting gas (5.50M at the 2026-12-16 peak).
GAS_LIMIT = {"band": "10000000", "enlist": "10000000", "clear": "10000000"}


def demo_window(closure_id: int, now: int) -> tuple[dict, dict, dict]:
    w = {"closureId": closure_id, "freezeStart": now + 5 * MIN, "resumeAt": now + 25 * MIN,
         "crossEndsAt": now + 45 * MIN}
    cp = {k: now + (5 + 5 * i) * MIN for i, k in enumerate(CHECKPOINTS)}
    t = {"clearAt": w["crossEndsAt"] - SETTLE_BUFFER, "enlistAt": w["resumeAt"] + MIN,
         "bidsAt": w["resumeAt"] + 2 * MIN, "fallbackAt": w["crossEndsAt"] + MIN}
    return w, cp, t


def workflow_config(target: str, dep: dict, w: dict, checkpoints: dict[str, int]) -> dict:
    if not (w["freezeStart"] < w["resumeAt"] < w["crossEndsAt"]):
        raise ValueError("window times out of order")
    if any(not (w["freezeStart"] <= t < w["resumeAt"]) for t in checkpoints.values()):
        raise ValueError("checkpoints must lie in [freezeStart, resumeAt)")
    c = {n: v["address"] for n, v in dep["contracts"].items()}
    return {
        "target": target, "writeChain": "robinhood-testnet", "readChain": "robinhood-testnet", "readBlock": "latest",
        "multicall3": MULTICALL3,
        "schedule": [{"id": f"demo-{w['closureId']}", "closureId": w["closureId"], "freezeStart": w["freezeStart"],
                      "resumeAt": w["resumeAt"], "crossEndsAt": w["crossEndsAt"],
                      "hlCloseAt": w["freezeStart"] - 4 * 3600,
                      "checkpoints": [{"name": k, "t": checkpoints[k]} for k in CHECKPOINTS if k in checkpoints]}],
        "registry": c["BandRegistry"], "bandReceiver": c["BandRegistry"], "oracle": c["GapguardOracle"],
        "assets": [{"ticker": t, "asset": dep["stocks"][t], "feed": None, "pool": None, "hlCoin": None}
                   for t in ("TSLA", "AMZN")],
        "gasLimit": dict(GAS_LIMIT),
        "keeper": {"market": c["GapguardMarket"], "cross": c["OpeningCross"], "keeper": c["CrossKeeper"],
                   "maxBorrowers": 32, "nEnlist": 20},
        "hip3Url": "https://api.hyperliquid.xyz/info",
    }


def config_path(target: str, cfg_dir: Path | None = None) -> Path:
    """The file cre/scripts/run.sh (and workflow.yaml) reads for the target: demo → demo.json, local → demo.local.json."""
    return (cfg_dir or CRE_CONFIG) / ("demo.local.json" if target == "local" else "demo.json")


def write(target: str, cfg: dict, cfg_dir: Path | None = None) -> Path:
    p = config_path(target, cfg_dir)
    p.write_text(json.dumps(cfg, indent=1) + "\n")
    return p


def wire_shadow(dep: dict, path: Path | None = None) -> Path:
    """E9 (testnet deploy only): point config/shadow.json's registry and bandReceiver at the shadow BandRegistry on
    46630. Every other field is kept. Shadow broadcasts stay the owner's, later (run.sh refuses them until this)."""
    p = path or CRE_CONFIG / "shadow.json"
    cfg = json.loads(p.read_text())
    a = dep["contracts"]["ShadowBandRegistry"]["address"]
    cfg["registry"] = cfg["bandReceiver"] = a
    p.write_text(json.dumps(cfg, indent=1) + "\n")
    return p
