import math
from datetime import datetime, timedelta, timezone

import pytest

from gapguard.model import band as B

UTC = timezone.utc


def params(**kw):
    p = {
        "checkpoints": {
            "freeze": {"use_signal": True, "beta": 0.5, "widen_w": 1.0, "normal": {"q_lo": -2.0, "q_hi": 2.0}, "stress": {"q_lo": -3.0, "q_hi": 3.0}},
            "resume": {"use_signal": True, "beta": 0.9, "widen_w": 1.0, "normal": {"q_lo": -2.1, "q_hi": 2.0}, "stress": {"q_lo": -3.5, "q_hi": 3.2}},
            "late": {"use_signal": False, "beta": 0.8, "widen_w": 1.25, "normal": {"q_lo": -2.0, "q_hi": 2.0}, "stress": {"q_lo": -3.0, "q_hi": 3.0}},
        },
        "sigma": {"AAPL": 0.013904, "NVDA": 0.023538, "TINY": 0.001, "default": 0.025306},
        "fallback": {"widen_w": 1.1, "normal": {"q_lo": -3.4, "q_hi": 3.1}, "stress": {"q_lo": -5.0, "q_hi": 4.5}},
        "dex_pad": 0.005, "min_width": 0.01, "max_signal_age_min": 90, "price_decimals": 8,
    }
    p.update(kw)
    return p


def test_band_returns_and_min_width():
    lo, hi, cl = B.band_returns(0.9, -0.004, 0.013904, -2.1, 2.0, 1.0, 0.01)
    assert (lo, hi, cl) == (0.9 * -0.004 + 0.013904 * -2.1, 0.9 * -0.004 + 0.013904 * 2.0, False)
    lo, hi, cl = B.band_returns(0.5, 0.01, 0.001, -2.0, 2.0, 1.0, 0.01)
    assert cl and math.isclose(hi - lo, 0.01) and math.isclose((lo + hi) / 2, 0.005)


def test_widen_w_multiplies_quantiles():
    lo, hi, _ = B.band_returns(0.0, 0.0, 0.01, -2.0, 3.0, 1.5, 0.0)
    assert math.isclose(lo, -0.03) and math.isclose(hi, 0.045)


def test_rounding_direction():
    assert B.to_prices(100, -0.0049, 0.0049) == (99, 101)          # 99.51 -> 99 ; 100.49 -> 101
    assert B.to_prices(100_000_000, 0.0, 0.0) == (100_000_000, 100_000_000)


def test_dex_only_widens():
    assert B.dex_widen(100, 200, None, 0.005) == (100, 200, "none")
    assert B.dex_widen(100, 200, 150, 0.005) == (100, 200, "none")
    assert B.dex_widen(100, 200, 90, 0.005) == (math.floor(90 * 0.995), 200, "lo")
    assert B.dex_widen(100, 200, 300, 0.005) == (100, math.ceil(300 * 1.005), "hi")
    for D in (1, 50, 99, 100, 150, 200, 201, 10_000):
        lo, hi, _ = B.dex_widen(100, 200, D, 0.005)
        assert lo <= 100 and hi >= 200


def test_compute_signal_matches_plan_sample():
    b = B.compute(params(), P=34151300000, ticker="AAPL", checkpoint="resume", mode="normal", r=-0.004, signal_age_min=3)
    assert (b.lo, b.hi, b.kind, b.reason, b.dex) == (33031192002, 34978034671, "signal", "ok", "none")


def test_compute_fallback_and_dex_hi():
    p = params(fallback={"widen_w": 1.0, "normal": {"q_lo": -3.4, "q_hi": 3.1}, "stress": {"q_lo": -5.0, "q_hi": 4.5}})
    b = B.compute(p, P=18120000000, ticker="NVDA", checkpoint="resume", mode="normal")
    assert (b.lo, b.hi, b.kind, b.reason) == (16669870896, 19442176536, "fallback", "no_signal")
    b = B.compute(params(), P=18120000000, ticker="NVDA", checkpoint="resume", mode="normal", r=0.012, signal_age_min=10, D=19400000000)
    assert (b.lo, b.hi, b.dex) == (17420028024, 19497000000, "hi")


def test_stale_rule_and_use_signal_false():
    p = params()
    kw = dict(P=10**10, ticker="AAPL", checkpoint="freeze", mode="normal", r=0.01)
    assert B.compute(p, signal_age_min=90, **kw).kind == "signal"
    b = B.compute(p, signal_age_min=91, **kw)
    assert (b.kind, b.reason) == ("fallback", "stale")
    assert B.compute(p, signal_age_min=None, **kw).reason == "stale"
    b = B.compute(p, P=10**10, ticker="AAPL", checkpoint="late", mode="normal", r=0.01, signal_age_min=1)
    assert (b.kind, b.reason) == ("fallback", "use_signal_false")
    # use_signal_false applies the checkpoint's widen_w to the fallback quantiles
    s = p["sigma"]["AAPL"]
    assert b.lo_ret == s * -3.4 * 1.25 and b.hi_ret == s * 3.1 * 1.25


