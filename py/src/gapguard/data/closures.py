"""P2: closure table (history, from the price calendar) and the upcoming schedule (from holidays.json).

Checkpoints inside a closure, ET wall-clock and DST-safe via spike.timeutil.et:
  freeze 20:00 d_prev · mid 20:00 on d_prev+1 · late 12:00 resume day · resume 19:59 resume day.
freeze and resume are always kept; mid/late only when strictly inside (freeze, resume).
`resume_utc` is the oracle resume, 20:00 ET on the resume day (spike timeutil.expected_freeze), not the 19:59
checkpoint. `open_utc` is 09:30 ET on d_next.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from spike.timeutil import Closure, closures_from_days, et, expected_freeze

from gapguard.util import iso_z, sha256_file, write_if_changed

NAMES = ("freeze", "mid", "late", "resume")


def checkpoints(c: Closure) -> tuple[dict, list[str]]:
    cand = {
        "freeze": et(c.d_prev, 20),
        "mid": et(c.d_prev + timedelta(days=1), 20),
        "late": et(c.resume_day, 12),
        "resume": et(c.resume_day, 19, 59),
    }
    f, r = cand["freeze"], cand["resume"]
    kept, dropped = {}, []
    for k in NAMES:
        if k in ("freeze", "resume") or f < cand[k] < r:
            kept[k] = cand[k]
        else:
            dropped.append(k)
    return kept, dropped


def times(c: Closure, cross_window_min: int) -> dict:
    freeze, resume = expected_freeze(c)
    return {"freeze_utc": freeze, "resume_utc": resume, "open_utc": et(c.d_next, 9, 30),
            "cross_ends_utc": resume + timedelta(minutes=cross_window_min)}


def trading_days(start: date, end: date, hol: dict) -> list[date]:
    off = {date.fromisoformat(d) for d in hol.get("full_day", {})}
    out, d = [], start
    while d <= end:
        if d.weekday() < 5 and d not in off:
            out.append(d)
        d += timedelta(days=1)
    return out


def holiday_closures(start: date, end: date, hol: dict) -> list[Closure]:
    return closures_from_days(trading_days(start, end, hol))


def agree(cal: list[Closure], hol: dict, start: date, end: date) -> dict | list:
    """Compare calendar-derived closures with holiday-derived ones over closures with start <= d_prev, d_next <= end.
    Returns [] when they agree, else {"only_calendar": [...], "only_holidays": [...]}."""
    a = {c.id for c in cal if c.d_prev >= start and c.d_next <= end}
    b = {c.id for c in holiday_closures(start - timedelta(days=7), end, hol) if c.d_prev >= start and c.d_next <= end}
    if a == b:
        return []
    return {"only_calendar": sorted(a - b), "only_holidays": sorted(b - a)}


def last_completed_session(now, hol: dict) -> date:
    """Last trading day whose 16:00 ET close is at or before `now` (the price calendar's horizon)."""
    from spike.timeutil import et, to_et
    today = to_et(now).date()
    return max(d for d in trading_days(today - timedelta(days=14), today, hol) if et(d, 16) <= now)


def agree_status(cal: list[Closure], hol: dict, start: date, now) -> tuple[dict | list, list[str]]:
    """agree() up to the last completed session, plus the holiday closures whose d_next session is not complete
    yet (pending, not a disagreement). A past completed session that is missing still fails."""
    from spike.timeutil import et
    end = last_completed_session(now, hol)
    have = {c.id for c in cal}
    pend = [c.id for c in holiday_closures(start, end + timedelta(days=10), hol)
            if c.d_prev >= start and c.d_next > end and et(c.d_prev, 20) <= now and c.id not in have]
    return agree(cal, hol, start, end), pend


def closure_rows(cl: list[Closure], cross_window_min: int) -> list[dict]:
    rows = []
    for c in cl:
        t = times(c, cross_window_min)
        kept, dropped = checkpoints(c)
        rows.append(dict(closure_id=c.id, type=c.type, d_prev=c.d_prev.isoformat(), d_next=c.d_next.isoformat(),
                         freeze_utc=iso_z(t["freeze_utc"]), resume_utc=iso_z(t["resume_utc"]),
                         open_utc=iso_z(t["open_utc"]), checkpoints=";".join(kept), dropped=";".join(dropped)))
    return rows


def schedule_payload(hol: dict, params: dict) -> list[dict]:
    s, e = date.fromisoformat(params["schedule_start"]), date.fromisoformat(params["schedule_end"])
    early = set(hol.get("early_close_1300_et", {}))
    out = []
    for c in holiday_closures(s - timedelta(days=7), e + timedelta(days=10), hol):
        if not (s <= c.d_prev <= e):
            continue
        t = times(c, params["cross_window_min"])
        kept, dropped = checkpoints(c)
        out.append({"closure_id": c.id, "type": c.type, "d_prev": c.d_prev.isoformat(), "d_next": c.d_next.isoformat(),
                    "d_prev_early_close": c.d_prev.isoformat() in early,
                    "freeze_utc": iso_z(t["freeze_utc"]), "checkpoints": {k: iso_z(v) for k, v in kept.items()},
                    "dropped_checkpoints": dropped, "resume_utc": iso_z(t["resume_utc"]),
                    "open_utc": iso_z(t["open_utc"]), "cross_ends_utc": iso_z(t["cross_ends_utc"])})
    return out


def write_schedule(out: Path, holidays_path: Path, params: dict, commit: str, now: str) -> bool:
    """Rewrite only when the closures, the holiday hash or the params change (keeps generated_at/commit stable)."""
    hol = json.loads(Path(holidays_path).read_text())
    body = {"schedule_start": params["schedule_start"], "schedule_end": params["schedule_end"],
            "cross_window_min": params["cross_window_min"], "holidays_sha256": sha256_file(holidays_path),
            "holidays_source": hol.get("source"), "time_basis": "UTC; resume_utc = 20:00 ET oracle resume; "
            "checkpoint 'resume' = 19:59 ET; open_utc = 09:30 ET d_next; cross_ends_utc = resume_utc + cross_window_min",
            "closures": schedule_payload(hol, params)}
    out = Path(out)
    if out.exists():
        old = json.loads(out.read_text())
        if {k: old.get(k) for k in body} == body:
            return False
    doc = {"generated_at": now, "git_commit": commit, **body}
    return write_if_changed(out, json.dumps(doc, indent=1) + "\n")


# ---------------- builder ----------------
def build(ctx) -> dict:
    """data/closures.csv (history from the price calendar) and schedule/closures_upcoming.json (from holidays.json)."""
    import pandas as pd

    from gapguard import paths
    from gapguard.util import git_commit, iso_z

    cal = ctx.calendar_closures
    s = date.fromisoformat(ctx.params["agree_start"])
    end = max(c.d_next for c in cal)
    mism = agree(cal, ctx.holidays, s, end)
    if mism:
        raise RuntimeError(f"P2: calendar-derived and holiday-derived closures disagree: {mism}")
    hist = [c for c in cal if c.d_prev >= date.fromisoformat(ctx.params["history_start"])]
    ctx.write_csv("closures.csv", pd.DataFrame(closure_rows(hist, ctx.params["cross_window_min"])))
    ch = write_schedule(ctx.schedule_dir / "closures_upcoming.json", paths.CONFIG / "holidays.json", ctx.params,
                        commit=git_commit(), now=iso_z(ctx.now))
    if ch:
        ctx.changed.append("schedule/closures_upcoming.json")
    return {"n_closures": len(hist), "agree_range": [s.isoformat(), end.isoformat()], "schedule_changed": ch}
