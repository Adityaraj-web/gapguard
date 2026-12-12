from datetime import date, datetime, timezone

from spike import snapshot as S
from spike import timeutil as T

UTC = timezone.utc


def fake_reader(block):
    rows = [{"position_key": "aaaa", "debt_usdc": 1.0, "hf": 1.2}, {"position_key": "bbbb", "debt_usdc": 0.0, "hf": None}]
    return rows, {"oracle_prices": {"NVDA": 1.0}, "n_U": 2}


def test_points_kinds_and_bounds():
    cl = [T.Closure.from_id("2026-11-20_2026-11-23")]
    now = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
    pts = S.points(cl, launch=date(2026, 11, 20), now=now)
    kinds = sorted({p.kind for p in pts})
    assert kinds == ["daily", "freeze", "post_resume", "pre_resume"]   # post_open (15:30 UTC) is after now
    assert all(p.t <= now for p in pts)
    assert len([p for p in pts if p.kind == "daily"]) == 3             # 20, 21, 22 Nov at 21:00 UTC


def test_writer_idempotent(tmp_path):
    cl = [T.Closure.from_id("2026-11-20_2026-11-23")]
    pts = S.points(cl, launch=date(2026, 11, 20), now=datetime(2026, 11, 24, tzinfo=UTC))
    calls = []

    def block_at(t):
        calls.append(t)
        return int(t.timestamp()) // 2

    w = S.Writer(tmp_path, commit="abc")
    n1 = w.write_all(pts, block_at, fake_reader)
    files1 = sorted(p.name for p in (tmp_path / "positions").iterdir())
    assert n1 == 2 * len(pts) and len(files1) == n1
    calls.clear()
    n2 = S.Writer(tmp_path, commit="abc").write_all(pts, block_at, fake_reader)
    assert n2 == 0 and calls == []
    assert sorted(p.name for p in (tmp_path / "positions").iterdir()) == files1


def test_no_addresses_written(tmp_path):
    pts = S.points([], launch=date(2026, 11, 20), now=datetime(2026, 11, 21, tzinfo=UTC))
    S.Writer(tmp_path, commit="x").write_all(pts, lambda t: 1, fake_reader)
    for f in (tmp_path / "positions").iterdir():
        assert "0x" not in f.read_text().replace("0x0", "")


# ---------------- closure source (fix-snapshot-calendar, D-024) ----------------
import csv
import json
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest

from spike import config, gaps

LAUNCH = date(2026, 9, 25)
ET = T.ET


def _et(y, m, d, hh, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=ET).astimezone(UTC)


def _z(s):
    return T.parse_iso(s)


def _py_rows():
    """Post-launch rows of the committed py closures.csv and schedule, by id (schedule wins nothing: both must agree)."""
    rows = {}
    with open(S.CLOSURES_CSV) as f:
        for r in csv.DictReader(f):
            rows[r["closure_id"]] = r
    for r in json.loads(Path(S.SCHEDULE_JSON).read_text())["closures"]:
        rows.setdefault(r["closure_id"], r)
    return {k: v for k, v in rows.items() if date.fromisoformat(v["d_prev"]) >= LAUNCH}


def _closure_pts(pts):
    return [p for p in pts if p.kind != "daily"]


def test_boundaries_equal_py_closures():
    cl = [c for c in S.load_closures() if c.d_prev >= LAUNCH]
    rows = _py_rows()
    assert [c.id for c in cl] == sorted(rows)
    kinds = {rows[c.id]["type"] for c in cl}
    assert {"WEEKEND", "MIDWEEK", "LONG"} <= kinds
    assert "2026-11-25_2026-11-27" in rows and "2026-12-24_2026-12-28" in rows
    for c in cl:
        r = rows[c.id]
        b = T.boundaries(c)
        assert c.type == r["type"], c.id
        assert b["freeze"] == _z(r["freeze_utc"]), c.id
        assert b["pre_resume"] == _z(r["resume_utc"]) - timedelta(minutes=5), c.id
        assert b["post_resume"] == _z(r["resume_utc"]) + timedelta(hours=1), c.id
        assert b["post_open"] == _z(r["open_utc"]) + timedelta(hours=1), c.id


def test_stale_yahoo_cache_still_yields_december_points(monkeypatch):
    # a Yahoo cache ending 2026-12-03 (the diagnosed state) has no December closures ...
    idx = pd.to_datetime([d for d in pd.bdate_range("2026-11-02", "2026-12-03") if d.date() != date(2026, 11, 26)])
    stale = {t: pd.DataFrame({"Open": 1.0, "Close": 1.0}, index=idx.rename("Date")) for t in config.TICKERS}
    assert not any(c.d_prev >= date(2026, 12, 1) for c in T.closures_from_days(gaps.calendar(stale)))
    # ... and S8 no longer reads it at all
    calls = []
    monkeypatch.setattr(gaps, "fetch_prices", lambda *a, **k: calls.append(1) or (stale, {}))
    now = datetime(2026, 12, 14, 21, 15, tzinfo=UTC)   # Tue 15 Dec 02:45 IST
    pts = S.points(S.load_closures(), LAUNCH, now)
    dec = {(p.closure_id, p.kind): p.t for p in _closure_pts(pts) if p.closure_id >= "2026-12"}
    z = lambda s: datetime.fromisoformat(s).replace(tzinfo=UTC)
    assert dec == {
        ("2026-12-04_2026-12-07", "freeze"): z("2026-12-05T01:00"),
        ("2026-12-04_2026-12-07", "pre_resume"): z("2026-12-07T00:55"),
        ("2026-12-04_2026-12-07", "post_resume"): z("2026-12-07T02:00"),
        ("2026-12-04_2026-12-07", "post_open"): z("2026-12-07T15:30"),
        ("2026-12-11_2026-12-14", "freeze"): z("2026-12-12T01:00"),
        ("2026-12-11_2026-12-14", "pre_resume"): z("2026-12-14T00:55"),
        ("2026-12-11_2026-12-14", "post_resume"): z("2026-12-14T02:00"),
        ("2026-12-11_2026-12-14", "post_open"): z("2026-12-14T15:30"),
    }
    assert calls == []