def test_fallback_uses_fallback_widen_w():
    p = params()
    b = B.compute(p, P=10**10, ticker="AAPL", checkpoint="freeze", mode="stress")
    s = p["sigma"]["AAPL"]
    assert b.lo_ret == s * -5.0 * 1.1 and b.hi_ret == s * 4.5 * 1.1


def test_unknown_ticker_default_sigma_and_fallback_lo():
    p = params()
    b = B.compute(p, P=10**10, ticker="ZZZ", checkpoint="freeze", mode="normal", r=0.0, signal_age_min=0)
    s = 0.025306
    assert b.hi_ret == 0.0 + s * 2.0
    assert b.fallbackLo == math.floor(10**10 * (1 + s * -5.0 * 1.1))


def test_fallback_lo_independent_of_inputs():
    p = params()
    a = B.compute(p, P=10**10, ticker="AAPL", checkpoint="freeze", mode="normal", r=0.05, signal_age_min=1, D=1)
    b = B.compute(p, P=10**10, ticker="AAPL", checkpoint="resume", mode="stress")
    assert a.fallbackLo == b.fallbackLo


def test_min_width_flag_in_compute():
    b = B.compute(params(), P=10**10, ticker="TINY", checkpoint="freeze", mode="normal", r=0.0, signal_age_min=0)
    assert b.min_width_clamped and b.hi_ret - b.lo_ret == pytest.approx(0.01)


def test_per_ticker_beta():
    p = params()
    p["checkpoints"]["freeze"]["beta"] = {"AAPL": 2.0}
    p["checkpoints"]["freeze"]["beta_default"] = 0.5
    a = B.compute(p, P=10**10, ticker="AAPL", checkpoint="freeze", mode="normal", r=0.01, signal_age_min=0)
    n = B.compute(p, P=10**10, ticker="NVDA", checkpoint="freeze", mode="normal", r=0.01, signal_age_min=0)
    assert a.lo_ret == 2.0 * 0.01 + 0.013904 * -2.0 and n.lo_ret == 0.5 * 0.01 + 0.023538 * -2.0


# ---- checkpoint selection ----
from gapguard.data.closures import checkpoints as ckpts  # noqa: E402
from spike.timeutil import Closure  # noqa: E402
from datetime import date  # noqa: E402


def _sel(c, tau):
    kept, _ = ckpts(c)
    from spike.timeutil import expected_freeze
    f, r = expected_freeze(c)
    return B.select_checkpoint(kept, f, r, tau)


WKD = Closure(date(2026, 12, 4), date(2026, 12, 7))      # Fri -> Mon, EST
MID = Closure(date(2026, 11, 25), date(2026, 11, 27))    # Thanksgiving MIDWEEK: no `mid`
DST = Closure(date(2026, 10, 30), date(2026, 11, 2))     # DST ends Sun 2026-11-01


def test_select_boundaries_weekend():
    kept, _ = ckpts(WKD)
    f = kept["freeze"]
    assert _sel(WKD, f - timedelta(seconds=1)) is None
    assert _sel(WKD, f) == "freeze"
    assert _sel(WKD, kept["mid"] - timedelta(seconds=1)) == "freeze"
    assert _sel(WKD, kept["mid"]) == "mid"
    assert _sel(WKD, kept["late"]) == "late"
    assert _sel(WKD, kept["resume"]) == "resume"
    assert _sel(WKD, kept["resume"] + timedelta(seconds=59)) == "resume"
    assert _sel(WKD, kept["resume"] + timedelta(seconds=60)) is None       # 20:00 ET oracle resume


def test_select_midweek_dropped_mid():
    kept, dropped = ckpts(MID)
    assert dropped == ["mid"]
    t = datetime(2026, 11, 26, 13, 0, tzinfo=UTC)      # Wed 08:00 ET, between freeze and late (mid would be 20:00 = resume)
    assert _sel(MID, t) == "freeze"
    assert _sel(MID, kept["late"]) == "late"


def test_select_dst_weekend():
    kept, _ = ckpts(DST)
    assert kept["freeze"] == datetime(2026, 10, 31, 0, 0, tzinfo=UTC)       # 20:00 EDT
    assert kept["resume"] == datetime(2026, 11, 2, 0, 59, tzinfo=UTC)       # 19:59 EST
    assert _sel(DST, datetime(2026, 11, 2, 0, 59, 59, tzinfo=UTC)) == "resume"
    assert _sel(DST, datetime(2026, 11, 2, 1, 0, tzinfo=UTC)) is None
