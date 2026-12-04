"""S1: daily-proxy closure gaps g = Open(d_next)/Close(d_prev) - 1."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from spike import config, timeutil


class SplitSanityError(AssertionError):
    pass


def calendar(prices: dict[str, pd.DataFrame]) -> list:
    days = set()
    for df in prices.values():
        days |= {d.date() for d in df.index}
    return sorted(days)


def calendar_mismatches(prices: dict[str, pd.DataFrame]) -> dict[str, list[str]]:
    cal = set(calendar(prices))
    out = {}
    for t, df in prices.items():
        miss = sorted(cal - {d.date() for d in df.index})
        if miss:
            out[t] = [d.isoformat() for d in miss]
    return out


def compute_gaps(prices: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Closures come from the union calendar; a ticker contributes only where it has both days."""
    cl = timeutil.closures_from_days(calendar(prices))
    rows = []
    for t, df in prices.items():
        idx = {d.date(): i for i, d in enumerate(df.index)}
        for c in cl:
            if c.d_prev in idx and c.d_next in idx:
                cp = float(df["Close"].iloc[idx[c.d_prev]])
                on = float(df["Open"].iloc[idx[c.d_next]])
                if np.isfinite(cp) and np.isfinite(on) and cp > 0 and on > 0:
                    rows.append(dict(ticker=t, d_prev=c.d_prev, d_next=c.d_next, type=c.type,
                                     close_prev=cp, open_next=on, g=on / cp - 1))
    df = pd.DataFrame(rows, columns=["ticker", "d_prev", "d_next", "type", "close_prev", "open_next", "g"])
    if len(df):
        df["closure_id"] = df.d_prev.astype(str) + "_" + df.d_next.astype(str)
    return df


def split_sanity(g: pd.DataFrame, limit: float = 0.5):
    bad = g[g.g.abs() > limit]
    if len(bad):
        raise SplitSanityError(f"{len(bad)} closures with |g|>{limit}: {bad[['ticker', 'd_prev', 'g']].head().to_dict('records')}")


def summary(g: pd.DataFrame) -> pd.DataFrame:
    out = []
    for t, d in g.groupby("ticker"):
        w = d.nsmallest(5, "g")
        out.append(dict(ticker=t, n=len(d), sigma=d.g.std(), p1=d.g.quantile(.01), p5=d.g.quantile(.05),
                        p95=d.g.quantile(.95), p99=d.g.quantile(.99), min=d.g.min(), max=d.g.max(),
                        worst5="; ".join(f"{r.d_prev}→{r.d_next} {r.g:+.2%}" for r in w.itertuples())))
    return pd.DataFrame(out)


def joint_drops(g: pd.DataFrame, k: int = 4, thr: float = -0.05) -> list[str]:
    cid = g.d_prev.astype(str) + "_" + g.d_next.astype(str)
    cnt = g.assign(cid=cid, hit=g.g <= thr).groupby("cid").hit.sum()
    return sorted(cnt[cnt >= k].index.tolist())


# ---------------- I/O ----------------
def fetch_prices(refresh: bool = False, offline: bool = False) -> tuple[dict[str, pd.DataFrame], dict]:
    """Yahoo daily OHLC, auto_adjust=False (split-adjusted Open/Close), cached to data/raw/prices/."""
    import yfinance as yf

    from spike import http
    d = config.RAW / "prices"
    d.mkdir(parents=True, exist_ok=True)
    out, meta = {}, {}
    for t in config.TICKERS:
        p = d / f"yahoo_{t}.csv"
        m = d / f"yahoo_{t}.meta.json"
        if p.exists() and not refresh:
            df = pd.read_csv(p, parse_dates=["Date"], index_col="Date")
            meta[t] = json.loads(m.read_text()) if m.exists() else {}
        else:
            if offline or http.client().offline:
                raise http.OfflineMiss(f"prices for {t} not cached")
            import time
            time.sleep(1.0)
            df = yf.download(t, start="2015-01-01", end=(pd.Timestamp.utcnow() + pd.Timedelta(days=1)).strftime("%Y-%m-%d"),
                             auto_adjust=False, actions=False, progress=False, interval="1d", multi_level_index=False)
            df = df[["Open", "Close"]].dropna()
            df.index.name = "Date"
            df.to_csv(p)
            meta[t] = {"source": "yahoo (yfinance auto_adjust=False)", "fetched_at": datetime.now(timezone.utc).isoformat(),
                       "rows": len(df), "first": str(df.index[0].date()), "last": str(df.index[-1].date())}
            m.write_text(json.dumps(meta[t]))
        out[t] = df
    return out, meta