@pytest.mark.parametrize("now,kinds", [
    (_et(2026, 12, 11, 19, 59, 59), set()),
    (_et(2026, 12, 11, 20), {"freeze"}),
    (_et(2026, 12, 13, 19, 54, 59), {"freeze"}),
    (_et(2026, 12, 13, 19, 55), {"freeze", "pre_resume"}),
    (_et(2026, 12, 13, 20, 59, 59), {"freeze", "pre_resume"}),
    (_et(2026, 12, 13, 21), {"freeze", "pre_resume", "post_resume"}),
    (_et(2026, 12, 14, 10, 29, 59), {"freeze", "pre_resume", "post_resume"}),
    (_et(2026, 12, 14, 10, 30), {"freeze", "pre_resume", "post_resume", "post_open"}),
])
def test_pending_closure_points_only_after_their_time(now, kinds):
    pts = S.points(S.load_closures(), LAUNCH, now)
    assert {p.kind for p in pts if p.closure_id == "2026-12-11_2026-12-14"} == kinds
    assert all(p.t <= now for p in pts)


def test_no_duplicate_stems_and_committed_points_reproduced():
    cl = S.load_closures()
    pts = S.points(cl, LAUNCH, datetime(2027, 12, 31, tzinfo=UTC))
    stems = [p.stem for p in pts]
    assert len(stems) == len(set(stems))
    have = {(p.kind, p.closure_id, p.t.isoformat()) for p in pts}
    side = sorted((config.SNAPSHOTS / "positions").glob("*.json"))
    assert side
    w = S.Writer(config.SNAPSHOTS, commit="x")
    for f in side:
        d = json.loads(f.read_text())
        assert (d["kind"], d["closure_id"], d["target_time"]) in have, f.name
        assert w.done(S.Point(d["kind"], datetime.fromisoformat(d["target_time"]), d["closure_id"]))


def _write_src(tmp_path, csv_ids, sched_ids, override=None):
    def row(cid):
        c = T.Closure.from_id(cid)
        f, r = T.expected_freeze(c)
        return dict(closure_id=cid, type=c.type, d_prev=c.d_prev.isoformat(), d_next=c.d_next.isoformat(),
                    freeze_utc=f.strftime("%Y-%m-%dT%H:%M:%SZ"), resume_utc=r.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    open_utc=T.et(c.d_next, 9, 30).strftime("%Y-%m-%dT%H:%M:%SZ"))
    p_csv, p_js = tmp_path / "closures.csv", tmp_path / "sched.json"
    rows = [row(c) for c in csv_ids]
    with open(p_csv, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row(csv_ids[0])))
        w.writeheader()
        w.writerows(rows)
    sch = [row(c) for c in sched_ids]
    for r in sch:
        r.update((override or {}).get(r["closure_id"], {}))
    p_js.write_text(json.dumps({"closures": sch}))
    return p_csv, p_js


def test_check_coverage_gap_and_expiry(tmp_path):
    a, b = _write_src(tmp_path, ["2026-11-13_2026-11-16", "2026-11-20_2026-11-23"],
                      ["2026-12-04_2026-12-07", "2026-12-11_2026-12-14"])
    cl = S.load_closures(a, b)
    S.check_coverage(cl, date(2026, 11, 13), datetime(2026, 11, 24, tzinfo=UTC))      # ok up to the gap
    with pytest.raises(RuntimeError, match="2026-11-28"):
        S.check_coverage(cl, date(2026, 11, 13), datetime(2026, 12, 8, tzinfo=UTC))   # 11-27_30 missing
    with pytest.raises(RuntimeError, match="extend schedule_end"):
        S.check_coverage(cl, date(2026, 12, 4), datetime(2026, 12, 19, 12, tzinfo=UTC))
    # only from launch onwards: an older gap is ignored
    S.check_coverage(cl, date(2026, 12, 4), datetime(2026, 12, 12, tzinfo=UTC))


def test_load_closures_conflict_and_missing(tmp_path):
    a, b = _write_src(tmp_path, ["2026-11-27_2026-11-30", "2026-12-04_2026-12-07"], ["2026-12-04_2026-12-07"],
                      override={"2026-12-04_2026-12-07": {"open_utc": "2026-12-07T15:30:00Z"}})
    with pytest.raises(RuntimeError, match="2026-12-04_2026-12-07"):
        S.load_closures(a, b)
    with pytest.raises(FileNotFoundError, match="uv run gg data build"):
        S.load_closures(tmp_path / "nope.csv", b)
    a2, b2 = _write_src(tmp_path, ["2026-11-27_2026-11-30"], ["2026-12-04_2026-12-07"],
                        override={"2026-12-04_2026-12-07": {"type": "LONG"}})
    with pytest.raises(RuntimeError, match="type"):
        S.load_closures(a2, b2)
