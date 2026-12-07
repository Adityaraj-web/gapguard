import math

import numpy as np
import pandas as pd
import pytest

from gapguard.model import evaluate as E
from gapguard.model import fit as F
from gapguard.model.dataset import Dataset


def tiny_ds(n_cl=6):
    rng = np.random.default_rng(1)
    sig, gaps = [], []
    for i in range(n_cl):
        c = f"2026-01-{i + 1:02d}_2026-01-{i + 4:02d}"
        for t in ("A", "B"):
            g = float(rng.normal(0, 0.02))
            gaps.append(dict(ticker=t, closure_id=c, type="WEEKEND", g=g))
            if i >= 2:                                  # HIP-3 era: last n_cl-2 closures
                for k in F.CHECKPOINTS:
                    sig.append(dict(ticker=t, closure_id=c, type="WEEKEND", checkpoint=k, res="1h",
                                    r_k=g * 0.8 + float(rng.normal(0, 0.005)), g=g, j=np.nan))
    e = pd.DataFrame()
    return Dataset(signals=pd.DataFrame(sig), signals_gj=pd.DataFrame(sig), dropped={}, closures=e, gaps=pd.DataFrame(gaps), oracle_reopen=e, dex_weekend=e, manifest_sha256="x")


def test_loco_no_leak(monkeypatch):
    ds = tiny_ds()
    calls = []
    real_fc, real_sig = F.fit_checkpoint, F.sigma

    def spy_fc(df, sig, *a, **k):
        calls.append(("fc", frozenset(df.closure_id)))
        return real_fc(df, sig, *a, **k)

    def spy_sig(gaps, exclude=()):
        calls.append(("sig", frozenset(exclude), frozenset(gaps.closure_id)))
        return real_sig(gaps, exclude)
    monkeypatch.setattr(F, "fit_checkpoint", spy_fc)
    monkeypatch.setattr(F, "sigma", spy_sig)
    rows = E.loco_signal(ds, "resume")
    allc = set(ds.signals.closure_id)
    fcs = [c[1] for c in calls if c[0] == "fc"]
    sigs = [c for c in calls if c[0] == "sig"]
    assert len(fcs) == len(allc) and len(sigs) == len(allc)
    held = [next(iter(allc - s)) for s in fcs]
    assert all(len(allc - s) == 1 for s in fcs) and set(held) == allc
    assert [next(iter(s[1])) for s in sigs] == held                 # σ excludes the same held-out closure
    for c in allc:                                                   # rows of c were predicted by the fold without c
        assert (rows[rows.closure_id == c].n_train == len(ds.signals[(ds.signals.checkpoint == "resume") & (ds.signals.closure_id != c)])).all()


def test_fallback_folds_exclude():
    ds = tiny_ds()
    folds = E.fallback_folds(ds)
    c = sorted(folds)[0]
    assert folds[c]["fallback"]["n"] == len(ds.gaps) - 2 and folds[c]["fallback"]["n_closures"] == 5
    assert math.isclose(folds[c]["sigma"]["A"], F.sigma(ds.gaps, {c})["A"])


def test_metrics_hand():
    df = pd.DataFrame({"y": [0.0, -0.2, 0.3, 0.05], "lo": [-0.1] * 4, "hi": [0.1] * 4})
    m = E.metrics(df.y, df.lo, df.hi, 0.05)
    assert m["n"] == 4 and m["covered"] == 2 and m["coverage"] == 0.5 and m["miss_below"] == 1 and m["miss_above"] == 1
    assert math.isclose(m["width"], 0.2)
    assert math.isclose(m["winkler"], 0.2 + (2 / 0.05) * (0.1 + 0.2) / 4)


def test_solve_w_hand():
    z = np.array([0.0, 1.0, -1.0, 3.0, -4.0, 2.5, 0.5, -0.5, 0.1, 6.0])
    ql = np.full(10, -1.0)
    qh = np.full(10, 1.0)
    # w_i = 1,1,1,3,4,2.5,1,1,1,6 ; 93% of 10 -> 10th smallest -> 6 ; 80% -> 8th -> 3
    assert E.solve_w(z, ql, qh, 93) == 6.0
    assert E.solve_w(z, ql, qh, 80) == 3.0
    assert E.solve_w(np.zeros(5), ql[:5], qh[:5], 93) == 1.0
    assert E.solve_w(np.array([2.0, 0.0]), np.array([0.5, -1.0]), np.array([1.0, 1.0]), 50) == 1.0
    assert E.solve_w(np.array([-2.0, -2.0]), np.array([0.5, 0.5]), np.array([1.0, 1.0]), 50) == math.inf
