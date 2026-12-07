"""P3: HIP-3 signal panel. r_k = HL_k / HL_close - 1 at each kept checkpoint of each closure since listing.

Reference price: spike hl.ref_price (close of the last completed candle with close time <= target), trying
5m (snapshot candles, max error 5 min), then 1h (1 h), then 4h (4 h). F01 S5 used 1h -> 4h only; the regression
check reruns that rule on the spike's own caches (Deviations: 5m vs F01).
"""
from __future__ import annotations

import csv
import gzip
import json
from datetime import datetime, timezone

import pandas as pd
from spike import config as sconfig
from spike import hl
from spike.timeutil import Closure, hl_reference_times

from gapguard import paths

UTC = timezone.utc
PREFER = ("5m", "1h", "4h")
F01_PREFER = ("1h", "4h")
MAX_ERR = {"5m": 300, "1h": 3600, "4h": 4 * 3600}


def select_ref(by_res: dict, target: datetime, prefer=PREFER, now: datetime | None = None, max_err=MAX_ERR):
    for res in prefer:
        cs = by_res.get(res)
        if cs:
            r = hl.ref_price(cs, target, res, now=now, max_error_s=max_err[res])
            if r is not None:
                return r
    return None


GAP_COLS = ["ticker", "closure_id", "type", "d_prev", "d_next", "close_prev", "open_next", "g"]


def gap_rows(g: pd.DataFrame) -> pd.DataFrame:
    """All-closure daily gaps (spike.gaps.compute_gaps) as the committed gaps.csv table (F03 M0)."""
    out = g[GAP_COLS].copy()
    for c in ("d_prev", "d_next"):
        out[c] = out[c].astype(str)
    return out.sort_values(["closure_id", "ticker"]).reset_index(drop=True)


def r_k(hl_k: float, hl_close: float) -> float:
    return hl_k / hl_close - 1


def rows_for(c: Closure, ticker: str, coin: str, by_res: dict, now: datetime | None = None) -> list[dict]:
    from gapguard.data.closures import checkpoints
    kept, _ = checkpoints(c)
    rc = select_ref(by_res, hl_reference_times(c)["HL_close"], now=now)
    if rc is None:
        return []
    out = []
    for k, t in kept.items():
        rk = select_ref(by_res, t, now=now)
        if rk is None:
            continue
        out.append(dict(ticker=ticker, coin=coin, closure_id=c.id, type=c.type, checkpoint=k,
                        t_utc=t.strftime("%Y-%m-%dT%H:%M:%SZ"), HL_close=rc.price, close_res=rc.resolution,
                        close_err_min=rc.error_s / 60, HL_k=rk.price, res=rk.resolution, err_min=rk.error_s / 60,
                        r_k=r_k(rk.price, rc.price)))
    return out


def f01_r_hl(c: Closure, candles: dict) -> float | None:
    refs = hl_reference_times(c)
    a = select_ref(candles, refs["HL_close"], F01_PREFER)
    b = select_ref(candles, refs["HL_resume"], F01_PREFER)
    return None if a is None or b is None else r_k(b.price, a.price)


# ---------------- candle sources ----------------
def _json(p):
    return json.loads(p.read_text()) if p.exists() else []


def spike_candles(coin: str) -> dict:
    f = coin.replace(":", "_")
    return {iv: _json(sconfig.RAW / "hl" / f"candles_{f}_{iv}.json") for iv in ("1h", "4h")}


def snapshot_5m(coin: str) -> list[dict]:
    out = []
    for p in sorted((sconfig.SNAPSHOTS / "hip3").glob("*_5m.csv.gz")):
        with gzip.open(p, "rt") as fh:
            out += [{**r, "t": int(r["t"]), "T": int(r["T"])} for r in csv.DictReader(fh) if r["s"] == coin]
    return hl.merge_candles([], out)


def all_candles(coin: str) -> dict:
    sp = spike_candles(coin)
    f = coin.replace(":", "_")
    by = {iv: hl.merge_candles(sp[iv], _json(paths.RAW / "hl" / f"candles_{f}_{iv}.json")) for iv in ("1h", "4h")}
    by["5m"] = snapshot_5m(coin)
    return by


def fetch_missing(coin: str, by: dict, needed_until: datetime, now: datetime) -> list[str]:
    """Fetch 1h/4h (latest 5000) only if the cache ends before `needed_until`. Never fetches 5m."""
    from gapguard import io
    fetched = []
    for iv in ("1h", "4h"):
        cs = by[iv]
        last_close = (cs[-1]["t"] + hl.INTERVAL_MS[iv]) / 1000 if cs else 0
        if last_close >= needed_until.timestamp() or io.client().offline:
            continue
        end = int(now.timestamp() * 1000)
        start = 0 if iv == "4h" else end - 5000 * hl.INTERVAL_MS[iv]
        new = io.client().post_json(sconfig.HL_API, {"type": "candleSnapshot", "req": {
            "coin": coin, "interval": iv, "startTime": start, "endTime": end}}, cache=False) or []
        # keep only candles completed at fetch time (an open candle would change later)
        new = [x for x in new if x["t"] + hl.INTERVAL_MS[iv] <= end]
        p = paths.RAW / "hl" / f"candles_{coin.replace(':', '_')}_{iv}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(hl.merge_candles(_json(p), new)))
        by[iv] = hl.merge_candles(by[iv], new)
        fetched.append(iv)
    return fetched


