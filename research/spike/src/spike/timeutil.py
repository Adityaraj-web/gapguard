"""Session and calendar logic. All inputs/outputs in UTC except trading dates (exchange-local dates).

DST-safe: every ET wall-clock time goes through zoneinfo America/New_York.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = timezone.utc


def et(d: date, hh: int, mm: int = 0) -> datetime:
    """ET wall-clock time on date d, as an aware UTC datetime."""
    return datetime.combine(d, time(hh, mm), tzinfo=ET).astimezone(UTC)


def to_et(dt: datetime) -> datetime:
    return dt.astimezone(ET)


@dataclass(frozen=True)
class Closure:
    d_prev: date
    d_next: date
    type: str = field(default="", compare=False)

    @property
    def id(self) -> str:
        return f"{self.d_prev.isoformat()}_{self.d_next.isoformat()}"

    @property
    def resume_day(self) -> date:
        return self.d_next - timedelta(days=1)

    @classmethod
    def from_id(cls, cid: str) -> "Closure":
        a, b = cid.split("_")
        dp, dn = date.fromisoformat(a), date.fromisoformat(b)
        return cls(dp, dn, closure_type(dp, dn))


def closure_type(d_prev: date, d_next: date) -> str:
    gap = (d_next - d_prev).days
    if d_prev.weekday() == 4 and d_next.weekday() == 0 and gap == 3:
        return "WEEKEND"
    if gap - 1 > 2:
        return "LONG"
    return "MIDWEEK"


def closures_from_days(days) -> list[Closure]:
    """Consecutive trading days at least 2 calendar days apart."""
    ds = sorted(set(days))
    return [Closure(a, b, closure_type(a, b)) for a, b in zip(ds, ds[1:]) if (b - a).days >= 2]


def expected_freeze(c: Closure) -> tuple[datetime, datetime]:
    return et(c.d_prev, 20), et(c.resume_day, 20)


def boundaries(c: Closure) -> dict[str, datetime]:
    return {
        "freeze": et(c.d_prev, 20),
        "pre_resume": et(c.resume_day, 19, 55),
        "post_resume": et(c.resume_day, 21),
        "post_open": et(c.d_next, 10, 30),
    }


def hl_reference_times(c: Closure) -> dict[str, datetime]:
    return {
        "HL_close": et(c.d_prev, 16),
        "HL_freeze": et(c.d_prev, 20),
        "HL_resume": et(c.resume_day, 19, 59),
        "HL_open": et(c.d_next, 9, 30),
    }


def capture_window(c: Closure) -> tuple[datetime, datetime]:
    """HIP-3 high-resolution capture window: 16:00 ET d_prev -> 10:30 ET d_next."""
    return et(c.d_prev, 16), et(c.d_next, 10, 30)


def s4_points(now: datetime) -> tuple[datetime, datetime]:
    """Last Sunday 19:55 ET strictly before `now`, and the Wednesday 12:00 ET before that."""
    d = to_et(now).date()
    while True:
        if d.weekday() == 6:
            t = et(d, 19, 55)
            if t < now:
                break
        d -= timedelta(days=1)
    w = d - timedelta(days=1)
    while w.weekday() != 2:
        w -= timedelta(days=1)
    return t, et(w, 12)


def s6_window(c: Closure) -> tuple[datetime, datetime]:
    return et(c.d_prev, 18), et(c.d_next, 10)


THANKSGIVING_2026 = "2026-11-25_2026-11-27"


def s6_closures(closures: list[Closure], now: datetime, n: int = 3, must: str = THANKSGIVING_2026) -> list[Closure]:
    """Last `n` closures whose S6 window has ended before `now`, plus `must` if not among them."""
    done = [c for c in sorted(closures, key=lambda c: c.d_prev) if s6_window(c)[1] <= now]
    pick = done[-n:]
    if must and must not in {c.id for c in pick}:
        extra = [c for c in closures if c.id == must] or [Closure.from_id(must)]
        pick = sorted(pick + extra[:1], key=lambda c: c.d_prev)
    return pick


def session_intervals(c: Closure) -> list[tuple[str, datetime, datetime]]:
    f0, f1 = expected_freeze(c)
    o = et(c.d_next, 9, 30)
    return [("closure", f0, f1), ("post_resume", f1, f1 + timedelta(hours=3)),
            ("post_open", o, o + timedelta(hours=3))]


def classify_session(ts: datetime, closures: list[Closure]) -> str:
    """closure > post_resume > post_open > weekday (first match in this precedence)."""
    hits = set()
    for c in closures:
        for name, a, b in session_intervals(c):
            if a <= ts < b:
                hits.add(name)
    for name in ("closure", "post_resume", "post_open"):
        if name in hits:
            return name
    return "weekday"


def session_hours(closures: list[Closure], start: datetime, end: datetime) -> dict[str, float]:
    """Hours of each session class within [start, end), using classify_session precedence."""
    cuts = {start, end}
    for c in closures:
        for _, a, b in session_intervals(c):
            for t in (a, b):
                if start < t < end:
                    cuts.add(t)
    pts = sorted(cuts)
    out = {"closure": 0.0, "post_resume": 0.0, "post_open": 0.0, "weekday": 0.0}
    for a, b in zip(pts, pts[1:]):
        out[classify_session(a, closures)] += (b - a).total_seconds() / 3600
    return out


def daily_points(start: date, end_dt: datetime, hh: int = 21) -> list[datetime]:
    """Daily hh:00 UTC points from start date up to end_dt."""
    out, d = [], start
    while True:
        t = datetime.combine(d, time(hh), tzinfo=UTC)
        if t > end_dt:
            return out
        out.append(t)
        d += timedelta(days=1)


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)
