import json
from datetime import date, datetime, timezone

import pytest

from gapguard.data import closures as C
from spike.timeutil import Closure

UTC = timezone.utc


def u(s):
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


HOL = {"full_day": {"2026-11-26": "Thanksgiving", "2026-12-25": "Christmas", "2027-01-01": "New Year"},
       "early_close_1300_et": {"2026-11-27": "x", "2026-12-24": "y"}}


def test_checkpoints_weekend():
    kept, dropped = C.checkpoints(Closure.from_id("2026-11-20_2026-11-23"))
    assert kept == {"freeze": u("2026-11-21T01:00"), "mid": u("2026-11-22T01:00"),
                    "late": u("2026-11-22T17:00"), "resume": u("2026-11-23T00:59")}
    assert dropped == []


def test_checkpoints_thanksgiving_drops_mid():
    kept, dropped = C.checkpoints(Closure.from_id("2026-11-25_2026-11-27"))
    assert kept == {"freeze": u("2026-11-26T01:00"), "late": u("2026-11-26T17:00"), "resume": u("2026-11-27T00:59")}
    assert dropped == ["mid"]


def test_checkpoints_dst_weekend():
    kept, _ = C.checkpoints(Closure.from_id("2026-10-30_2026-11-02"))
    assert kept == {"freeze": u("2026-10-31T00:00"), "mid": u("2026-11-01T00:00"),
                    "late": u("2026-11-01T17:00"), "resume": u("2026-11-02T00:59")}


def test_times_resume_open_cross():
    t = C.times(Closure.from_id("2026-11-20_2026-11-23"), cross_window_min=60)
    assert t["resume_utc"] == u("2026-11-23T01:00")        # oracle resume, 20:00 ET
    assert t["open_utc"] == u("2026-11-23T14:30")
    assert t["cross_ends_utc"] == u("2026-11-23T02:00")


def test_holiday_closures_christmas_new_year_long():
    cl = {c.id: c.type for c in C.holiday_closures(date(2026, 12, 14), date(2027, 1, 10), HOL)}
    assert cl["2026-12-24_2026-12-28"] == "LONG"
    assert cl["2026-12-31_2027-01-04"] == "LONG"
    assert cl["2026-12-18_2026-12-21"] == "WEEKEND"


def test_agree_matching_and_mismatch():
    cal_days = [d for d in C.trading_days(date(2026, 11, 16), date(2026, 12, 4), HOL)]
    cal = C.closures_from_days(cal_days)
    assert C.agree(cal, HOL, date(2026, 11, 16), date(2026, 12, 4)) == []
    bad_hol = {"full_day": {}}
    mism = C.agree(cal, bad_hol, date(2026, 11, 16), date(2026, 12, 4))
    assert mism == {"only_calendar": ["2026-11-25_2026-11-27"], "only_holidays": []}


def test_schedule_payload_and_early_close_flag():
    p = C.schedule_payload(HOL, {"schedule_start": "2026-12-14", "schedule_end": "2027-01-05", "cross_window_min": 60})
    ids = [c["closure_id"] for c in p]
    assert ids[0] == "2026-12-18_2026-12-21" and "2026-12-31_2027-01-04" in ids
    xmas = next(c for c in p if c["closure_id"] == "2026-12-24_2026-12-28")
    assert xmas["d_prev_early_close"] is True and xmas["type"] == "LONG"
    assert set(xmas["checkpoints"]) == {"freeze", "mid", "late", "resume"}
    assert xmas["cross_ends_utc"] == "2026-12-28T02:00:00Z"


def test_schedule_write_idempotent(tmp_path):
    hol = tmp_path / "h.json"
    hol.write_text(json.dumps(HOL))
    params = {"schedule_start": "2026-12-14", "schedule_end": "2027-01-05", "cross_window_min": 60}
    out = tmp_path / "s.json"
    assert C.write_schedule(out, hol, params, commit="aaa", now="2026-12-05T00:00:00Z") is True
    b1 = out.read_bytes()
    assert C.write_schedule(out, hol, params, commit="bbb", now="2026-12-06T00:00:00Z") is False
    assert out.read_bytes() == b1
    d = json.loads(b1)
    assert d["git_commit"] == "aaa" and len(d["holidays_sha256"]) == 64
    params2 = dict(params, cross_window_min=30)
    assert C.write_schedule(out, hol, params2, commit="ccc", now="2026-12-07T00:00:00Z") is True
    assert json.loads(out.read_text())["git_commit"] == "ccc"


def test_closure_rows():
    rows = C.closure_rows([Closure.from_id("2026-11-25_2026-11-27")], cross_window_min=60)
    r = rows[0]
    assert r["closure_id"] == "2026-11-25_2026-11-27" and r["type"] == "MIDWEEK"
    assert r["checkpoints"] == "freeze;late;resume" and r["dropped"] == "mid"
    assert r["freeze_utc"] == "2026-11-26T01:00:00Z"
