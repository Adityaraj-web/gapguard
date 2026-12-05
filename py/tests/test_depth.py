import math

import pandas as pd
import pytest

from gapguard.data import depth as P


def test_grid_amounts_and_slippage_match_spike_formula():
    # spike S4: amt = int(size / ref * 10**dec); slippage = 1 - (out / (amt / 10**dec)) / ref
    ref, dec = 151.5755363693514, 8
    amts = P.grid_amounts(ref, [50_000, 250_000], dec)
    assert amts == [int(50_000 / ref * 10**8), int(250_000 / ref * 10**8)]
    assert P.slippage(248205.343825, amts[1] / 10**8, ref) == pytest.approx(0.007178624694146873, abs=1e-9)


def test_path_independence_helper():
    curve = {10_000: 9_990.0, 50_000: 49_900.0, 100_000: 99_500.0, 250_000: 245_000.0}
    x1, x2 = 100_000, 150_000
    inc = P.sequential_out(curve, [x1, x2])
    assert inc[0] == pytest.approx(P.out_at(curve, x1))
    assert inc[0] + inc[1] == pytest.approx(P.out_at(curve, x1 + x2))          # out(x1) + [out(x1+x2) - out(x1)]
    assert P.out_at(curve, 30_000) == pytest.approx(9_990 + (49_900 - 9_990) * 0.5)
    assert sum(P.sequential_out(curve, [10_000] * 5)) == pytest.approx(curve[50_000])


def test_classify_quote():
    assert P.classify_quote(o=None, quoter_ok=False)["note"] == "quoter_unavailable"
    assert math.isnan(P.classify_quote(o=None, quoter_ok=False)["out_raw"])
    r = P.classify_quote(o=None, quoter_ok=True)
    assert r["out_raw"] == 0 and r["note"] == "reverted"
    assert P.classify_quote(o=123, quoter_ok=True) == {"out_raw": 123, "note": ""}


def _df():
    rows = []
    for point, cid, ts, k in [("pre_resume", "A", "2026-11-01", 1.0), ("pre_resume", "B", "2026-11-08", 0.9),
                              ("wednesday", "", "2026-11-05", 0.95)]:
        for s in (100_000, 250_000):
            rows.append(dict(point=point, closure_id=cid, token="NVDAc", block_ts=ts, size_usd=s, out_usdc=s * k * (0.99 if s > 100_000 else 1)))
    return pd.DataFrame(rows)


def test_summary_latest_median_worst():
    s = P.summary(_df()).set_index(["token", "curve", "size_usd"])
    assert s.loc[("NVDAc", "latest_pre_resume", 250_000), "out_usdc"] == pytest.approx(250_000 * 0.9 * 0.99)
    assert s.loc[("NVDAc", "latest_pre_resume", 250_000), "block_ts"] == "2026-11-08"
    assert s.loc[("NVDAc", "median", 100_000), "out_usdc"] == pytest.approx(95_000)
    assert s.loc[("NVDAc", "worst_250k", 100_000), "out_usdc"] == pytest.approx(90_000)


def test_cu_estimate_and_stop():
    e = P.estimate_cu(n_points=34, n_tokens=7, calls_per_pair=56, header_reads=200, cached_fraction=0.0)
    assert e["requests"] == 34 * 7 * 56 + 200
    assert e["cu"] == 34 * 7 * 56 * 26 + 200 * 16
    P.check_budget(e, 2_000_000)
    with pytest.raises(RuntimeError):
        P.check_budget({"cu": 2_000_001, "requests": 1}, 2_000_000)


def test_wednesdays_since_launch_trading_days_only():
    from datetime import date, datetime, timezone
    hol = {"full_day": ["2026-11-04"], "early_close_1300_et": []}
    now = datetime(2026, 11, 11, 16, 59, tzinfo=timezone.utc)          # 11:59 ET Wed 11-11: not yet
    w = P.wednesdays(date(2026, 9, 25), now, hol)
    assert w[0] == date(2026, 9, 30) and date(2026, 11, 4) not in w and w[-1] == date(2026, 10, 28)
    assert P.wednesdays(date(2026, 9, 25), datetime(2026, 11, 11, 17, 0, tzinfo=timezone.utc), hol)[-1] == date(2026, 11, 11)
