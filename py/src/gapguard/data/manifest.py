"""P8: dataset manifest, `gg data check`, `gg schedule`, and py/config/addresses.json (derived addresses)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from gapguard.util import iso_z, sha256_file, write_if_changed

SPEC = {
    "closures.csv": dict(range=("freeze_utc", "open_utc"), sources=["spike Yahoo daily cache + yfinance tail (py/data/raw/prices)"],
                         schema=["closure_id", "type", "d_prev", "d_next", "freeze_utc", "resume_utc", "open_utc", "checkpoints"], onchain=[]),
    "gaps.csv": dict(range=("d_prev", "d_next"), sources=["spike gaps.compute_gaps over spike Yahoo daily cache + yfinance tail"],
                     schema=["ticker", "closure_id", "type", "d_prev", "d_next", "close_prev", "open_next", "g"], onchain=[]),
    "signals.csv": dict(range=("t_utc", "t_utc"), sources=["HIP-3 candles: spike raw/hl caches, snapshots/hip3 5m", "g: spike Yahoo",
                                                           "j: data/oracle_reopen.csv"],
                        schema=["ticker", "closure_id", "checkpoint", "t_utc", "HL_close", "HL_k", "r_k", "res", "err_min", "g", "j"], onchain=[]),
    "oracle_reopen.csv": dict(range=("freeze_utc", "post_block_ts"), sources=["Base archive eth_call: AaveOracle.getReserveSource, latestRoundData"],
                              schema=["closure_id", "token", "source", "pre_updated_at", "pre_answer", "post_updated_at", "post_answer",
                                      "min_after_resume", "j", "update_inside_freeze"],
                              onchain=[("pre_block", "pre_block_ts"), ("at_resume_block", "at_resume_block_ts"), ("post_block", "post_block_ts")]),
    "dex_weekend.csv": dict(range=("t_utc", "t_utc"), sources=["Base archive eth_call: pool slot0 / StateView.getSlot0 / getReserves",
                                                               "venue choice: spike depth.discover + quote"],
                            schema=["closure_id", "token", "checkpoint", "pool", "block", "dex_price", "oracle_frozen", "r_dex"],
                            onchain=[("block", "block_ts")]),
    "depth.csv": dict(range=("block_ts", "block_ts"), sources=["Base archive eth_call: spike depth.quote (exact-in quoters)"],
                      schema=["point", "closure_id", "token", "venue", "pool", "block", "block_ts", "size_usd", "ref_price", "out_usdc", "slippage"],
                      onchain=[("block", "block_ts")]),
    "depth_summary.csv": dict(range=("block_ts", "block_ts"), sources=["data/depth.csv"], schema=["token", "curve", "size_usd", "out_usdc"], onchain=[]),
    "closures_upcoming.json": dict(path="schedule/closures_upcoming.json", range=("freeze_utc", "open_utc"),
                                   sources=["py/config/holidays.json", "py/config/params.json"],
                                   schema=["closure_id", "type", "freeze_utc", "checkpoints", "resume_utc", "open_utc", "cross_ends_utc"], onchain=[]),
}


def _path(root: Path, name: str, spec: dict) -> Path:
    return root / spec.get("path", f"data/{name}")


def _frame(p: Path) -> pd.DataFrame:
    if p.suffix == ".json":
        return pd.DataFrame(json.loads(p.read_text())["closures"])
    return pd.read_csv(p, dtype=str, keep_default_na=False, na_values=[""])


def entry(p: Path, spec: dict, old: dict | None, commit: str) -> dict:
    df = _frame(p)
    a, b = spec["range"]
    sha = sha256_file(p)
    return {"rows": len(df), "columns": list(df.columns), "sha256": sha,
            "range": {"from": df[a].dropna().min() if len(df) else None, "to": df[b].dropna().max() if len(df) else None},
            "sources": spec["sources"], "commit": old["commit"] if old and old.get("sha256") == sha else commit}


def write(root: Path, spec: dict, commit: str, now: datetime, pending: dict) -> bool:
    mp = root / "data" / "manifest.json"
    old = json.loads(mp.read_text()) if mp.exists() else {}
    files = {n: entry(_path(root, n, s), s, old.get("files", {}).get(n), commit) for n, s in spec.items()}
    body = {"files": files, "pending": pending}
    if old and {k: old.get(k) for k in body} == body:
        return False
    return write_if_changed(mp, json.dumps({"generated_at": iso_z(now), "git_commit": commit, **body}, indent=1) + "\n")


def check_files(root: Path, spec: dict) -> list[str]:
    mp = root / "data" / "manifest.json"
    man = json.loads(mp.read_text()).get("files", {}) if mp.exists() else {}
    probs = []
    for n, s in spec.items():
        p = _path(root, n, s)
        if not p.exists():
            probs.append(f"{n}: missing")
            continue
        if n not in man:
            probs.append(f"{n}: not in manifest")
        elif man[n]["sha256"] != sha256_file(p):
            probs.append(f"{n}: sha256 differs from manifest")
        df = _frame(p)
        miss = [c for c in s["schema"] if c not in df.columns]
        if miss:
            probs.append(f"{n}: missing columns {miss}")
        for b, t in s["onchain"]:
            if b in df.columns and t in df.columns:
                k = int((df[b].isna() | df[t].isna()).sum())
                if k:
                    probs.append(f"{n}: {k} rows without {b}/{t}")
    return probs


def next_closures(sched: dict, now: datetime, n: int = 5) -> list[dict]:
    from spike.timeutil import parse_iso
    return [c for c in sched["closures"] if parse_iso(c["open_utc"]) > now][:n]


def format_closures(cl: list[dict]) -> str:
    from spike.timeutil import parse_iso, to_et
    lines = []
    for c in cl:
        lines.append(f"{c['closure_id']}  {c['type']}")
        for k in ("freeze_utc", "resume_utc", "cross_ends_utc", "open_utc"):
            t = parse_iso(c[k])
            lines.append(f"   {k.removesuffix('_utc'):10s} {c[k]}   {to_et(t).strftime('%Y-%m-%d %H:%M %Z')}")
    return "\n".join(lines)


# ---------------- addresses ----------------
def derived_addresses(data: Path) -> dict:
    """Every address in the dataset that is not in the spike's addresses.json, with its on-chain derivation."""
    from spike import depth as sd
    known = {a.lower() for a in sd.addrs().values()}
    out = {}
    o = pd.read_csv(data / "oracle_reopen.csv")
    for (tok, src), g in o.groupby(["token", "source"]):
        if src.lower() not in known:
            out[f"price_source_{tok}"] = dict(address=src, chain=8453, status="derived-onchain",
                                              source=f"AaveOracle.getReserveSource(reserve id) at blocks {int(g.at_resume_block.min())}–{int(g.at_resume_block.max())}; "
                                                     f"description() = '{g.source_description.iloc[0]}'")
    pools = pd.concat([pd.read_csv(data / "dex_weekend.csv")[["token", "venue", "pool", "block"]],
                       pd.read_csv(data / "depth.csv")[["token", "venue", "pool", "block"]]]).dropna(subset=["pool"])
    for (tok, venue, pool), g in pools.groupby(["token", "venue", "pool"]):
        if pool.lower() not in known:
            how = ("StateView pool id keccak(PoolKey)" if venue.startswith("uniswap_v4") else "factory getPool(token, USDC, fee/tickSpacing)")
            out[f"pool_{tok}_{venue}"] = dict(address=pool, chain=8453, status="derived-onchain",
                                              source=f"spike depth.discover: {how}, non-zero liquidity; used at blocks {int(g.block.min())}–{int(g.block.max())}")
    return dict(sorted(out.items()))


