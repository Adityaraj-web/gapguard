import math

import pytest

from gapguard.data import oracle_reopen as O


class FakeChain:
    """Blocks 0..N; ts = 1000 + 2*b; source updates at the given blocks (updatedAt = ts of that block)."""

    def __init__(self, n, update_blocks):
        self.n = n
        self.ups = sorted(update_blocks)
        self.reads = 0

    def ts(self, b):
        return 1000 + 2 * b

    def updated_at(self, b):
        self.reads += 1
        u = [x for x in self.ups if x <= b]
        return self.ts(u[-1]) if u else 0


def test_first_block_finds_first_update_after_resume():
    ch = FakeChain(10_000, [100, 4000, 6500, 6600])
    resume_ts = ch.ts(5000)                       # first update at or after resume is block 6500
    b, probes = O.first_block(5000, 9000, lambda b: ch.updated_at(b) >= resume_ts)
    assert b == 6500
    assert probes <= math.ceil(math.log2(9000 - 5000)) + 2   # hi and lo checks + bisection


def test_first_block_lo_already_true_and_hi_false():
    ch = FakeChain(100, [10])
    assert O.first_block(20, 90, lambda b: ch.updated_at(b) >= ch.ts(10))[0] == 20
    assert O.first_block(20, 90, lambda b: ch.updated_at(b) >= ch.ts(95))[0] is None


def test_reopen_row_math():
    r = O.reopen_values(pre_answer=100.0, pre_updated=500, at_resume_updated=500, post_answer=102.0,
                        post_updated=1300, post_block_ts=1300, freeze_ts=600, resume_ts=1000)
    assert r["j"] == pytest.approx(0.02)
    assert r["min_after_resume"] == pytest.approx(5.0)
    assert r["update_inside_freeze"] is False and r["ts_matches"] is True


def test_reopen_flags_update_inside_freeze():
    r = O.reopen_values(pre_answer=100.0, pre_updated=500, at_resume_updated=700, post_answer=101.0,
                        post_updated=1060, post_block_ts=1062, freeze_ts=600, resume_ts=1000)
    assert r["update_inside_freeze"] is True and r["ts_matches"] is False


def test_split_closures_since_launch_and_pending():
    from datetime import date, datetime, timezone

    from spike.timeutil import Closure
    cl = [Closure.from_id(i) for i in ("2026-09-18_2026-09-21", "2026-09-25_2026-09-28",
                                       "2026-11-27_2026-11-30", "2026-12-04_2026-12-07")]
    now = datetime(2026, 12, 5, 22, 0, tzinfo=timezone.utc)
    done, pend = O.split_closures(cl, date(2026, 9, 25), now)
    assert [c.id for c in done] == ["2026-09-25_2026-09-28", "2026-11-27_2026-11-30"]
    assert pend == ["2026-12-04_2026-12-07"]
    # complete only once every boundary (post_open 10:30 ET d_next, after resume + 12 h) has passed
    edge = datetime(2026, 11, 30, 15, 29, tzinfo=timezone.utc)      # 10:29 ET Mon
    assert O.split_closures(cl[2:3], date(2026, 9, 25), edge)[1] == ["2026-11-27_2026-11-30"]


def test_round_delta_reported():
    r = O.reopen_values(pre_answer=100.0, pre_updated=500, at_resume_updated=500, post_answer=101.0,
                        post_updated=1060, post_block_ts=1060, freeze_ts=600, resume_ts=1000,
                        at_resume_round=7, post_round=8)
    assert r["round_delta"] == 1
