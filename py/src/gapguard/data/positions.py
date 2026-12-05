"""P7: position panel loader. Reads the spike's committed S8 snapshots (snapshots/positions/*.csv with a JSON
sidecar each) into one frame. No files are written."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

META = ["kind", "closure_id", "block", "block_ts", "target_time"]


def default_dir() -> Path:
    from spike import config as sconfig
    return sconfig.SNAPSHOTS / "positions"


def load(d: Path | None = None) -> pd.DataFrame:
    """One row per (snapshot, position): kind, closure_id, block, block_ts, target_time, px_<SYM> oracle prices
    from the sidecar, then the CSV columns (per-token collateral raw/usd, coll_other_usd, debt, hf, avg_cf).
    CSVs without a sidecar are ignored."""
    d = Path(d or default_dir())
    frames = []
    for js in sorted(d.glob("*.json")):
        csv = js.with_suffix(".csv")
        if not csv.exists():
            continue
        m = json.loads(js.read_text())
        df = pd.read_csv(csv, dtype={"position_key": str})
        for k in META:
            df.insert(META.index(k), k, m.get(k) or None)
        for sym, px in sorted((m.get("oracle_prices") or {}).items()):
            df[f"px_{sym}"] = float("nan") if px is None else float(px)
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["block"] = df.block.astype("int64")
    for c in ("block_ts", "target_time"):
        df[c] = pd.to_datetime(df[c], utc=True)
    px = [c for c in df.columns if c.startswith("px_")]
    return df[META + px + [c for c in df.columns if c not in META + px]]


def latest(kind: str = "freeze", d: Path | None = None) -> pd.DataFrame:
    """The most recent snapshot (by target_time) of a kind. F08 uses latest("freeze") as today's positions."""
    df = load(d)
    df = df[df.kind == kind]
    return df[df.target_time == df.target_time.max()].reset_index(drop=True)
