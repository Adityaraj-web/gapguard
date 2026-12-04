"""Step orchestration: uv run spike <s1..s8|all|snapshot|report> [--offline]."""
from __future__ import annotations

import time
import traceback
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from spike import config, results, thresholds, timeutil

UTC = timezone.utc


def cb_map() -> tuple[dict, str]:
    """(c, b) per ticker from on-chain reserves (S3); else published CFs with b=0.05, labelled illustrative."""
    p = config.DATA / "aave_reserves.csv"
    if p.exists():
        r = pd.read_csv(p)
        m = {}
        for t in config.TICKERS:
            row = r[r.symbol == f"{t}c"]
            if len(row):
                m[t] = (float(row.collateral_factor.iloc[0]), float(row.max_liquidation_bonus.iloc[0]))
        if len(m) == len(config.TICKERS):
            return m, f"on-chain (block {int(r.block.iloc[0])}, {r.block_ts.iloc[0]})"
    return {t: (config.PUBLISHED_CF.get(t, 0.70), config.ILLUSTRATIVE_B) for t in config.TICKERS}, "ILLUSTRATIVE (published CFs, b=0.05)"


def s1(args) -> dict:
    from spike import gaps
    prices, meta = gaps.fetch_prices(refresh=getattr(args, "refresh", False), offline=args.offline)
    now = datetime.now(UTC)
    today_et = timeutil.to_et(now).date()
    # a bar for today is incomplete until 16:00 ET: drop it
    if timeutil.to_et(now).hour < 16:
        prices = {t: df[df.index.date < today_et] for t, df in prices.items()}
    mism = gaps.calendar_mismatches(prices)
    if mism:
        results.deviation("S1", f"calendar mismatches across tickers (dates missing for some tickers): {{k: len(v) for k, v in mism.items()}} = "
                          + str({k: len(v) for k, v in mism.items()}))
    g = gaps.compute_gaps(prices)
    gaps.split_sanity(g)
    g.to_csv(config.DATA / "gaps.csv", index=False)
    s = gaps.summary(g)
    s.to_csv(config.DATA / "gap_summary.csv", index=False)
    joint = gaps.joint_drops(g, 4, -0.05)
    out = dict(source=meta, n_rows=len(g), n_closures=int(g.closure_id.nunique()), by_type=g.drop_duplicates("closure_id").type.value_counts().to_dict(),
               first=str(g.d_prev.min()), last=str(g.d_next.max()), joint_drop_closures=joint, n_joint=len(joint),
               summary=s.to_dict("records"), calendar_mismatches={k: len(v) for k, v in mism.items()})
    results.save("s1", out)
    return out


def s2(args) -> dict:
    g = pd.read_csv(config.DATA / "gaps.csv")
    cb, cb_src = cb_map()
    ex = thresholds.exposure(g, cb, config.H_GRID)
    ex.to_csv(config.DATA / "threshold_exposure.csv", index=False)
    bk = thresholds.basket(g, cb, 1.05, config.TICKERS)
    bk_d = g[g.closure_id == bk["closure_id"]][["ticker", "g"]].to_dict("records")
    out = dict(cb=cb, cb_source=cb_src, exposure=ex.to_dict("records"), basket=bk, basket_detail=bk_d,
               net_bonus_note="liquidator net bonus = b × (1 − liquidationFee)")
    results.save("s2", out)
    return out


