"""Ground truth for P2: Yahoo tail, calendar-derived vs holiday-derived 2026 closures, checkpoints in UTC/ET."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _diag import Tee  # noqa: E402
from spike import gaps  # noqa: E402
from spike.timeutil import Closure, closures_from_days, to_et  # noqa: E402

from gapguard import paths  # noqa: E402
from gapguard.data import closures as C  # noqa: E402
from gapguard.data import prices  # noqa: E402

out = Tee("calendar")
now = datetime.now(timezone.utc)
today_et = to_et(now).date()
hol = json.loads((paths.CONFIG / "holidays.json").read_text())
# last completed session: the latest trading day (per holidays.json) whose 16:00 ET close has passed
last_session = max(d for d in C.trading_days(today_et - timedelta(days=10), today_et, hol)
                   if C.et(d, 16) <= now)
out(f"now {now.isoformat()}  today_ET {today_et}  last completed session (holidays.json) {last_session}")
px, info = prices.load(fetch_before=last_session)
for t, i in info.items():
    out(f"  {t}: spike_last {i['spike_last']}  merged_last {i['last']}  tail_rows {i['tail_rows']}  overlap_diffs {i['overlap_diffs']}")
tail = px["AAPL"].loc[str(last_session - timedelta(days=4)):]
out("  AAPL tail:\n" + tail.to_string())

cal = closures_from_days(gaps.calendar(px))
end = max(gaps.calendar(px))
out(f"\ncalendar: {len(cal)} closures {cal[0].id} .. {cal[-1].id}; last trading day {end}")
s = date(2026, 1, 1)
a = [c for c in cal if c.d_prev >= s]
b = [c for c in C.holiday_closures(s - timedelta(days=7), end, hol) if c.d_prev >= s and c.d_next <= end]
out(f"2026 closures: calendar {len(a)}  holidays {len(b)}")
ids_a, ids_b = {c.id for c in a}, {c.id for c in b}
for cid in sorted(ids_a | ids_b):
    if cid not in ids_a or cid not in ids_b or Closure.from_id(cid).type != "WEEKEND":
        out(f"  {cid:24s} {Closure.from_id(cid).type:8s} cal={'Y' if cid in ids_a else '-'} hol={'Y' if cid in ids_b else '-'}")
out(f"agree(): {C.agree(cal, hol, s, end)}")

out("\ncheckpoints (UTC | ET):")
for cid in ("2026-11-20_2026-11-23", "2026-11-25_2026-11-27", "2026-10-30_2026-11-02", "2026-12-24_2026-12-28", "2026-12-31_2027-01-04"):
    kept, dropped = C.checkpoints(Closure.from_id(cid))
    t = C.times(Closure.from_id(cid), 60)
    out(f"  {cid} {Closure.from_id(cid).type}")
    for k, v in {**kept, "resume_oracle": t["resume_utc"], "open": t["open_utc"], "cross_ends": t["cross_ends_utc"]}.items():
        out(f"    {k:14s} {v.isoformat()} | {to_et(v).strftime('%a %Y-%m-%d %H:%M %Z')}")
    out(f"    dropped: {dropped}")
out.save()
