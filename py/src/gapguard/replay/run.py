"""`gg replay run`: the pre-registered grid (docs/specs/F08-plan.md §4) → py/results/f08/runs/<run_id>.csv, summary.json.

One-at-a-time sensitivities around the primary. A run id is the first 12 hex of sha256(canonical config JSON +
data manifest sha256), so the same inputs always give the same id and the same bytes.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import time
from dataclasses import asdict, dataclass, field, replace

import numpy as np
import pandas as pd

from gapguard import paths
from gapguard.replay import bands as BD
from gapguard.replay import depth as DP
from gapguard.replay import engine as EN
from gapguard.replay import inputs as IN
from gapguard.replay.inputs import TICKERS

RESULTS = paths.PY / "results" / "f08"
SEEDS = tuple(range(200))
DEPTH_CURVES = {"latest": "latest_pre_resume", "median": "median", "worst": "worst_250k"}


@dataclass(frozen=True)
class RunConfig:
    name: str
    kind: str = "replay"                 # replay | real
    positions: str = IN.PRIMARY
    depth: str = "latest"                # latest | median | worst (depth_summary curve at resume)
    scale: str = "usd"                   # usd (Q5) | qty (B2)
    order: str = "size"                  # size | random
    seeds: tuple = ()
    m: float = 1.0
    band: str = "fresh"                  # fresh | stale (M5)
    spcx: str = "frozen"                 # frozen | paused (M5)
    usdc: str = "sidecar"                # sidecar | 1e8
    kappa: str = "0.005"

    def canonical(self) -> dict:
        d = asdict(self)
        d["seeds"] = [min(self.seeds), max(self.seeds), len(self.seeds)] if self.seeds else []
        return d


def run_id(cfg: RunConfig, manifest: str) -> str:
    blob = json.dumps({"config": cfg.canonical(), "manifest": manifest}, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:12]


PRIMARY = RunConfig("primary")


def grid() -> list[RunConfig]:
    return [
        PRIMARY,
        replace(PRIMARY, name="pos-63186122", positions=IN.SENSITIVITY[0]),
        replace(PRIMARY, name="pos-66210122", positions=IN.SENSITIVITY[1]),
        replace(PRIMARY, name="depth-median", depth="median"),
        replace(PRIMARY, name="depth-worst_250k", depth="worst"),
        replace(PRIMARY, name="depth-qty", scale="qty"),
        replace(PRIMARY, name="m-2", m=2.0),
        replace(PRIMARY, name="m-4", m=4.0),
        replace(PRIMARY, name="order-random", order="random", seeds=SEEDS),
        replace(PRIMARY, name="stale-band", band="stale"),
        replace(PRIMARY, name="spcx-paused", spcx="paused"),
        replace(PRIMARY, name="usdc-1e8", usdc="1e8"),
        RunConfig("real-weekends", kind="real", positions="own", depth="own"),
    ]


def select(flags: dict) -> list[RunConfig]:
    """CLI filters: no flags = the full grid; otherwise the primary plus the runs varying the flagged dimensions."""
    g = grid()
    if not any(flags.values()):
        return g
    keep = [PRIMARY]
    for c in g[1:]:
        if flags.get("positions") == "all3" and c.name.startswith("pos-"):
            keep.append(c)
        if flags.get("depth") and ((flags["depth"] in ("median", "worst") and c.depth == flags["depth"])
                                   or (flags["depth"] == "qty" and c.scale == "qty")):
            keep.append(c)
        if flags.get("order") == "random" and c.order == "random":
            keep.append(c)
        if flags.get("m") and c.m in {float(x) for x in str(flags["m"]).split(",")} and c.m != 1.0:
            keep.append(c)
    return keep


# ---------------------------------------------------------------- order
def order_size(keys: list[str], st: dict) -> list[str]:
    return sorted(keys, key=lambda k: (-st[k].debt, k))


def order_random(seed: int, closure_index: int):
    def f(keys: list[str], st: dict) -> list[str]:
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, closure_index])))
        ks = sorted(keys)
        return [ks[i] for i in rng.permutation(len(ks))]
    return f


# ---------------------------------------------------------------- context
@dataclass
class Context:
    ds: object
    loco: BD.Loco
    reserves: dict
    gaps: dict
    closures: list                      # all closure ids, sorted
    types: dict
    post_open: tuple                    # (closure_id, curves)
    book_loader: object = None          # name -> Book (tests and the timing fixture inject synthetic books)
    real: list = field(default_factory=list)
    _books: dict = field(default_factory=dict)

    def book(self, name: str) -> IN.Book:
        if name not in self._books:
            self._books[name] = (self.book_loader or IN.load_book_enabled)(name)
        return self._books[name]


def context(ds=None, book_loader=None, real: bool = True) -> Context:
    ds = ds or IN.load_dataset()
    cl = ds.closures.sort_values("closure_id")
    return Context(ds, BD.build_loco(ds), IN.load_reserves(), IN.gap_table(ds), list(cl.closure_id),
                   dict(zip(cl.closure_id, cl.type)), IN.latest_post_open(), book_loader,
                   IN.real_weekends(ds) if real else [])


# ---------------------------------------------------------------- one closure
def _closure(ctx: Context, cfg: RunConfig, book: IN.Book, mk: IN.Market, c: str, prices_r, resume_curves,
             post_curves, tickers_with_price, order_fn, dex=None, gg=True, extras=True):
    bands = {t: BD.bands_for(ctx.loco, c, t, book.prices[j], (dex or {}).get(t)) for j, t in enumerate(TICKERS)}
    lo = tuple(bands[t][("freeze", "normal")].lo for t in TICKERS)
    pr = {t: DP.make_pool(resume_curves[t], prices_r[j], cfg.scale) for j, t in enumerate(TICKERS)}
    po = {t: DP.make_pool(post_curves[t], prices_r[j], cfg.scale) for j, t in enumerate(TICKERS)}
    ci = EN.ClosureInputs(c, book.prices, prices_r, lo, pr, po, cfg.m)
    out = EN.replay_closure(book, mk, ci, order_fn, gg=gg)
    base = {"closure_id": c, "type": ctx.types.get(c, ""), "n_eligible": out["n_eligible"]}
    if extras:
        fb = {t: bands[t][("freeze", "normal")] for t in TICKERS}
        base.update(EN.m5(book, mk, prices_r, fb, fresh=cfg.band == "fresh", spcx_paused=cfg.spcx == "paused"))
        base.update(EN.coverage(bands, prices_r, tickers_with_price))
        base["dex_widened"] = sum(1 for t in TICKERS if bands[t][("freeze", "normal")].dex != "none")
        coll = [EN.coll_usd(sum(a[j] for a in book.amounts), book.prices[j]) for j in range(len(TICKERS))]
        g = [prices_r[j] / book.prices[j] - 1 for j in range(len(TICKERS))]
        base["gap_wavg"] = sum(x * y for x, y in zip(coll, g)) / sum(coll)
        base["gap_min"] = min(g)
        base["floor_above_resume"] = sum(1 for j, t in enumerate(TICKERS)
                                         if math.ceil(lo[j] * (20_000 - mk.tokens[j].max_bonus) / 10_000) > prices_r[j])
    rows = []
    for w, r in (out.get("worlds") or {}).items():
        rows.append({**base, "world": w, **{k: v for k, v in r.items() if k != "trace" and not (k == "crosses" and isinstance(v, list))}})
    if not rows:
        rows = [{**base, "world": w} for w in (("sq", "gg") if gg else ("sq",))]
    return rows


def _replay_rows(ctx: Context, cfg: RunConfig, seed: int | None = None, only: set | None = None, gg=True, extras=True):
    book = ctx.book(cfg.positions)
    mk = IN.market_for(book, ctx.reserves, 10**8 if cfg.usdc == "1e8" else None)
    resume = IN.summary_curves(DEPTH_CURVES[cfg.depth])
    post = ctx.post_open[1]
    rows = []
    for i, c in enumerate(ctx.closures):
        if only is not None and c not in only:
            continue
        g = ctx.gaps.get(c, {})
        pr = IN.resume_prices(book.prices, g)
        of = order_size if seed is None else order_random(seed, i)
        rows += _closure(ctx, cfg, book, mk, c, pr, resume, post, set(g), of, gg=gg, extras=extras)
    return rows


def _real_rows(ctx: Context, cfg: RunConfig):
    rows, notes = [], []
    missing = IN.check_real_depth([r.closure_id for r in ctx.real])
    if missing:
        raise IN.PinError(f"B7: missing depth points {missing}")
    for rw in ctx.real:
        book = ctx.book(rw.snapshot)
        mk = IN.market_for(book, ctx.reserves)
        pr = tuple(rw.p_resume[t] for t in TICKERS)
        for j, t in enumerate(TICKERS):
            if book.prices[j] != rw.pre_answer[t]:
                notes.append({"closure_id": rw.closure_id, "ticker": t, "snapshot_price": book.prices[j],
                              "pre_answer": rw.pre_answer[t]})
        r = _closure(ctx, cfg, book, mk, rw.closure_id, pr, IN.point_curves("pre_resume", rw.closure_id),
                     IN.point_curves("post_open", rw.closure_id), set(TICKERS), order_size, dex=rw.dex_freeze)
        for x in r:
            x["snapshot"], x["block"] = rw.snapshot, book.block
        rows += r
    return rows, notes


def execute(ctx: Context, cfg: RunConfig) -> tuple[pd.DataFrame, dict]:
    t0 = time.time()
    notes: dict = {}
    if cfg.kind == "real":
        rows, mism = _real_rows(ctx, cfg)
        notes["price_mismatches"] = mism
    elif cfg.order == "random":
        prim = _replay_rows(ctx, replace(cfg, order="size", seeds=()), gg=False, extras=False)
        active = {r["closure_id"] for r in prim if r.get("n_eligible")}
        rows = []
        for s in cfg.seeds:
            for r in _replay_rows(ctx, cfg, seed=s, only=active, gg=False, extras=False):
                r["seed"] = s
                rows.append(r)
        notes["active_closures"] = len(active)
    else:
        rows = _replay_rows(ctx, cfg)
    df = pd.DataFrame(rows, columns=None if rows else ["closure_id", "world"])
    for m in METRICS:
        if m not in df.columns:
            df[m] = 0.0
    lead = [c for c in ("seed", "closure_id", "type", "world", "snapshot", "block") if c in df.columns]
    df = df[lead + sorted(c for c in df.columns if c not in lead)]
    df = df.sort_values([c for c in ("seed", "closure_id", "world") if c in df.columns], kind="mergesort")
    notes["seconds"] = round(time.time() - t0, 1)
    return df.reset_index(drop=True), notes


# ---------------------------------------------------------------- aggregation
METRICS = ("m1_usd", "m2a_usd", "m2b_usd", "m3_usd", "m4_usd", "spcx_unmodelled_usd", "fee_usd", "surplus_usd")


def _stats(s: pd.Series, ids: pd.Series) -> dict:
    s = s.fillna(0.0)
    top = s.sort_values(ascending=False, kind="mergesort").head(10)
    return {"sum": float(s.sum()), "mean": float(s.mean()) if len(s) else 0.0,
            "min": float(s.min()) if len(s) else 0.0, "p5": float(np.percentile(s, 5)) if len(s) else 0.0,
            "p95": float(np.percentile(s, 95)) if len(s) else 0.0,
            "p99": float(np.percentile(s, 99)) if len(s) else 0.0, "max": float(s.max()) if len(s) else 0.0,
            "worst_closure": str(ids[s.idxmax()]) if len(s) and s.max() > 0 else None,
            "n_positive": int((s > 0).sum()), "worst10": [[str(ids[i]), float(v)] for i, v in top.items() if v > 0]}


def summarize(df: pd.DataFrame, cfg: RunConfig) -> dict:
    out: dict = {}
    if "seed" in df.columns:
        sq = df[df.world == "sq"]
        per = sq.groupby("seed")[[m for m in METRICS if m in sq.columns]].sum()
        out["sq_by_seed"] = {m: {"mean": float(per[m].mean()), "p5": float(np.percentile(per[m], 5)),
                                 "p95": float(np.percentile(per[m], 95))} for m in per.columns}
        return out
    for w in ("sq", "gg"):
        d = df[df.world == w].reset_index(drop=True)
        if d.empty:
            continue
        out[w] = {m: _stats(d[m], d.closure_id) for m in METRICS if m in d.columns}
        if w == "gg" and "crosses" in d.columns:
            cr = d.crosses.fillna(0)
            out[w]["cross"] = {
                "crosses": int(cr.sum()), "reserve_binds": int(d.reserve_binds.fillna(0).sum()),
                "reserve_bind_share": float(d.reserve_binds.fillna(0).sum() / cr.sum()) if cr.sum() else 0.0,
                "lot_cap_hits": int(d.lot_cap_hits.fillna(0).sum()), "bids": int(d.bids.fillna(0).sum()),
                "bid_merges": int(d.bid_merges.fillna(0).sum()), "bid_upward": int(d.bid_upward.fillna(0).sum()),
                "bid_coarsened": int(d.bid_coarsened.fillna(0).sum()),
                "ticks_below_reserve": int(d.ticks_below_reserve.fillna(0).sum()),
                "free_money_closures": int((d.free_money_max_excess.fillna(0) > 0).sum()),
                "sold_usd": float(d.cross_sold_usd.fillna(0).sum()), "supply_usd": float(d.cross_supply_usd.fillna(0).sum()),
                "raised_usd": float(d.cross_raised_usd.fillna(0).sum()),
                "a8": {k: float(d[k].fillna(0).sum()) for k in ("cross_cost_usd", "a8_actual_bonus_usd",
                       "a8_max_bonus_usd", "a8_actual_bonus_sold_usd", "a8_max_bonus_sold_usd")},
                "modes": _modes(d.modes)}
    one = df[df.world == "sq"].reset_index(drop=True) if "world" in df.columns else df
    if "m5_usd" in one.columns:
        out["m5"] = {k: _stats(one[k], one.closure_id) for k in ("m5_usd", "cap_at_risk_usd", "cap_sq_usd", "cap_gg_usd")}
        out["m5"]["stress_tokens_max"] = int(one.stress_tokens.max())
        n = one.cov_n.sum()
        out["m6"] = {c.removeprefix("cov_"): float(one[c].sum() / n) for c in one.columns
                     if c.startswith("cov_") and c != "cov_n"}
        out["m6"]["n_token_closures"] = int(n)
        out["floor_above_resume"] = int(one.floor_above_resume.sum())
        out["dex_widened"] = int(one.dex_widened.sum())
    if "floor_blocked_crosses" in df.columns and {"sq", "gg"} <= set(df.world):
        sq = df[df.world == "sq"].set_index("closure_id")
        gg = df[df.world == "gg"].set_index("closure_id")
        fb = gg.floor_blocked_crosses.reindex(sq.index).fillna(0)
        ids = fb.index[fb > 0]
        out["floor_blocked"] = {"crosses": int(fb.sum()), "closures": int(len(ids)),
                                "gg_minus_sq": {m: float((gg.loc[ids, m].fillna(0) - sq.loc[ids, m].fillna(0)).sum())
                                                for m in ("m2a_usd", "m2b_usd", "m3_usd", "m4_usd") if m in gg.columns}}
    out["n_closures"] = int(df.closure_id.nunique())
    out["closures_with_eligible"] = int((df[df.world == "sq"].n_eligible.fillna(0) > 0).sum())
    return out


def _modes(s: pd.Series) -> dict:
    c: dict = {}
    for v in s.dropna():
        for part in str(v).split(";"):
            if part:
                m = part.split(":")[1]
                c[m] = c.get(m, 0) + 1
    return dict(sorted(c.items()))


def _csv(df: pd.DataFrame) -> str:
    b = io.StringIO()
    df.to_csv(b, index=False, lineterminator="\n")
    return b.getvalue()


def run(configs: list[RunConfig] | None = None, ctx: Context | None = None, out=RESULTS, write: bool = True) -> dict:
    from gapguard.util import write_if_changed
    ctx = ctx or context()
    configs = configs or grid()
    summary = {"manifest_sha256": ctx.ds.manifest_sha256, "runs": {}}
    t0 = time.time()
    timing: dict = {}
    for cfg in configs:
        rid = run_id(cfg, ctx.ds.manifest_sha256)
        df, notes = execute(ctx, cfg)
        secs_run = notes.pop("seconds")
        timing[cfg.name] = secs_run
        s = summarize(df, cfg)
        summary["runs"][cfg.name] = {"run_id": rid, "config": cfg.canonical(), "notes": notes, "summary": s}
        if write:
            write_if_changed(out / "runs" / f"{rid}.csv", _csv(df))
        print(f"  {cfg.name:18s} {rid}  {secs_run:7.1f} s", flush=True)
    summary["loco_w_changed"] = {k: len(v) for k, v in ctx.loco.changed().items()}
    secs = round(time.time() - t0, 1)
    if write:
        summary_txt = json.dumps(summary, indent=1, sort_keys=True, default=_jd) + "\n"
        write_if_changed(out / "summary.json", summary_txt)
    return {"seconds": secs, "timing": timing, "runs": {k: v["run_id"] for k, v in summary["runs"].items()}, "summary": summary}


def _jd(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    raise TypeError(type(o))
