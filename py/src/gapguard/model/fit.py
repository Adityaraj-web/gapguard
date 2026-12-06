"""M1: pooled β_k (OLS, no intercept), σ_t from all-closure gaps, conformal quantiles of standardised residuals."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from gapguard.model import conformal
from gapguard.model.band import MODES

CHECKPOINTS = ("freeze", "mid", "late", "resume")


def beta_no_intercept(r, y) -> float:
    r, y = np.asarray(r, float), np.asarray(y, float)
    return float((r * y).sum() / (r * r).sum())


def ols_alpha_beta(r, y) -> tuple[float, float]:
    r, y = np.asarray(r, float), np.asarray(y, float)
    X = np.column_stack([np.ones_like(r), r])
    a, b = np.linalg.lstsq(X, y, rcond=None)[0]
    return float(a), float(b)


def sigma(gaps: pd.DataFrame, exclude=()) -> dict:
    g = gaps[~gaps.closure_id.isin(set(exclude))] if len(exclude) else gaps
    s = {t: float(v) for t, v in g.groupby("ticker").g.std(ddof=1).sort_index().items()}
    s["default"] = max(s.values())
    return s


def sig_vec(tickers, sig: dict) -> np.ndarray:
    return np.array([sig.get(t, sig["default"]) for t in tickers], float)


def levels(z) -> dict:
    out = {}
    for m, a in MODES.items():
        lo, hi, cl = conformal.quantiles(z, a)
        out[m] = {"q_lo": float(lo), "q_hi": float(hi), "clamped": bool(cl)}
    return out


def centre(df: pd.DataFrame, beta) -> np.ndarray:
    if isinstance(beta, dict):
        b = np.array([beta[t] for t in df.ticker], float)
        return b * df.r.to_numpy(float)
    return beta * df.r.to_numpy(float)


def fit_checkpoint(df: pd.DataFrame, sig: dict, per_ticker: bool = False, beta_fixed: float | None = None) -> dict:
    """df: ticker, closure_id, r, y. Returns β (pooled float, or {ticker: β} + beta_default), α (reference), n, quantiles."""
    pooled = beta_no_intercept(df.r, df.y) if beta_fixed is None else float(beta_fixed)
    if per_ticker:
        beta = {t: beta_no_intercept(d.r, d.y) for t, d in sorted(df.groupby("ticker"))}
    else:
        beta = pooled
    z = (df.y.to_numpy(float) - centre(df, beta)) / sig_vec(df.ticker, sig)
    out = {"beta": beta, "alpha_ref": ols_alpha_beta(df.r, df.y)[0], "n_pairs": int(len(df)),
           "n_closures": int(df.closure_id.nunique()), **levels(z)}
    if per_ticker:
        out["beta_default"] = pooled
    return out


def fit_fallback(gaps: pd.DataFrame, sig: dict, exclude=()) -> dict:
    g = gaps[~gaps.closure_id.isin(set(exclude))] if len(exclude) else gaps
    z = g.g.to_numpy(float) / sig_vec(g.ticker, sig)
    return {"n": int(len(g)), "n_closures": int(g.closure_id.nunique()), **levels(z)}


def pairs(signals: pd.DataFrame, k: str, target: str = "g") -> pd.DataFrame:
    d = signals[(signals.checkpoint == k) & signals.r_k.notna() & signals[target].notna()]
    return pd.DataFrame({"ticker": d.ticker.to_numpy(), "closure_id": d.closure_id.to_numpy(), "type": d.type.to_numpy(),
                         "res": d.res.to_numpy(), "r": d.r_k.to_numpy(float), "y": d[target].to_numpy(float)})


def fit(ds, exclude=frozenset(), per_ticker: bool = False) -> dict:
    sig = sigma(ds.gaps, exclude)
    cps = {}
    for k in CHECKPOINTS:
        p = pairs(ds.signals, k)
        p = p[~p.closure_id.isin(exclude)]
        cps[k] = fit_checkpoint(p, sig, per_ticker)
    return {"sigma": sig, "checkpoints": cps, "fallback": fit_fallback(ds.gaps, sig, exclude)}


def dumps(obj) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, allow_nan=False) + "\n"


def run() -> dict:
    """`gg model fit`: full-sample fit -> results/f03/fit.json."""
    from gapguard import paths
    from gapguard.model import dataset
    from gapguard.util import write_if_changed
    ds = dataset.load()
    res = fit(ds)
    res["data_manifest_sha256"] = ds.manifest_sha256
    res["per_ticker"] = {k: v["beta"] for k, v in fit(ds, per_ticker=True)["checkpoints"].items()}
    ch = write_if_changed(paths.RESULTS / "fit.json", dumps(res))
    return {"changed": ch, "beta": {k: round(v["beta"], 4) for k, v in res["checkpoints"].items()},
            "alpha_ref": {k: round(v["alpha_ref"], 5) for k, v in res["checkpoints"].items()},
            "n_pairs": {k: v["n_pairs"] for k, v in res["checkpoints"].items()}, "fallback_n": res["fallback"]["n"]}
