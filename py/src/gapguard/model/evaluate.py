"""M2 leave-one-closure-out evaluation and M3 pre-registered decisions (docs/specs/F03-plan.md).

No look-ahead: every band evaluated on closure c comes from β, σ_t and quantiles fitted without c.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from gapguard.model import band as B
from gapguard.model import conformal
from gapguard.model import fit as F
from gapguard.model.band import MODES

COV_PCT = 93                 # rule 1/2: LOCO normal coverage >= 93 %
NARROW = 0.90                # rule 1: mean width <= 0.90 x fallback
RULE4 = 0.95                 # rule 4: IS_ticker < 0.95 x IS_pooled  (improvement > 5 %)
MIN_WIDTH = 0.01
JOINT_DROP = {"min_tickers": 4, "g_max": -0.05}


# ---------------- metrics ----------------
def metrics(y, lo, hi, a: float) -> dict:
    y, lo, hi = (np.asarray(v, float) for v in (y, lo, hi))
    below, above = y < lo, y > hi
    cov = ~(below | above)
    n = len(y)
    wk = (hi - lo) + (2 / a) * (lo - y) * below + (2 / a) * (y - hi) * above
    return {"n": n, "covered": int(cov.sum()), "coverage": float(cov.mean()) if n else math.nan,
            "miss_below": int(below.sum()), "miss_above": int(above.sum()),
            "width": float((hi - lo).mean()) if n else math.nan, "winkler": float(wk.mean()) if n else math.nan}


def coverage_ok(covered: int, n: int, pct: int = COV_PCT) -> bool:
    return covered * 100 >= pct * n


def solve_w(z, q_lo, q_hi, pct: int = COV_PCT) -> float:
    """Smallest w >= 1 with share(w·q_lo <= z <= w·q_hi) >= pct %, in standardised space (exact, no grid)."""
    z, q_lo, q_hi = (np.asarray(v, float) for v in (z, q_lo, q_hi))
    wi = np.ones(len(z))
    hi, lo = z > q_hi, z < q_lo
    wi[hi] = np.where(q_hi[hi] > 0, z[hi] / np.where(q_hi[hi] > 0, q_hi[hi], 1), math.inf)
    wi[lo] = np.where(q_lo[lo] < 0, z[lo] / np.where(q_lo[lo] < 0, q_lo[lo], -1), math.inf)
    m = -(-pct * len(z) // 100)
    return max(1.0, float(np.sort(wi)[m - 1]))


# ---------------- prediction ----------------
def predict(test: pd.DataFrame, fp: dict, sig: dict, w: float = 1.0, fallback: bool = False) -> pd.DataFrame:
    """Bands for held-out rows from one fold's fit (fp: fit_checkpoint or fit_fallback output)."""
    rows = []
    for t in test.itertuples(index=False):
        s = sig.get(t.ticker, sig["default"])
        beta = 0.0 if fallback else B.beta_of(fp, t.ticker)
        r = 0.0 if fallback else t.r
        row = dict(closure_id=t.closure_id, ticker=t.ticker, type=t.type, res=getattr(t, "res", ""), r=t.r, y=t.y,
                   beta=beta, centre=beta * r, sigma=s, w=w)
        for m in MODES:
            q = fp[m]
            lo, hi, mw = B.band_returns(beta, r, s, q["q_lo"], q["q_hi"], w, MIN_WIDTH)
            row.update({f"{m}_q_lo": q["q_lo"], f"{m}_q_hi": q["q_hi"], f"{m}_clamped": q["clamped"],
                        f"{m}_lo": lo, f"{m}_hi": hi, f"{m}_mw": mw})
        row["z"] = (t.y - row["centre"]) / s
        rows.append(row)
    return pd.DataFrame(rows)