def coins() -> dict:
    return json.loads((sconfig.RAW / "hl" / "coins.json").read_text())["chosen"]


# ---------------- regression ----------------
def regression_f01() -> dict:
    df = pd.read_csv(sconfig.DATA / "hl_closures.csv")
    cache = {}
    diffs, fails = [], []
    for r in df.itertuples():
        if r.coin not in cache:
            cache[r.coin] = spike_candles(r.coin)
        v = f01_r_hl(Closure.from_id(r.closure_id), cache[r.coin])
        d = abs(v - r.r_hl) if v is not None else float("inf")
        diffs.append(d)
        if d > 1e-12:
            fails.append((r.ticker, r.closure_id, v, r.r_hl))
    return {"n": len(df), "n_fail": len(fails), "max_abs_diff": max(diffs), "fails": fails[:10]}


# ---------------- builder ----------------
def assemble(closures, now: datetime, g: pd.DataFrame, tickers, row_fn) -> tuple[list[dict], list[str], list[str]]:
    """P3 rows with g for each closure whose resume has passed and whose g exists (gaps.csv). Returns
    (rows, pending: resume in the future, awaiting_g: resume passed but d_next session not complete). No row is
    written without a finite g. `row_fn(c, ticker)` gives that closure's rows without g."""
    from gapguard.data.closures import checkpoints
    gmap = {(r.ticker, r.closure_id): float(r.g) for r in g.itertuples() if pd.notna(r.g)}
    gids = {cid for _, cid in gmap}
    pend = [c.id for c in closures if checkpoints(c)[0]["resume"] > now]
    done = [c for c in closures if checkpoints(c)[0]["resume"] <= now]
    awaiting = [c.id for c in done if c.id not in gids]
    rows = []
    for tk in tickers:
        for c in done:
            if c.id in gids and (tk, c.id) in gmap:
                for r in row_fn(c, tk):
                    rows.append({**r, "g": gmap[(tk, c.id)]})
    return rows, pend, awaiting


def awaiting_g(ctx) -> list[str]:
    """Closures whose resume has passed but whose g is not in the price calendar yet (manifest: awaiting g)."""
    from spike import gaps

    from gapguard.data.closures import checkpoints
    gids = set(gaps.compute_gaps(ctx.prices).closure_id)
    return [c.id for c in ctx.closures_upto_now if checkpoints(c)[0]["resume"] <= ctx.now and c.id not in gids]


def build(ctx) -> dict:
    from spike import gaps

    from gapguard.data.closures import checkpoints
    now = ctx.now
    cl = ctx.closures_upto_now
    done = [c for c in cl if checkpoints(c)[0]["resume"] <= now]
    need = max(checkpoints(c)[0]["resume"] for c in done)
    g = gaps.compute_gaps(ctx.prices)
    ctx.write_csv("gaps.csv", gap_rows(g))
    fetched, listing, cands = {}, {}, {}
    for tk, coin in sorted(coins().items()):
        by = all_candles(coin)
        fetched[tk] = fetch_missing(coin, by, need, now)
        first = datetime.fromtimestamp(by["4h"][0]["t"] / 1000, UTC)
        listing[tk] = first.isoformat()
        cands[tk] = (coin, by, first)

    def row_fn(c, tk):
        coin, by, first = cands[tk]
        return [] if hl_reference_times(c)["HL_close"] < first else rows_for(c, tk, coin, by, now=now)

    rows, pend, awaiting = assemble(cl, now, g, sorted(cands), row_fn)
    ctx.pending["P3"] = pend
    ctx.pending["awaiting_g"] = awaiting
    df = pd.DataFrame(rows).sort_values(["closure_id", "ticker", "t_utc"]).reset_index(drop=True)
    assert df.g.notna().all(), "P3: a row without g"
    df = join_j(df, ctx)
    ctx.write_csv("signals.csv", df)
    reg = regression_f01()
    return {"rows": len(df), "closures": int(df.closure_id.nunique()), "res_counts": df.res.value_counts().to_dict(),
            "fetched": {k: v for k, v in fetched.items() if v}, "pending": pend, "awaiting_g": awaiting,
            "f01_regression": {k: reg[k] for k in ("n", "n_fail", "max_abs_diff")}}


def join_j(df: pd.DataFrame, ctx) -> pd.DataFrame:
    """j (oracle reopen jump) from data/oracle_reopen.csv when it exists (P4)."""
    p = ctx.data / "oracle_reopen.csv"
    if not p.exists():
        return df.assign(j=pd.NA)
    o = pd.read_csv(p)[["closure_id", "token", "j"]]
    o["ticker"] = o.token.str.removesuffix("c")
    return df.merge(o[["ticker", "closure_id", "j"]], on=["ticker", "closure_id"], how="left")
