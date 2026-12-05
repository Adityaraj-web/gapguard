"""Ground truth for P6: quoter code at launch and at the earliest point; the 8-size grid for NVDAc and AAPLc at block
64,048,622 on F01's best venue, compared with F01 exit_depth_best.csv at 50k/250k/1M (same calls, so they must match
exactly). Read-only archive eth_call."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd  # noqa: E402
from _diag import Tee  # noqa: E402
from spike import config as sconfig  # noqa: E402
from spike import depth as sd  # noqa: E402
from spike.timeutil import Closure, boundaries, et  # noqa: E402

from gapguard import io, paths  # noqa: E402
from gapguard.data import depth as P  # noqa: E402
from gapguard.data import oracle_reopen as O  # noqa: E402

out = Tee("depth_grid")
rpc = io.base_rpc()
f = io.finder(rpc)
A = sd.addrs()
sizes = json.loads((paths.CONFIG / "params.json").read_text())["depth_sizes_usd"]
oracle, rid = O.oracle_address(), dict(O.tokens())
quoters = {k: A[k] for k in A if "quoter" in k or k == "aerodrome_router"}
b_launch = f.block_at(int(et(date(2026, 9, 25), 20).timestamp()))
b_first = f.block_at(int(boundaries(Closure.from_id("2026-09-25_2026-09-28"))["pre_resume"].timestamp()))
for label, b in (("launch 2026-09-25 20:00 ET", b_launch), ("first pre_resume 2026-09-27 19:55 ET", b_first), ("S4 point", 64048622)):
    out(f"\n== quoter code at {label}: block {b} ts {O.iso(rpc.block_ts(b))}")
    for k, a in quoters.items():
        out(f"   {k:30s} {a}  code {'yes' if P.has_code(rpc, a, b) else 'NO'}")
f01 = pd.read_csv(sconfig.DATA / "exit_depth_best.csv")
f01 = f01[f01.point == "sunday_1955_ET"]
blk = 64048622
for sym in ("NVDAc", "AAPLc"):
    row = f01[f01.token == sym].iloc[0]
    pool = next(p for p in sd.discover(rpc, A, A[sym], A["USDC"], blk) if p["venue"] == row.venue)
    px = P.oracle_price(rpc, oracle, rid[sym], blk)
    out(f"\n== {sym} grid at block {blk} on {row.venue} {pool['pool']}  oracle {px}  (F01 oracle {row.oracle_price})")
    rows = P.curve(rpc, A, pool, A[sym], A["USDC"], px, 8, sizes, blk)
    out(f"   ref {rows[0]['ref_price']!r}  (F01 ref {row.ref_price!r})")
    out(f"   {'size':>9s} {'amount_in':>16s} {'out_usdc':>16s} {'slippage':>10s} note   | F01 out / slippage / diff")
    for r in rows:
        g = f01[(f01.token == sym) & (f01.size_usd == r["size_usd"])]
        cmp = (f"| {g.out.iloc[0]:.6f} / {g.slippage.iloc[0]:.6f} / diff {r['out_usdc'] - g.out.iloc[0]:+.6f}" if len(g) else "")
        out(f"   {r['size_usd']:>9,} {r['amount_in']:>16.8f} {r['out_usdc']:>16.6f} {r['slippage']:>10.6f} {r['note'] or '-':6s} {cmp}")
f.save(); rpc.save_headers()
out(f"\nlive requests {dict(rpc.live_methods)}  live CU {rpc.cu_live:,}")
out.save()
