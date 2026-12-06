import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from gapguard.data import signals as S
from spike.timeutil import Closure

UTC = timezone.utc
FIX = Path(__file__).parent / "fixtures"
H = 3_600_000


def cand(t_ms, c):
    return {"t": t_ms, "c": str(c)}


T = int(datetime(2026, 11, 22, 17, 0, tzinfo=UTC).timestamp() * 1000)   # target
TGT = datetime.fromtimestamp(T / 1000, UTC)


def test_prefers_5m_then_1h_then_4h():
    by = {"5m": [cand(T - 300_000, 5.0)], "1h": [cand(T - H, 1.0)], "4h": [cand(T - 4 * H, 4.0)]}
    r = S.select_ref(by, TGT, S.PREFER)
    assert (r.price, r.resolution, r.error_s) == (5.0, "5m", 0)
    del by["5m"]
    assert S.select_ref(by, TGT, S.PREFER).resolution == "1h"
    del by["1h"]
    assert S.select_ref(by, TGT, S.PREFER).resolution == "4h"


def test_stale_5m_falls_through_and_error_recorded():
    by = {"5m": [cand(T - 3 * 300_000, 5.0)], "1h": [cand(T - H - 600_000, 1.0)]}   # 5m closed 10 min early
    r = S.select_ref(by, TGT, S.PREFER)
    assert r.resolution == "1h" and r.error_s == 600


def test_only_completed_candles():
    by = {"1h": [cand(T - H, 1.0), cand(T - 1_800_000, 9.0)]}   # second closes 30 min after target
    assert S.select_ref(by, TGT, S.PREFER).price == 1.0


def test_r_k():
    assert S.r_k(101.0, 100.0) == pytest.approx(0.01)


def test_rows_for_closure_checkpoints_and_r():
    c = Closure.from_id("2026-11-25_2026-11-27")
    base = int(datetime(2026, 11, 25, 12, 0, tzinfo=UTC).timestamp() * 1000)
    by = {"1h": [cand(base + i * H, 100 + i) for i in range(40)]}
    rows = S.rows_for(c, "AAPL", "xyz:AAPL", by, now=datetime(2026, 12, 1, tzinfo=UTC))
    assert [r["checkpoint"] for r in rows] == ["freeze", "late", "resume"]
    for r in rows:
        assert r["r_k"] == pytest.approx(r["HL_k"] / r["HL_close"] - 1)
        assert r["res"] == "1h" and r["err_min"] == (59 if r["checkpoint"] == "resume" else 0)


def test_f01_rule_reproduces_fixture_rows():
    for x in json.loads((FIX / "f01_rows.json").read_text()):
        c = Closure.from_id(x["closure_id"])
        r = S.f01_r_hl(c, x["candles"])
        assert abs(r - x["r_hl"]) <= 1e-12, x["closure_id"]


def test_f01_regression_all_pairs_local_files():
    from spike import config
    if not (config.DATA / "hl_closures.csv").exists() or not (config.RAW / "hl").exists():
        pytest.skip("spike data not present")
    res = S.regression_f01()
    assert res["n"] == 408 and res["n_fail"] == 0 and res["max_abs_diff"] <= 1e-12


def test_gap_rows_schema_and_order():
    import pandas as pd
    g = pd.DataFrame([dict(ticker="TSLA", d_prev="2026-01-09", d_next="2026-01-12", type="WEEKEND", close_prev=2.0, open_next=1.0, g=-0.5,
                           closure_id="2026-01-09_2026-01-12"),
                      dict(ticker="AAPL", d_prev="2026-01-09", d_next="2026-01-12", type="WEEKEND", close_prev=1.0, open_next=1.1, g=0.1,
                           closure_id="2026-01-09_2026-01-12"),
                      dict(ticker="AAPL", d_prev="2026-01-02", d_next="2026-01-05", type="WEEKEND", close_prev=1.0, open_next=1.0, g=0.0,
                           closure_id="2026-01-02_2026-01-05")])
    out = S.gap_rows(g)
    assert list(out.columns) == ["ticker", "closure_id", "type", "d_prev", "d_next", "close_prev", "open_next", "g"]
    assert list(zip(out.closure_id, out.ticker)) == [("2026-01-02_2026-01-05", "AAPL"), ("2026-01-09_2026-01-12", "AAPL"),
                                                     ("2026-01-09_2026-01-12", "TSLA")]