def addresses_used(data: Path) -> set[str]:
    o = pd.read_csv(data / "oracle_reopen.csv")
    s = set(o.source)
    for f in ("dex_weekend.csv", "depth.csv"):
        s |= set(pd.read_csv(data / f).pool.dropna())
    return {a.lower() for a in s}


# ---------------- steps ----------------
def pending(ctx) -> dict:
    from gapguard.data.closures import checkpoints
    from gapguard.data.oracle_reopen import split_closures
    p3 = [c.id for c in ctx.closures_upto_now if checkpoints(c)[0]["resume"] > ctx.now]
    from gapguard.data.signals import awaiting_g
    return {"P3": p3, "P4-P6": split_closures(ctx.closures_upto_now, ctx.launch, ctx.now)[1],
            "awaiting_g": awaiting_g(ctx)}


def build(ctx) -> dict:
    from spike.snapshot import git_commit

    from gapguard import paths
    root = ctx.data.parent
    a = write_if_changed(paths.CONFIG / "addresses.json", json.dumps(derived_addresses(ctx.data), indent=1) + "\n")
    m = write(root, SPEC, git_commit(), ctx.now, pending(ctx))
    ctx.changed += [x for x, ch in (("config/addresses.json", a), ("manifest.json", m)) if ch]
    return {"manifest_changed": m, "addresses_changed": a, "pending": pending(ctx)}


def check(ctx) -> list[str]:
    from spike import depth as sd

    from gapguard import paths
    from gapguard.data import closures as C
    from gapguard.data import signals
    probs = check_files(ctx.data.parent, SPEC)
    p = ctx.params
    hol_d = ctx.holidays
    ag, pend = C.agree_status(ctx.calendar_closures, hol_d, pd.Timestamp(p["agree_start"]).date(), ctx.now)
    if pend:
        print(f"P2 pending (d_next session not complete yet, not a disagreement): {pend}")
    if ag:
        probs.append(f"P2 calendar vs holidays disagree: {ag}")
    reg = signals.regression_f01()
    if reg["n"] != 408 or reg["n_fail"]:
        probs.append(f"P3 F01 regression: n {reg['n']}, failures {reg['n_fail']}, max diff {reg['max_abs_diff']}")
    known = {a.lower() for a in sd.addrs().values()}
    derived = {v["address"].lower() for v in json.loads((paths.CONFIG / "addresses.json").read_text()).values()}
    unk = addresses_used(ctx.data) - known - derived
    if unk:
        probs.append(f"addresses not recorded in any addresses.json: {sorted(unk)}")
    return probs
