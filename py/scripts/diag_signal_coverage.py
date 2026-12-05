"""Ground truth for P3 (offline): candle coverage per ticker/resolution, closures lacking data at checkpoints,
what would be fetched, and the 5m-vs-F01 difference at resume for closures with 5m snapshot candles."""
from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd  # noqa: E402
from _diag import Tee  # noqa: E402
from spike import config as sconfig  # noqa: E402
from spike.timeutil import Closure, hl_reference_times  # noqa: E402

from gapguard.build import Ctx  # noqa: E402
from gapguard.data import signals as S  # noqa: E402
from gapguard.data.closures import checkpoints  # noqa: E402

UTC = timezone.utc
out = Tee("signal_coverage")
now = datetime.now(UTC)
ctx = Ctx(now=now, offline=True)
cl = ctx.closures_upto_now
done = [c for c in cl if checkpoints(c)[0]["resume"] <= now]
need = max(checkpoints(c)[0]["resume"] for c in done)
out(f"now {now.isoformat()}  closures complete {len(done)} (last {done[-1].id}), pending {[c.id for c in cl if c not in done]}")
out(f"latest needed checkpoint {need.isoformat()}")
ts = lambda ms: datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d %H:%M")
for tk, coin in sorted(S.coins().items()):
    by = S.all_candles(coin)
    cov = "  ".join(f"{iv}: {len(by[iv])} [{ts(by[iv][0]['t'])} .. {ts(by[iv][-1]['t'])}]" if by[iv] else f"{iv}: none" for iv in ("5m", "1h", "4h"))
    stale = [iv for iv in ("1h", "4h") if by[iv] and (by[iv][-1]["t"] + S.hl.INTERVAL_MS[iv]) / 1000 < need.timestamp()]
    out(f"{tk:5s} {coin:10s} {cov}  would fetch: {stale or '-'}")
    first = datetime.fromtimestamp(by["4h"][0]["t"] / 1000, UTC)
    miss, res = Counter(), Counter()
    for c in done:
        if hl_reference_times(c)["HL_close"] < first:
            continue
        kept, _ = checkpoints(c)
        for k, t in {"close": hl_reference_times(c)["HL_close"], **kept}.items():
            r = S.select_ref(by, t)
            if r is None:
                miss[(c.id, k)] += 1
            else:
                res[r.resolution] += 1
    out(f"       resolutions used {dict(res)}  missing {sorted(miss) or 'none'}")

out("\n5m vs F01 r_hl at resume (closures with 5m snapshots):")
f01 = pd.read_csv(sconfig.DATA / "hl_closures.csv")
for r in f01.itertuples():
    by = S.all_candles(r.coin)
    if not by["5m"]:
        continue
    c = Closure.from_id(r.closure_id)
    kept, _ = checkpoints(c)
    a = S.select_ref(by, hl_reference_times(c)["HL_close"])
    b = S.select_ref(by, kept["resume"])
    if a.resolution == "5m" or b.resolution == "5m":
        new = S.r_k(b.price, a.price)
        out(f"  {r.closure_id} {r.ticker:5s} F01 {r.r_hl:+.6f} ({r.HL_close_res}/{r.HL_resume_res})  5m-rule {new:+.6f} "
            f"({a.resolution}/{b.resolution}, err {a.error_s/60:.0f}/{b.error_s/60:.0f} min)  diff {new - r.r_hl:+.6f}")
out.save()