def loco(pairs: pd.DataFrame, gaps: pd.DataFrame, per_ticker: bool = False, beta_fixed: float | None = None) -> pd.DataFrame:
    out = []
    for c in sorted(pairs.closure_id.unique()):
        tr, te = pairs[pairs.closure_id != c], pairs[pairs.closure_id == c]
        sig = F.sigma(gaps, {c})
        fp = F.fit_checkpoint(tr, sig, per_ticker, beta_fixed)
        p = predict(te, fp, sig)
        p["n_train"] = len(tr)
        out.append(p)
    return pd.concat(out, ignore_index=True)


def loco_signal(ds, k: str, per_ticker: bool = False, target: str = "g") -> pd.DataFrame:
    p = loco(F.pairs(ds.signals, k, target), ds.gaps, per_ticker)
    p.insert(0, "checkpoint", k)
    return p


def fallback_folds(ds) -> dict:
    out = {}
    for c in sorted(ds.gaps.closure_id.unique()):
        sig = F.sigma(ds.gaps, {c})
        out[c] = {"sigma": sig, "fallback": F.fit_fallback(ds.gaps, sig, {c})}
    return out


def loco_fallback(pairs: pd.DataFrame, folds: dict) -> pd.DataFrame:
    out = []
    for c, te in pairs.groupby("closure_id", sort=True):
        f = folds[c]
        p = predict(te, f["fallback"], f["sigma"], fallback=True)
        p["n_train"] = f["fallback"]["n"]
        out.append(p)
    return pd.concat(out, ignore_index=True)


