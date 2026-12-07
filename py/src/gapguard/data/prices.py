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
    return pd.read_csv(p, parse_dates=["Date"], index_col="Date")[["Open", "Close"]].astype(float)


REFRESH_DAYS = 7


def refresh_tail(tail: pd.DataFrame, fetched: pd.DataFrame, since: date) -> tuple[pd.DataFrame, list[dict]]:
    """Fold a fresh fetch into the stored tail: new dates are added; stored dates on or after `since` are
    overwritten by the fetch, and every changed value is returned (a revised Yahoo bar is logged, not silent).
    Stored dates before `since` are kept as they are."""
    cut = pd.Timestamp(since)
    rev = []
    out = tail.copy()
    for d, row in fetched.iterrows():
        if d in out.index:
            if d < cut:
                continue
            for f in ("Open", "Close"):
                old, new = float(out.loc[d, f]), float(row[f])
                if not abs(old - new) < 1e-9:
                    rev.append({"date": d.strftime("%Y-%m-%d"), "field": f, "old": old, "new": new})
                    out.loc[d, f] = new
        else:
            out.loc[d, ["Open", "Close"]] = [float(row.Open), float(row.Close)]
    out.index.name = "Date"
    return out.sort_index(), rev


def yahoo_fetch(t: str, start: str, end: str) -> pd.DataFrame:
    import yfinance as yf
    time.sleep(1.0)
    df = yf.download(t, start=start, end=end, auto_adjust=False, actions=False, progress=False, interval="1d",
                     multi_level_index=False)[["Open", "Close"]].dropna()
    df.index.name = "Date"
    return df


def load(fetch_before: date | None = None, offline: bool = False, fetcher=yahoo_fetch) -> tuple[dict[str, pd.DataFrame], dict]:
    """Prices per ticker. Online with `fetch_before` (the last completed session), the tail is refetched from
    min(data end - 5 d, fetch_before - 7 d) to fetch_before: missing dates are added and dates in the last 7 days
    are re-read past the file cache (revisions printed). Offline uses the files as they are."""
    out, info = {}, {}
    tdir = paths.RAW / "prices"
    for t in sconfig.TICKERS:
        base = _read(sconfig.RAW / "prices" / f"yahoo_{t}.csv")
        tp = tdir / f"yahoo_tail_{t}.csv"
        tail = _read(tp) if tp.exists() else base.iloc[:0]
        rev = []
        if fetch_before and not offline:
            have = max(base.index.max(), tail.index.max() if len(tail) else base.index.max()).date()
            since = fetch_before - timedelta(days=REFRESH_DAYS)
            start = min(have - timedelta(days=5), since)
            df = fetcher(t, start.isoformat(), (fetch_before + timedelta(days=1)).isoformat())
            new, rev = refresh_tail(tail, df[df.index <= pd.Timestamp(fetch_before)], since)
            for r in rev:
                print(f"prices: revised Yahoo bar {t} {r['date']} {r['field']} {r['old']} -> {r['new']}")
            tdir.mkdir(parents=True, exist_ok=True)
            buf = new.to_csv(lineterminator="\n")
            if not tp.exists() or tp.read_text() != buf:
                tp.write_text(buf)
            tail = _read(tp)
        m, diffs = merge_tail(base, tail)
        out[t] = m
        info[t] = {"spike_last": str(base.index.max().date()), "last": str(m.index.max().date()),
                   "tail_rows": int(len(tail)), "overlap_diffs": diffs, "revisions": rev}
    return out, info
