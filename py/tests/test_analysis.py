import math

import numpy as np

from gapguard.model import analysis as A


def test_dex_widen_ret_only_widens():
    assert A.dex_widen_ret(-0.02, 0.03, 0.0, 0.005) == (-0.02, 0.03)
    lo, hi = A.dex_widen_ret(-0.02, 0.03, -0.05, 0.005)
    assert math.isclose(lo, 0.95 * 0.995 - 1) and hi == 0.03
    lo, hi = A.dex_widen_ret(-0.02, 0.03, 0.06, 0.005)
    assert lo == -0.02 and math.isclose(hi, 1.06 * 1.005 - 1)
    assert A.dex_widen_ret(-0.02, 0.03, float("nan"), 0.005) == (-0.02, 0.03)


def test_impact():
    h, f = A.impact(np.array([-0.10]), 0.055)
    assert math.isclose(h[0], 0.10) and math.isclose(f[0], 1 - 0.9 * 0.945)


def test_stats():
    s = A.stats(np.arange(1, 101, dtype=float))
    assert s["n"] == 100 and s["mean"] == 50.5 and s["median"] == 50.5 and math.isclose(s["p95"], np.percentile(np.arange(1, 101), 95))


def test_corr_never_nan():
    from gapguard.model.analysis import corr
    assert corr([], []) is None and corr([1, 2], [1, 2]) is None and corr([1, 1, 1], [1, 2, 3]) is None
    assert abs(corr([1, 2, 3], [2, 4, 6]) - 1) < 1e-12
