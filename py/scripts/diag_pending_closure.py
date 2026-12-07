"""Ground truth for the pending-closure bug (closure 2026-12-04_07, Monday rebuild before 16:00 ET).

Prints: the merged price frame's last date per ticker and whether 2026-12-07 is in it; the 2026-12-04_07 P3 rows
a rebuild at `now` would produce (in memory, offline candles, nothing written) and which columns are NaN; and how
the Yahoo tail is cached (file, mtime, last row, and whether a rerun would refetch it).
Usage: uv run python scripts/diag_pending_closure.py [--now ISO]
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone

import pandas as pd
from _diag import Tee
from spike import config as sconfig
from spike import gaps
from spike.timeutil import hl_reference_times

from gapguard import io, paths
from gapguard.build import Ctx
from gapguard.data import prices, signals
from gapguard.data.closures import checkpoints

CID = "2026-12-04_2026-12-07"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", default=None)
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(timezone.utc)
    io.set_offline(True)
    out = Tee("pending_closure")
    out(f"now = {now.isoformat()}")

    out("\n== 1. merged price frame (offline) ==")
    px, info = prices.load(offline=True)
    for t, df in px.items():
        out(f"  {t}: last={df.index.max().date()} has_2026-12-07={pd.Timestamp('2026-12-07') in df.index} {info[t]}")

    ctx = Ctx(now=now, offline=True)
    cal_ids = {c.id for c in ctx.calendar_closures}
    allc = {c.id: c for c in ctx.closures_upto_now}
    out("\n== 2. closure 2026-12-04_07 ==")
    out(f"  in calendar closures (P2, session completed): {any(i.startswith('2026-12-04') for i in cal_ids)}")
    c = next((v for k, v in allc.items() if k.startswith("2026-12-04")), None)
    out(f"  in closures_upto_now (boundaries passed): {c.id if c else None}")
    if c:
        resume = checkpoints(c)[0]["resume"]
        out(f"  resume checkpoint = {resume.isoformat()}  passed={resume <= now}")
        g = gaps.compute_gaps(ctx.prices)
        gsub = g[g.closure_id == c.id]
        out(f"  gaps rows for it: {len(gsub)}")
        rows = []
        for tk, coin in sorted(signals.coins().items()):
            by = signals.all_candles(coin)
            first = datetime.fromtimestamp(by["4h"][0]["t"] / 1000, timezone.utc)
            if hl_reference_times(c)["HL_close"] < first:
                continue
            gmap = {(r.ticker, r.closure_id): r.g for r in g.itertuples()}
            for r in signals.rows_for(c, tk, coin, by, now=now):
                r["g"] = gmap.get((tk, c.id))
                rows.append(r)
        df = pd.DataFrame(rows)
        out(f"  P3 rows a rebuild would write: {len(df)}")
        if len(df):
            df = signals.join_j(df, ctx)
            out("  NaN columns: " + str({k: int(v) for k, v in df.isna().sum().items() if v}))
            out(df[["ticker", "checkpoint", "r_k", "g", "j"]].to_string(index=False))

    out("\n== 3. Yahoo tail cache ==")
    out("  The tail is NOT fetched through LayeredClient: prices.load calls yfinance directly and writes")
    out("  py/data/raw/prices/yahoo_tail_<T>.csv. Cache key = ticker (one file). Refetch rule: only if")
    out("  max(spike, tail) date < fetch_before (last completed session).")
    for t in sconfig.TICKERS:
        p = paths.RAW / "prices" / f"yahoo_tail_{t}.csv"
        if p.exists():
            d = pd.read_csv(p)
            mt = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc)
            out(f"  {p.name}: mtime={mt.isoformat(timespec='seconds')} rows={len(d)} last={d.Date.iloc[-1]}")
    from datetime import timedelta

    from gapguard.data import closures as C
    from spike.timeutil import et, to_et
    today = to_et(now).date()
    last = max(d for d in C.trading_days(today - timedelta(days=10), today, ctx.holidays) if et(d, 16) <= now)
    out(f"  fetch_before (last completed session at now) = {last}")
    out("  Staleness: once a row for date D is in the tail file it is never refetched (D >= fetch_before).")
    out("  If the fetch ran shortly after 16:00 ET before Yahoo finalised D's daily bar, a provisional Close")
    out("  would be kept forever. Fetch end = fetch_before + 1 day (exclusive), so an in-progress session is")
    out("  not requested.")
    out.save()


if __name__ == "__main__":
    main()
