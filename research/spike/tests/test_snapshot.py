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
