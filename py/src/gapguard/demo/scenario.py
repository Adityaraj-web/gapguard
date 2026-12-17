"""Demo scenarios (F09 plan §5, E3, E5). A scenario file is self-contained: anchors, reopened prices, the stated depth
curve and the sources, so `gg demo predict` and `gg demo run` never re-read py/data (E10: data stays on main).

kind "historical-gap": anchor = F08's primary snapshot price (Base block 69,234,122, Q4); resume = F08's rule
                       round-half-even(anchor · (1 + g)) (replay.inputs.resume_prices), g from py/data/gaps.csv.
kind "real-reopen":    anchor = the oracle's last pre-freeze answer; resume = its first answer after the 20:00 ET
                       resume (py/data/oracle_reopen.csv, j). Used for 2026-11-20 (Q3).
"""
from __future__ import annotations

import json
from pathlib import Path

from gapguard import paths
from gapguard.replay.depth import Curve

LABEL = "historical replay on testnet time; testnet values are not mainnet evidence"
TICKERS = ("TSLA", "AMZN")
DIR = paths.PY / "demo" / "scenarios"
KINDS = ("historical-gap", "real-reopen")


def make(*, sid: str, closure_id: str, kind: str, anchors: dict[str, int], moves: dict[str, float],
         curves: dict[str, dict], sources: dict, resumes: dict[str, int] | None = None, notes: list[str] = ()) -> dict:
    """moves: g (historical-gap) or j (real-reopen) per ticker. resumes: explicit reopened prices (real-reopen)."""
    if kind not in KINDS:
        raise ValueError(kind)
    tick = {}
    for t in TICKERS:
        a = int(anchors[t])
        r = int(resumes[t]) if resumes else int(round(a * (1 + moves[t])))
        tick[t] = {"anchor": a, "resume": r, "move": moves[t], "move_kind": "g" if kind == "historical-gap" else "j"}
    s = {"id": sid, "closure_id": closure_id, "label": LABEL, "kind": kind, "tickers": tick,
         "depth": {t: curves[t] for t in TICKERS}, "demand": "F08 pool-arbitrage bids, m = 1, usd scaling (E2)",
         "sources": sources, "notes": list(notes)}
    validate(s)
    return s


def validate(s: dict) -> None:
    if s.get("label") != LABEL:
        raise ValueError(f"scenario {s.get('id')}: missing or wrong label (E5)")
    if s.get("kind") not in KINDS:
        raise ValueError(f"scenario {s.get('id')}: kind")
    for t in TICKERS:
        x = s["tickers"][t]
        if not (x["anchor"] > 0 and x["resume"] > 0):
            raise ValueError(f"scenario {s['id']}: {t} prices")
        d = s["depth"][t]
        if len(d["sizes_usd"]) != len(d["out_usdc"]) or not d["sizes_usd"]:
            raise ValueError(f"scenario {s['id']}: {t} depth curve")


def curve_of(d: dict, ticker: str = "") -> Curve:
    return Curve.from_grid(ticker, d["sizes_usd"], d["out_usdc"], d.get("ref_price"), d.get("label", ""))


def path(sid: str) -> Path:
    return DIR / f"{sid}.json"


def load(sid: str) -> dict:
    s = json.loads(path(sid).read_text())
    validate(s)
    return s


def save(s: dict) -> Path:
    DIR.mkdir(parents=True, exist_ok=True)
    p = path(s["id"])
    p.write_text(json.dumps(s, indent=1) + "\n")
    return p


def ids() -> list[str]:
    return sorted(p.stem for p in DIR.glob("*.json"))
