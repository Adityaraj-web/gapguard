"""Report-only analyses (plan §Extra analyses, amendments A2/A3). Nothing here feeds an M3 decision or the params.

A  : the shipped (g-calibrated, out-of-fold) band against the oracle reopen jump j, with and without DEX widening.
A2 : product impact at `freeze` (borrow haircut, cross-floor distance), g-calibrated vs a j-calibrated LOCO band.
B  : DEX-centred band vs HIP-3 bands against j at `resume`, LOCO over the closures since launch.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from gapguard.model import conformal
from gapguard.model import evaluate as E
from gapguard.model import fit as F
from gapguard.model.band import MODES

DEX_PAD = 0.005
MAX_BONUS = 0.055


def dex_widen_ret(lo: float, hi: float, r_dex: float, pad: float) -> tuple[float, float]:
    """Return-space mirror of band.dex_widen (D = P·(1 + r_dex)); only widens."""
    if r_dex is None or not np.isfinite(r_dex):
        return lo, hi
    if r_dex < lo:
        return (1 + r_dex) * (1 - pad) - 1, hi
    if r_dex > hi:
        return lo, (1 + r_dex) * (1 + pad) - 1
    return lo, hi


def impact(lo_ret, max_bonus: float = MAX_BONUS):
    lo_ret = np.asarray(lo_ret, float)
    return 1 - (1 + lo_ret), 1 - (1 + lo_ret) * (1 - max_bonus)


def stats(x) -> dict:
    x = np.asarray(x, float)
    return {"n": int(len(x)), "mean": float(x.mean()), "median": float(np.median(x)), "p95": float(np.percentile(x, 95))}


def corr(x, y) -> float | None:
    """Pearson r, or None (JSON null) when fewer than 3 finite pairs or zero variance: never NaN."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    m = np.isfinite(x) & np.isfinite(y)
    if m.sum() < 3 or np.std(x[m]) == 0 or np.std(y[m]) == 0:
        return None
    return float(np.corrcoef(x[m], y[m])[0, 1])


def _j(ds, k: str) -> pd.DataFrame:
    s = ds.signals_gj[ds.signals_gj.checkpoint == k]
    return s[["ticker", "closure_id", "j"]]


def _dex(ds, k: str) -> pd.DataFrame:
    x = ds.dex_weekend[ds.dex_weekend.checkpoint == k]
    return x[["ticker", "closure_id", "r_dex"]]


def _est(rows: pd.DataFrame, m: str) -> bool:
    return int(rows.n_train.min()) >= conformal.min_n(MODES[m])


def against_j(rows: pd.DataFrame, ds, k: str) -> dict:
    d = rows.merge(_j(ds, k), on=["ticker", "closure_id"]).merge(_dex(ds, k), on=["ticker", "closure_id"], how="left")
    out = {"n": int(len(d)), "n_closures": int(d.closure_id.nunique())}
    rng = float(np.percentile(d.j, 97.5) - np.percentile(d.j, 2.5)) if len(d) else math.nan
    out["j_range_95"] = rng
    out["j_abs_mean"] = float(d.j.abs().mean())
    for m, a in MODES.items():
        base = E.metrics(d.j, d[f"{m}_lo"], d[f"{m}_hi"], a)
        wd = [dex_widen_ret(lo, hi, r, DEX_PAD) for lo, hi, r in zip(d[f"{m}_lo"], d[f"{m}_hi"], d.r_dex)]
        lo, hi = (np.array([v[i] for v in wd]) for i in (0, 1))
        dx = E.metrics(d.j, lo, hi, a)
        out[m] = {"no_dex": base, "with_dex": dx, "dex_widened": int(((lo != d[f"{m}_lo"]) | (hi != d[f"{m}_hi"])).sum()),
                  "g_coverage_same_rows": E.metrics(d.y, d[f"{m}_lo"], d[f"{m}_hi"], a)["coverage"],
                  "width_over_j_range": base["width"] / rng if rng else math.nan}
    return out


def impact_table(rows: pd.DataFrame, levels) -> dict:
    out = {}
    for m in levels:
        h, f = impact(rows[f"{m}_lo"])
        r = rows.assign(h=h, f=f)
        out[m] = {"pooled": {"haircut": stats(r.h), "floor_distance": stats(r.f)},
                  "per_ticker": {t: {"haircut": stats(d.h), "floor_distance": stats(d.f)} for t, d in sorted(r.groupby("ticker"))}}
    return out


def dex_pairs(ds, k: str) -> pd.DataFrame:
    s = ds.signals_gj[ds.signals_gj.checkpoint == k][["ticker", "closure_id", "type", "j"]]
    d = s.merge(_dex(ds, k), on=["ticker", "closure_id"])
    return pd.DataFrame({"ticker": d.ticker, "closure_id": d.closure_id, "type": d.type, "res": "dex",
                         "r": d.r_dex.astype(float), "y": d.j.astype(float)})


def band_vs_j(rows: pd.DataFrame) -> dict:
    out = {"n": int(len(rows)), "n_closures": int(rows.closure_id.nunique()), "n_train_min": int(rows.n_train.min())}
    for m, a in MODES.items():
        out[m] = {"estimable": _est(rows, m), "clamped_any": bool(rows[f"{m}_clamped"].any()),
                  **E.metrics(rows.y, rows[f"{m}_lo"], rows[f"{m}_hi"], a)}
    return out


def run_all(ds, R: dict) -> dict:
    A = {k: against_j(R["shipped"][k], ds, k) for k in F.CHECKPOINTS}

    # A2 at freeze: rows since launch (with j)
    k = "freeze"
    g_rows = R["shipped"][k].merge(_j(ds, k), on=["ticker", "closure_id"])
    j_rows = E.loco(F.pairs(ds.signals_gj, k, "j"), ds.gaps)
    A2 = {"max_bonus": MAX_BONUS, "checkpoint": k,
          "g_calibrated": {"n": int(len(g_rows)), **impact_table(g_rows, MODES)},
          "j_calibrated": {"n": int(len(j_rows)), "n_train_min": int(j_rows.n_train.min()),
                           "beta_mean": float(j_rows.beta.mean()),
                           "coverage_of_j": band_vs_j(j_rows), **impact_table(j_rows, ["normal"]),
                           "stress": "not estimable (training n < %d)" % conformal.min_n(MODES["stress"])}}

    # B at resume
    k = "resume"
    b1 = R["shipped"][k].merge(_j(ds, k), on=["ticker", "closure_id"]).drop(columns="y").rename(columns={"j": "y"})
    b2 = E.loco(F.pairs(ds.signals_gj, k, "j"), ds.gaps)
    dx = E.loco(dex_pairs(ds, k), ds.gaps, beta_fixed=1.0)
    rs = ds.signals_gj[ds.signals_gj.checkpoint == k]
    dxp = dex_pairs(ds, k)
    B = {"B1_hip3_g_calibrated": band_vs_j(b1.assign(n_train=R["shipped"][k].n_train.min())),
         "B2_hip3_j_calibrated": {**band_vs_j(b2), "beta_mean": float(b2.beta.mean())},
         "DEX_centred": band_vs_j(dx),
         "corr": {"r_resume_j": corr(rs.r_k, rs.j), "r_dex_resume_j": corr(dxp.r, dxp.y),
                  "g_j": corr(rs.g, rs.j), "n": int(len(rs))},
         "label": "Evidence for a possible later decision; D-011 unchanged (the DEX price only widens the band)."}
    return {"A": A, "A2": A2, "B": B, "dropped_nan": ds.dropped}
