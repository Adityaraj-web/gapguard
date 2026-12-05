"""Build context and step registry for `gg data build`."""
from __future__ import annotations

import io as _io
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import cached_property

import pandas as pd

from gapguard import paths
from gapguard.util import write_if_changed

UTC = timezone.utc


@dataclass
class Ctx:
    now: datetime
    offline: bool = False
    data: object = paths.DATA
    schedule_dir: object = paths.SCHEDULE
    pending: dict = field(default_factory=dict)      # step -> [closure ids skipped because a boundary is in the future]
    changed: list = field(default_factory=list)

    @cached_property
    def params(self) -> dict:
        return json.loads((paths.CONFIG / "params.json").read_text())

    @cached_property
    def holidays(self) -> dict:
        return json.loads((paths.CONFIG / "holidays.json").read_text())

    @cached_property
    def prices(self):
        from gapguard.data import closures as C
        from gapguard.data import prices
        from spike.timeutil import et, to_et
        today = to_et(self.now).date()
        last = max(d for d in C.trading_days(today - timedelta(days=10), today, self.holidays) if et(d, 16) <= self.now)
        return prices.load(fetch_before=last, offline=self.offline)[0]

    @cached_property
    def calendar_closures(self):
        from spike import gaps
        from spike.timeutil import closures_from_days
        return closures_from_days(gaps.calendar(self.prices))

    @cached_property
    def closures_upto_now(self):
        """Calendar closures, plus holiday-derived closures since launch whose freeze has passed (the calendar only
        knows a closure once d_next has a price). Steps decide which of these are complete or pending (A3)."""
        from gapguard.data import closures as C
        from spike.timeutil import et, to_et
        by = {c.id: c for c in self.calendar_closures}
        today = to_et(self.now).date()
        for c in C.holiday_closures(self.launch, today + timedelta(days=10), self.holidays):
            if c.d_prev >= self.launch and et(c.d_prev, 20) <= self.now:
                by.setdefault(c.id, c)
        return sorted(by.values(), key=lambda c: c.d_prev)

    @cached_property
    def launch(self) -> date:
        return date.fromisoformat(self.params["launch"])

    def write_csv(self, name: str, df: pd.DataFrame, float_format: str | None = None) -> bool:
        buf = _io.StringIO()
        df.to_csv(buf, index=False, lineterminator="\n", float_format=float_format)
        ch = write_if_changed(self.data / name, buf.getvalue())
        if ch:
            self.changed.append(name)
        return ch
