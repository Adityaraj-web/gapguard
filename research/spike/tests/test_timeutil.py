from datetime import date, datetime, timedelta, timezone

import pytest

from spike import timeutil as T

UTC = timezone.utc


def bdays(start, end, holidays=()):
    d, out = start, []
    while d <= end:
        if d.weekday() < 5 and d not in holidays:
            out.append(d)
        d += timedelta(days=1)
    return out


HOL = {date(2026, 11, 26), date(2026, 12, 25), date(2026, 4, 3)}  # Thanksgiving, Christmas, Good Friday 2026
DAYS = bdays(date(2026, 3, 30), date(2026, 12, 31), HOL)


def find(cl, cid):
    return next(c for c in cl if c.id == cid)


def test_closure_detection_types():
    cl = T.closures_from_days(DAYS)
    assert find(cl, "2026-11-20_2026-11-23").type == "WEEKEND"
    assert find(cl, "2026-11-25_2026-11-27").type == "MIDWEEK"
    assert find(cl, "2026-12-24_2026-12-28").type == "LONG"
    assert find(cl, "2026-04-02_2026-04-06").type == "LONG"  # Good Friday
    # no closure between consecutive weekdays
    assert not any(c.d_prev == date(2026, 11, 23) for c in cl)
    assert all((c.d_next - c.d_prev).days >= 2 for c in cl)


def test_expected_freeze_window():
    c = T.Closure(date(2026, 11, 25), date(2026, 11, 27))
    start, end = T.expected_freeze(c)
    assert start == datetime(2026, 11, 26, 1, 0, tzinfo=UTC)
    assert end == datetime(2026, 11, 27, 1, 0, tzinfo=UTC)  # 20:00 ET Thu 26th
    assert c.resume_day == date(2026, 11, 26)


@pytest.mark.parametrize("cid,expect", [
    ("2026-11-25_2026-11-27", {"freeze": datetime(2026, 11, 26, 1, 0), "pre_resume": datetime(2026, 11, 27, 0, 55),
                               "post_resume": datetime(2026, 11, 27, 2, 0), "post_open": datetime(2026, 11, 27, 15, 30)}),
    ("2026-10-30_2026-11-02", {"freeze": datetime(2026, 10, 31, 0, 0), "pre_resume": datetime(2026, 11, 2, 0, 55)}),
    ("2026-12-24_2026-12-28", {"freeze": datetime(2026, 12, 25, 1, 0), "pre_resume": datetime(2026, 12, 28, 0, 55)}),
])
def test_boundaries_utc(cid, expect):
    c = T.Closure.from_id(cid)
    b = T.boundaries(c)
    for k, v in expect.items():
        assert b[k] == v.replace(tzinfo=UTC), k


def test_et_to_utc_dst():
    assert T.et(date(2026, 7, 10), 20, 0) == datetime(2026, 7, 11, 0, 0, tzinfo=UTC)
    assert T.et(date(2026, 12, 11), 20, 0) == datetime(2026, 12, 12, 1, 0, tzinfo=UTC)


def test_hl_reference_times():
    c = T.Closure.from_id("2026-11-20_2026-11-23")
    r = T.hl_reference_times(c)
    assert r["HL_close"] == datetime(2026, 11, 20, 21, 0, tzinfo=UTC)
    assert r["HL_freeze"] == datetime(2026, 11, 21, 1, 0, tzinfo=UTC)
    assert r["HL_resume"] == datetime(2026, 11, 23, 0, 59, tzinfo=UTC)
    assert r["HL_open"] == datetime(2026, 11, 23, 14, 30, tzinfo=UTC)


def test_s4_points_fixed_now():
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)  # Fri
    sun, wed = T.s4_points(now)
    assert sun == datetime(2026, 11, 30, 0, 55, tzinfo=UTC)   # Sun 29th 19:55 EST
    assert wed == datetime(2026, 11, 25, 17, 0, tzinfo=UTC)   # Wed 25th 12:00 EST
    # exactly on a Sunday evening before 19:55 ET -> previous Sunday
    sun2, _ = T.s4_points(datetime(2026, 11, 30, 0, 50, tzinfo=UTC))
    assert sun2 == datetime(2026, 11, 23, 0, 55, tzinfo=UTC)


def test_s6_closures_fixed_now():
    cl = T.closures_from_days(DAYS)
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    got = [c.id for c in T.s6_closures(cl, now)]
    assert got == ["2026-11-20_2026-11-23", "2026-11-25_2026-11-27", "2026-11-27_2026-11-30"]
    later = datetime(2026, 12, 15, 16, 0, tzinfo=UTC)
    got2 = [c.id for c in T.s6_closures(cl, later)]
    assert got2 == ["2026-11-25_2026-11-27", "2026-11-27_2026-11-30", "2026-12-04_2026-12-07", "2026-12-11_2026-12-14"]
    # Monday 10:00 ET of a closure's d_next is not yet complete at 09:59 ET
    mon = datetime(2026, 11, 30, 14, 59, tzinfo=UTC)
    assert "2026-11-27_2026-11-30" not in [c.id for c in T.s6_closures(cl, mon)]


def test_session_classifier():
    cl = T.closures_from_days(DAYS)
    S = lambda dt: T.classify_session(dt.replace(tzinfo=UTC), cl)
    assert S(datetime(2026, 11, 21, 12, 0)) == "closure"          # Sat
    assert S(datetime(2026, 11, 21, 1, 0)) == "closure"           # exactly freeze
    assert S(datetime(2026, 11, 21, 0, 59)) == "weekday"          # Fri 19:59 ET
    assert S(datetime(2026, 11, 23, 1, 0)) == "post_resume"       # Sun 20:00 ET exactly
    assert S(datetime(2026, 11, 23, 3, 59)) == "post_resume"
    assert S(datetime(2026, 11, 23, 4, 0)) == "weekday"           # Sun 23:00 ET
    assert S(datetime(2026, 11, 23, 14, 30)) == "post_open"       # Mon 09:30 ET
    assert S(datetime(2026, 11, 23, 17, 29)) == "post_open"
    assert S(datetime(2026, 11, 23, 17, 30)) == "weekday"
    assert S(datetime(2026, 10, 31, 0, 0)) == "closure"           # DST weekend freeze (EDT)
    assert S(datetime(2026, 11, 2, 1, 0)) == "post_resume"        # Sun 20:00 EST
    assert S(datetime(2026, 11, 26, 12, 0)) == "closure"          # Thanksgiving


def test_session_hours_partition():
    cl = T.closures_from_days(DAYS)
    a, b = datetime(2026, 11, 16, tzinfo=UTC), datetime(2026, 11, 30, tzinfo=UTC)
    h = T.session_hours(cl, a, b)
    assert abs(sum(h.values()) - 14 * 24) < 1e-9
    assert h["closure"] == pytest.approx(1 + 48 + 24 + 47)  # tail of 13-16, 20-23 weekend, Thanksgiving, 27-30 clipped at b
