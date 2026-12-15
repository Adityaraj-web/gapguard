"""F08 bands: leave one closure out (A1, Q8), D widening on the freeze band only (B6)."""
from __future__ import annotations

import pytest

from gapguard.model import band as B
from gapguard.replay import bands as BD
from gapguard.replay import synthetic as SY


@pytest.fixture(scope="module")
def ds():
    return SY.dataset()


def test_shipped_w_is_widen_on_all_rows(ds):
    lo = BD.build_loco(ds, cache=False)
    assert set(lo.per) == set(ds.gaps.closure_id)
    assert lo.shipped_w["fallback"] >= 1.0 and all(lo.shipped_w[k] >= 1.0 for k in BD.CHECKPOINTS)


def test_closure_is_excluded_from_its_own_calibration(ds):
    c = ds.closures.closure_id.iloc[-1]          # has signal rows (affects w) and gaps (affects σ, q)
    other = ds.closures.closure_id.iloc[0]
    base = BD.build_loco(ds, cache=False)
    ds2 = SY.dataset()
    m = ds2.gaps.closure_id == c
    ds2.gaps.loc[m, "g"] = ds2.gaps.loc[m, "g"] * 7 + 0.05        # an extreme closure
    s = ds2.signals.closure_id == c
    ds2.signals.loc[s, "g"] = ds2.signals.loc[s, "g"] * 7 + 0.05
    pert = BD.build_loco(ds2, cache=False)
    assert pert.per[c] == base.per[c]                              # c's band does not see c
    assert pert.per[other]["sigma"] != base.per[other]["sigma"]    # everyone else's does
    b1 = BD.bands_for(base, c, "TSLA", 350 * 10**8)
    b2 = BD.bands_for(pert, c, "TSLA", 350 * 10**8)
    assert b1 == b2


def test_params_shape_matches_band_compute(ds):
    lo = BD.build_loco(ds, cache=False)
    c = ds.closures.closure_id.iloc[3]
    pr = lo.params(c)
    for k in BD.CHECKPOINTS:
        b = B.compute(pr, P=100 * 10**8, ticker="AAPL", checkpoint=k, mode="normal")
        assert b.kind == "fallback" and b.reason == "use_signal_false"
        assert b.lo < 100 * 10**8 < b.hi
    assert pr["checkpoints"]["freeze"]["widen_w"] == lo.per[c]["w"]["freeze"]
    assert pr["fallback"]["widen_w"] == lo.per[c]["w_fb"]


def test_dex_widening_only_on_freeze_band(ds):
    lo = BD.build_loco(ds, cache=False)
    c = ds.closures.closure_id.iloc[3]
    P = 100 * 10**8
    plain = BD.bands_for(lo, c, "AAPL", P)
    D = plain[("freeze", "normal")].lo - 10**8                       # a DEX price below lo
    w = BD.bands_for(lo, c, "AAPL", P, D)
    assert w[("freeze", "normal")].dex == "lo" and w[("freeze", "normal")].lo < plain[("freeze", "normal")].lo
    assert w[("freeze", "normal")] == B.compute(lo.params(c), P=P, ticker="AAPL", checkpoint="freeze", mode="normal", D=D)
    assert w[("mid", "normal")] == plain[("mid", "normal")]
