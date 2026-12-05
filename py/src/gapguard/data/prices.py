"""Yahoo daily prices: the spike's cache (read-only) plus a tail fetched into py/data/raw/prices.

On overlapping dates the spike's values win, so F01 results stay reproducible; differing overlaps are reported.
"""
from __future__ import annotations

import time
from datetime import date, timedelta

import pandas as pd
from spike import config as sconfig

from gapguard import paths


def merge_tail(base: pd.DataFrame, tail: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    both = base.index.intersection(tail.index)
    diffs = [d.strftime("%Y-%m-%d") for d in both
             if not (abs(base.loc[d, "Open"] - tail.loc[d, "Open"]) < 1e-9 and abs(base.loc[d, "Close"] - tail.loc[d, "Close"]) < 1e-9)]
    m = pd.concat([base, tail[~tail.index.isin(base.index)]]).sort_index()
    return m, diffs


def _read(p) -> pd.DataFrame:
    return pd.read_csv(p, parse_dates=["Date"], index_col="Date")[["Open", "Close"]]


def load(fetch_before: date | None = None, offline: bool = False) -> tuple[dict[str, pd.DataFrame], dict]:
    """Prices per ticker. If `fetch_before` is given and the data ends before it, fetch the tail (not offline)."""
    out, info = {}, {}
    tdir = paths.RAW / "prices"
    for t in sconfig.TICKERS:
        base = _read(sconfig.RAW / "prices" / f"yahoo_{t}.csv")
        tp = tdir / f"yahoo_tail_{t}.csv"
        tail = _read(tp) if tp.exists() else base.iloc[:0]
        if fetch_before and not offline and max(base.index.max(), tail.index.max() if len(tail) else base.index.max()).date() < fetch_before:
            import yfinance as yf
            time.sleep(1.0)
            start = (base.index.max() - timedelta(days=5)).strftime("%Y-%m-%d")
            df = yf.download(t, start=start, end=(fetch_before + timedelta(days=1)).isoformat(), auto_adjust=False,
                             actions=False, progress=False, interval="1d", multi_level_index=False)[["Open", "Close"]].dropna()
            df.index.name = "Date"
            tdir.mkdir(parents=True, exist_ok=True)
            df.to_csv(tp)
            tail = _read(tp)
        m, diffs = merge_tail(base, tail)
        out[t] = m
        info[t] = {"spike_last": str(base.index.max().date()), "last": str(m.index.max().date()),
                   "tail_rows": int(len(tail)), "overlap_diffs": diffs}
    return out, info
