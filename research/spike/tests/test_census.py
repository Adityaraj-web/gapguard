import hashlib
from datetime import datetime, timezone

import pytest

from spike import census
from spike import timeutil as T


def test_position_key_stable_and_case_insensitive():
    s, u = "0x17905Db0e4A3514467539956c084180616AE7B8D", "0xAbCdEf0000000000000000000000000000000001"
    k = census.position_key(s, u)
    assert k == census.position_key(s.lower(), u.upper().replace("0X", "0x"))
    assert k == hashlib.sha256(f"{s.lower()}:{u.lower()}".encode()).hexdigest()[:16]
    assert len(k) == 16


def test_user_sets_union_and_h_minus_a():
    A = ["0xAA", "0xbb", "0xBB"]
    H = ["0xaa", "0xCC", "0xdd"]
    r = census.user_sets(A, H)
    assert r["A"] == {"0xaa", "0xbb"}
    assert r["H"] == {"0xaa", "0xcc", "0xdd"}
    assert r["U"] == {"0xaa", "0xbb", "0xcc", "0xdd"}
    assert r["n_A"] == 2 and r["n_H"] == 3 and r["n_H_minus_A"] == 2 and r["n_U"] == 4


def test_liquidations_by_session():
    days = [d for d in (T.Closure.from_id("2026-11-20_2026-11-23").d_prev, T.Closure.from_id("2026-11-20_2026-11-23").d_next)]
    cl = [T.Closure.from_id("2026-11-20_2026-11-23")]
    liq = [
        {"timestamp": "2026-11-21T12:00:00Z", "debt_usd": 100.0},   # closure
        {"timestamp": "2026-11-23T01:30:00Z", "debt_usd": 50.0},    # post_resume
        {"timestamp": "2026-11-23T15:00:00Z", "debt_usd": 25.0},    # post_open
        {"timestamp": "2026-11-19T15:00:00Z", "debt_usd": 10.0},    # weekday
    ]
    start = datetime(2026, 11, 16, tzinfo=timezone.utc)
    end = datetime(2026, 11, 26, tzinfo=timezone.utc)
    df = census.liquidations_by_session(liq, cl, start, end).set_index("session")
    assert df.loc["closure", "count"] == 1 and df.loc["closure", "debt_usd"] == 100
    assert df.loc["post_resume", "count"] == 1 and df.loc["post_open", "count"] == 1 and df.loc["weekday", "count"] == 1
    assert df.loc["closure", "hours"] == pytest.approx(48)
    assert df.loc["closure", "count_per_hour"] == pytest.approx(1 / 48)


def test_crosscheck_stats():
    api = {"a": 1.00, "b": 2.00, "c": 3.003, "d": None}
    chain = {"a": 1.00, "b": 2.10, "c": 3.00, "d": 5.0}
    s = census.rel_diff_stats(api, chain)
    assert s["n"] == 3 and s["n_gt_1pct"] == 1
    assert s["median"] == pytest.approx(0.001, rel=1e-6)
