import math

import numpy as np
import pandas as pd
import pytest

from gapguard.model import fit as F


def test_beta_no_intercept_exact():
    r = np.array([0.01, -0.02, 0.03])
    assert math.isclose(F.beta_no_intercept(r, 0.7 * r), 0.7)


def test_ols_alpha_beta():
    r = np.array([0.0, 1.0, 2.0, 3.0])
    a, b = F.ols_alpha_beta(r, 0.5 + 2.0 * r)
    assert math.isclose(a, 0.5) and math.isclose(b, 2.0)


def gaps():
    rows = []
    for i, c in enumerate(["c1", "c2", "c3", "c4"]):
        rows.append(dict(ticker="A", closure_id=c, g=[0.01, -0.01, 0.02, -0.02][i]))
        rows.append(dict(ticker="B", closure_id=c, g=[0.03, -0.03, 0.05, -0.05][i]))
    return pd.DataFrame(rows)


def test_sigma_excludes_and_default():
    s = F.sigma(gaps())
    assert math.isclose(s["A"], np.std([0.01, -0.01, 0.02, -0.02], ddof=1)) and s["default"] == s["B"]
    s2 = F.sigma(gaps(), exclude={"c4"})
    assert math.isclose(s2["A"], np.std([0.01, -0.01, 0.02], ddof=1))


def test_fit_checkpoint_pooled_and_per_ticker():
    rng = np.random.default_rng(0)
    rows = []
    for c in range(60):
        for t, b in (("A", 1.0), ("B", 2.0)):
            r = rng.normal(0, 0.01)
            rows.append(dict(ticker=t, closure_id=f"c{c}", r=r, y=b * r))
    df = pd.DataFrame(rows)
    sig = {"A": 0.01, "B": 0.01, "default": 0.01}
    fp = F.fit_checkpoint(df, sig)
    assert isinstance(fp["beta"], float) and 1.0 < fp["beta"] < 2.0 and fp["n_pairs"] == 120 and fp["n_closures"] == 60
    ft = F.fit_checkpoint(df, sig, per_ticker=True)
    assert math.isclose(ft["beta"]["A"], 1.0) and math.isclose(ft["beta"]["B"], 2.0)
    assert ft["normal"]["q_lo"] == pytest.approx(0, abs=1e-12) and ft["beta_default"] == pytest.approx(fp["beta"])


def test_fallback_quantiles():
    fb = F.fit_fallback(gaps(), F.sigma(gaps()))
    assert fb["n"] == 8 and fb["normal"]["clamped"] and fb["normal"]["q_lo"] < 0 < fb["normal"]["q_hi"]