def gap_pairs(gaps: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({"ticker": gaps.ticker, "closure_id": gaps.closure_id, "type": gaps.type, "res": "",
                         "r": 0.0, "y": gaps.g.astype(float)})


def rewiden(rows: pd.DataFrame, w: float) -> pd.DataFrame:
    """Same held-out rows with quantiles multiplied by w (band.band_returns, same op order as compute)."""
    r = rows.copy()
    r["w"] = w
    for m in MODES:
        b = [B.band_returns(be, x, s, ql, qh, w, MIN_WIDTH) for be, x, s, ql, qh in
             zip(r.beta, np.where(r.beta == 0, 0.0, r.r), r.sigma, r[f"{m}_q_lo"], r[f"{m}_q_hi"])]
        r[f"{m}_lo"], r[f"{m}_hi"], r[f"{m}_mw"] = zip(*b) if b else ([], [], [])
    return r


def widen(rows: pd.DataFrame) -> tuple[float, pd.DataFrame]:
    """Rule 2: exact w from standardised residuals, then verified (and nudged up by ulps if needed) in return space."""
    w = solve_w(rows.z, rows.normal_q_lo, rows.normal_q_hi)
    if not math.isfinite(w):
        return w, rows
    r = rewiden(rows, w) if w > 1.0 else rows
    while not coverage_ok(metrics(r.y, r.normal_lo, r.normal_hi, MODES["normal"])["covered"], len(r)):
        w = float(np.nextafter(w, math.inf))
        r = rewiden(rows, w)
    return w, r


# ---------------- rules ----------------
def rule1(c: dict) -> dict:
    nmin = conformal.min_n(MODES["normal"])
    if c["n_train_min"] < nmin:
        ok, why = False, f"n<{nmin}"
    elif not coverage_ok(c["covered"], c["n"]):
        ok, why = False, "coverage<93%"
    elif not c["width_signal"] <= NARROW * c["width_fallback"]:
        ok, why = False, "width not >=10% narrower than fallback"
    else:
        ok, why = True, "ok"
    return {**c, "use_signal": ok, "reason": why}


def rule4(is_pooled: float, is_ticker: float) -> dict:
    return {"is_pooled": is_pooled, "is_ticker": is_ticker, "improvement": 1 - is_ticker / is_pooled,
            "per_ticker": bool(is_ticker < RULE4 * is_pooled)}


# ---------------- summaries ----------------
def summarize(rows: pd.DataFrame, band: str, checkpoint: str, group: str = "all") -> list[dict]:
    out = []
    for m, a in MODES.items():
        out.append({"band": band, "checkpoint": checkpoint, "group": group, "level": m,
                    **metrics(rows.y, rows[f"{m}_lo"], rows[f"{m}_hi"], a)})
    return out


def joint_drop_ids(gaps: pd.DataFrame) -> list[str]:
    d = gaps[gaps.g <= JOINT_DROP["g_max"]].groupby("closure_id").size()
    return sorted(d[d >= JOINT_DROP["min_tickers"]].index)


def run_all(ds) -> dict:
    K = F.CHECKPOINTS
    sig_p = {k: loco_signal(ds, k) for k in K}
    sig_t = {k: loco_signal(ds, k, per_ticker=True) for k in K}
    folds = fallback_folds(ds)
    fb_p = {k: loco_fallback(F.pairs(ds.signals, k), folds) for k in K}
    for k in K:
        fb_p[k].insert(0, "checkpoint", k)
    fb_all = loco_fallback(gap_pairs(ds.gaps), folds)
    fb_all.insert(0, "checkpoint", "all")

    # rule 4 first: chooses the centre model
    a = MODES["normal"]
    allp, allt = pd.concat(sig_p.values()), pd.concat(sig_t.values())
    r4 = rule4(metrics(allp.y, allp.normal_lo, allp.normal_hi, a)["winkler"],
               metrics(allt.y, allt.normal_lo, allt.normal_hi, a)["winkler"])
    r4["per_checkpoint"] = {k: {"is_pooled": metrics(sig_p[k].y, sig_p[k].normal_lo, sig_p[k].normal_hi, a)["winkler"],
                                "is_ticker": metrics(sig_t[k].y, sig_t[k].normal_lo, sig_t[k].normal_hi, a)["winkler"]} for k in K}
    sig = sig_t if r4["per_ticker"] else sig_p

    # rules 1-2 per checkpoint
    dec, shipped = {}, {}
    for k in K:
        ms = metrics(sig[k].y, sig[k].normal_lo, sig[k].normal_hi, a)
        mf = metrics(fb_p[k].y, fb_p[k].normal_lo, fb_p[k].normal_hi, a)
        r1 = rule1({"covered": ms["covered"], "n": ms["n"], "coverage": ms["coverage"], "width_signal": ms["width"],
                    "width_fallback": mf["width"], "n_train_min": int(sig[k].n_train.min())})
        base = sig[k] if r1["use_signal"] else fb_p[k]
        w, rows = widen(base)
        rows = rows.copy()
        rows["checkpoint"] = k
        shipped[k] = rows
        dec[k] = {"rule1": r1, "use_signal": r1["use_signal"], "widen_w": w,
                  "shipped_coverage_before_w": metrics(base.y, base.normal_lo, base.normal_hi, a)["coverage"],
                  "shipped_coverage_after_w": metrics(rows.y, rows.normal_lo, rows.normal_hi, a)["coverage"],
                  "stress_coverage_after_w": metrics(rows.y, rows.stress_lo, rows.stress_hi, MODES["stress"])["coverage"]}
    w_fb, fb_all_w = widen(fb_all)
    fb_dec = {"widen_w": w_fb, "coverage_before_w": metrics(fb_all.y, fb_all.normal_lo, fb_all.normal_hi, a)["coverage"],
              "coverage_after_w": metrics(fb_all_w.y, fb_all_w.normal_lo, fb_all_w.normal_hi, a)["coverage"]}

    # metrics table
    mt = []
    for k in K:
        mt += summarize(sig_p[k], "signal", k) + summarize(sig_t[k], "signal_per_ticker", k)
        mt += summarize(fb_p[k], "fallback_same_pairs", k) + summarize(shipped[k], "shipped", k)
        for col in ("type", "res"):
            for g, d in sig[k].groupby(col):
                mt += summarize(d, "signal", k, f"{col}={g}")
    for name, d in (("signal", pd.concat(sig_p.values())), ("signal_per_ticker", allt),
                    ("fallback_same_pairs", pd.concat(fb_p.values())), ("shipped", pd.concat(shipped.values()))):
        mt += summarize(d, name, "pooled")
    mt += summarize(fb_all, "fallback_all", "all") + summarize(fb_all_w, "fallback_all_widened", "all")
    jd = joint_drop_ids(ds.gaps)
    mt += summarize(fb_all_w[fb_all_w.closure_id.isin(jd)], "fallback_all_widened", "all", "joint_drop")
    for t, d in fb_all.groupby("type"):
        mt += summarize(d, "fallback_all", "all", f"type={t}")
    sig_jd = sum(int(d.closure_id.isin(jd).sum()) for d in sig.values())

    return {"sig": sig, "sig_p": sig_p, "sig_t": sig_t, "fb_p": fb_p, "fb_all": fb_all_w, "shipped": shipped,
            "metrics": pd.DataFrame(mt), "folds": folds,
            "decisions": {"rule4": r4, "checkpoints": dec, "fallback": fb_dec, "joint_drop_closures": jd,
                          "joint_drop_signal_pairs": sig_jd,
                          "thresholds": {"cov_pct": COV_PCT, "narrow": NARROW, "rule4_ratio": RULE4, "min_width": MIN_WIDTH,
                                         "min_n_normal": conformal.min_n(MODES["normal"]),
                                         "min_n_stress": conformal.min_n(MODES["stress"])}}}


def _csv(df: pd.DataFrame) -> str:
    import io
    b = io.StringIO()
    df.to_csv(b, index=False, lineterminator="\n")
    return b.getvalue()


def run() -> dict:
    """`gg model eval`: LOCO + M3 decisions + analyses -> results/f03/{metrics.csv, loco_pairs.csv, decisions.json, analysis.json}."""
    from gapguard import paths
    from gapguard.model import analysis, dataset
    from gapguard.util import write_if_changed
    ds = dataset.load()
    R = run_all(ds)
    dec = {"data_manifest_sha256": ds.manifest_sha256, **R["decisions"]}
    keep = ["band", "checkpoint", "closure_id", "ticker", "type", "res", "r", "y", "beta", "centre", "sigma", "w", "n_train", "z",
            "normal_q_lo", "normal_q_hi", "normal_lo", "normal_hi", "stress_q_lo", "stress_q_hi", "stress_lo", "stress_hi"]
    parts = []
    for name, d in (("signal", R["sig_p"]), ("signal_per_ticker", R["sig_t"]), ("fallback_same_pairs", R["fb_p"]),
                    ("shipped", R["shipped"])):
        for k in F.CHECKPOINTS:
            parts.append(d[k].assign(band=name, checkpoint=k)[keep])
    lp = pd.concat(parts, ignore_index=True)
    an = analysis.run_all(ds, R)
    out = paths.RESULTS
    ch = [n for n, t in (("metrics.csv", _csv(R["metrics"])), ("loco_pairs.csv", _csv(lp)),
                         ("fallback_all.csv", _csv(R["fb_all"][[c for c in keep if c in R["fb_all"].columns and c != "band"]])),
                         ("decisions.json", F.dumps(dec)), ("analysis.json", F.dumps({"data_manifest_sha256": ds.manifest_sha256, **an})))
          if write_if_changed(out / n, t)]
    from spike.snapshot import git_commit
    from gapguard.model import runs
    if runs.append_if_changed(runs.RUNS, runs.entry(ds.manifest_sha256, git_commit(), dec)):
        ch.append(runs.RUNS.name)
    return {"changed": ch, "rule4_per_ticker": dec["rule4"]["per_ticker"],
            "use_signal": {k: v["use_signal"] for k, v in dec["checkpoints"].items()},
            "widen_w": {k: v["widen_w"] for k, v in dec["checkpoints"].items()}, "fallback_w": dec["fallback"]["widen_w"]}