def s5(args) -> dict:
    from spike import hl
    coins = hl.discover_coins()
    now = datetime.now(UTC)
    g = pd.read_csv(config.DATA / "gaps.csv", parse_dates=["d_prev", "d_next"])
    rows, listing = [], {}
    for t in config.TICKERS:
        coin = coins["chosen"].get(t)
        if not coin:
            results.deviation("S5", f"{t}: no HIP-3 coin found on any dex; excluded.")
            continue
        c1 = hl.candles(coin, "1h", start_ms=int((now.timestamp() - 210 * 86400) * 1000))
        c4 = hl.candles(coin, "4h", start_ms=0)
        if not c4:
            continue
        listing[t] = datetime.fromtimestamp(c4[0]["t"] / 1000, UTC).isoformat()
        first = datetime.fromtimestamp(c4[0]["t"] / 1000, UTC)
        for r in g[g.ticker == t].itertuples():
            c = timeutil.Closure(r.d_prev.date(), r.d_next.date())
            refs = timeutil.hl_reference_times(c)
            if refs["HL_close"] < first or refs["HL_open"] > now:
                continue
            got, res_used = {}, set()
            for k, tt in refs.items():
                x = hl.ref_price(c1, tt, "1h", now=now, max_error_s=3600)
                if x is None:
                    x = hl.ref_price(c4, tt, "4h", now=now, max_error_s=4 * 3600)
                got[k] = x
                if x:
                    res_used.add(x.resolution)
            if any(v is None for v in got.values()):
                continue
            rows.append(dict(ticker=t, coin=coin, closure_id=r.closure_id, type=r.type, g=r.g,
                             **{k: v.price for k, v in got.items()}, **{f"{k}_err_min": v.error_s / 60 for k, v in got.items()},
                             **{f"{k}_res": v.resolution for k, v in got.items()},
                             resolution="4h" if "4h" in res_used else "1h",
                             r_hl=got["HL_resume"].price / got["HL_close"].price - 1,
                             r_track=got["HL_open"].price / got["HL_close"].price - 1))
    df = pd.DataFrame(rows)
    df.to_csv(config.DATA / "hl_closures.csv", index=False)
    mets = []
    for t, d in df.groupby("ticker"):
        mets.append(dict(scope=t, **hl.signal_metrics(d.r_hl, d.g), n_closures=int(d.closure_id.nunique()),
                         track_corr=float(np.corrcoef(d.r_track, d.g)[0, 1]) if len(d) > 2 else None))
    pooled = hl.signal_metrics(df.r_hl, df.g)
    # amendment 3: n = distinct closures with >= 1 (ticker, closure) pair; pooled corr over all pairs
    n_closures = int(df.closure_id.nunique())
    mets.append(dict(scope="pooled", **pooled, n_closures=n_closures, track_corr=float(np.corrcoef(df.r_track, df.g)[0, 1])))
    m = pd.DataFrame(mets)
    m.to_csv(config.DATA / "signal_metrics.csv", index=False)
    out = dict(coins=coins["chosen"], dexs=coins.get("dexs"), listing=listing, n_pairs=len(df), n_closures=n_closures,
               pooled_pearson=pooled.get("pearson"), metrics=m.to_dict("records"),
               resolution_counts=df.resolution.value_counts().to_dict(),
               max_err_min={k: float(df[f"{k}_err_min"].max()) for k in ("HL_close", "HL_freeze", "HL_resume", "HL_open")},
               closures=sorted(df.closure_id.unique().tolist()))
    results.save("s5", out)
    return out


def s3(args):
    from spike import census
    return census.run()


def s4(args):
    from spike import depth
    return depth.run()


def s6(args):
    from spike import oracle
    return oracle.run()


def s7(args):
    from spike import infra
    return infra.run()


def s8(args):
    from spike import snapshot
    r = snapshot.run(out=args.out, backfill_only=args.backfill_only, collect_only=args.collect_only, dry_run=args.dry_run)
    if not args.dry_run:
        prev = results.load("s8") or {}
        runs = prev.get("runs", []) + [r]
        results.save("s8", {"runs": runs})
    return r


def report(args):
    from spike import charts, report as R
    charts.all_charts()
    R.write()


STEPS = {"s1": s1, "s2": s2, "s3": s3, "s4": s4, "s5": s5, "s6": s6, "s7": s7, "s8": s8, "report": report}
ORDER = ["s1", "s3", "s2", "s4", "s5", "s6", "s7", "s8", "report"]
OFFLINE_ORDER = ["s1", "s2", "s5", "report"]


def run(args) -> int:
    if args.step == "snapshot":
        args.step = "s8"
    names = (OFFLINE_ORDER if args.offline else ORDER) if args.step == "all" else [args.step]
    failed = []
    for n in names:
        t = time.time()
        print(f"== {n}")
        try:
            if n != "report":
                results.clear_deviations(n.upper())
            STEPS[n](args)
            print(f"   {n} ok ({time.time() - t:.0f}s)")
        except Exception as e:
            failed.append(n)
            print(f"   {n} FAILED: {e}")
            traceback.print_exc()
            results.save(f"{n}_error", {"error": str(e)[:2000], "at": datetime.now(UTC).isoformat()})
            if n in ("s1",):
                break
        else:
            p = config.DATA / f"results_{n}_error.json"
            if p.exists():
                p.unlink()
    if args.offline and args.step == "all":
        print("offline: S3, S4, S6, S7, S8 need the network and were not re-run.")
    return 1 if failed else 0
