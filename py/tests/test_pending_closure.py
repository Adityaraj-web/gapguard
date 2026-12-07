"""Fix pending-closure: a closure whose d_next session is not complete yet (Monday before 16:00 ET)."""
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
from spike import gaps
from spike.timeutil import closures_from_days, et

from gapguard.data import closures as C
from gapguard.data import signals
from gapguard.model import dataset as DS

HOL = {"full_day": {}}
START = date(2026, 11, 23)
CID = "2026-12-04_2026-12-07"


def _prices(last: date) -> dict:
    days = [d for d in C.trading_days(START, last, HOL)]
    idx = pd.to_datetime([d.isoformat() for d in days])
    df = pd.DataFrame({"Open": np.linspace(100, 110, len(days)), "Close": np.linspace(101, 111, len(days))}, index=idx)
    df.index.name = "Date"
    return {"AAA": df, "BBB": df * 2}


def _state(now: datetime, last_px: date):
    px = _prices(last_px)
    cal = closures_from_days(gaps.calendar(px))
    hol = {c.id: c for c in C.holiday_closures(START, date(2026, 12, 10), HOL)}
    allc = {c.id: c for c in cal}
    for c in hol.values():
        if et(c.d_prev, 20) <= now:
            allc.setdefault(c.id, c)
    return px, cal, sorted(allc.values(), key=lambda c: c.d_prev)


def _row_fn(c, tk):
    return [dict(ticker=tk, closure_id=c.id, checkpoint=k, t_utc=f"{c.id}{k}", r_k=0.01) for k in ("freeze", "resume")]


def _assemble(now, last_px):
    px, cal, allc = _state(now, last_px)
    g = gaps.compute_gaps(px)
    return signals.assemble(allc, now, g, ["AAA", "BBB"], _row_fn), cal


MON_NOON = et(date(2026, 12, 7), 12)
MON_EVE = et(date(2026, 12, 7), 17)


def test_monday_before_close_no_nan_rows_and_awaiting_g():
    (rows, pend, awaiting), _ = _assemble(MON_NOON, date(2026, 12, 4))
    assert CID in awaiting and CID not in pend
    assert rows and all(r["g"] is not None and np.isfinite(r["g"]) for r in rows)
    assert not any(r["closure_id"] == CID for r in rows)


def test_monday_after_close_rows_have_g():
    (rows, pend, awaiting), _ = _assemble(MON_EVE, date(2026, 12, 7))
    assert awaiting == []
    mine = [r for r in rows if r["closure_id"] == CID]
    assert len(mine) == 4 and all(np.isfinite(r["g"]) for r in mine)


def test_check_pending_not_disagreement():
    _, cal, _ = _state(MON_NOON, date(2026, 12, 4))
    mism, pend = C.agree_status(cal, HOL, START, MON_NOON)
    assert mism == [] and pend == [CID]


def test_check_after_session_complete_agrees():
    _, cal, _ = _state(MON_EVE, date(2026, 12, 7))
    assert C.agree_status(cal, HOL, START, MON_EVE) == ([], [])


def test_check_real_mismatch_still_fails():
    px = _prices(date(2026, 12, 7))
    px = {t: df.drop(pd.Timestamp("2026-11-30")) for t, df in px.items()}   # a past completed session missing
    cal = closures_from_days(gaps.calendar(px))
    mism, _ = C.agree_status(cal, HOL, START, MON_EVE)
    assert mism and mism["only_holidays"]


def test_last_completed_session():
    assert C.last_completed_session(MON_NOON, HOL) == date(2026, 12, 4)
    assert C.last_completed_session(MON_EVE, HOL) == date(2026, 12, 7)


def test_dataset_split_per_analysis():
    s = pd.DataFrame({"closure_id": ["a", "b", "c", "d"], "g": [0.1, np.nan, 0.2, np.nan], "j": [0.1, 0.1, np.nan, np.nan]})
    fit_view, aj_view, dropped = DS.split_signals(s)
    assert list(fit_view.closure_id) == ["a", "c"]          # valid g, NaN j stays in the fit
    assert list(aj_view.closure_id) == ["a"]
    assert dropped == {"fit": {"rows": 2, "closures": ["b", "d"]}, "analysis_A_B": {"rows": 3, "closures": ["b", "c", "d"]}}


def test_dumps_refuses_nan():
    import pytest

    from gapguard.model import fit as F
    with pytest.raises(ValueError):
        F.dumps({"x": float("nan")})
