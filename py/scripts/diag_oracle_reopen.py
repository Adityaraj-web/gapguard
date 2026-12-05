"""Ground truth for P4: reopen search on 2026-11-27_30 (also in F01 S6) and 2026-10-02_05 (early), with every probe
for AAPLc, compared with F01 S6. Read-only archive eth_call."""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pandas as pd  # noqa: E402
from _diag import Tee  # noqa: E402
from spike import config as sconfig  # noqa: E402
from spike.timeutil import Closure  # noqa: E402

from gapguard import io  # noqa: E402
from gapguard.data import oracle_reopen as O  # noqa: E402

out = Tee("oracle_reopen")
now = datetime.now(timezone.utc)
rpc = io.base_rpc()
f = io.finder(rpc)
toks = O.tokens()
oracle = O.oracle_address()
out(f"rpc host {sconfig.host_of(rpc.url)}  head {f.head}  oracle {oracle}  tokens {toks}")
s6 = pd.read_csv(sconfig.DATA / "oracle_freeze_summary.csv")


def probe(sym, b, ts, u):
    if sym == "AAPLc":
        out(f"    probe AAPLc block {b} ts {O.iso(ts)} updatedAt {O.iso(u[3])} round {u[0]} answer {u[1] / 1e8}")


for cid in ("2026-11-27_2026-11-30", "2026-10-02_2026-10-05"):
    c = Closure.from_id(cid)
    out(f"\n== {cid}")
    rows = O.closure_rows(rpc, f, c, toks, oracle, now, on_probe=probe)
    for r in rows:
        out(f"  {r['token']:6s} src {r['source']} '{r['source_description']}' dec {r['decimals']}")
        out(f"         pre  block {r['pre_block']} ({r['pre_block_ts']}) updatedAt {r['pre_updated_at']} ({r['pre_hours_before_freeze']:.2f} h before freeze) answer {r['pre_answer']}")
        out(f"         at resume-1 block {r['at_resume_block']} ({r['at_resume_block_ts']}) updatedAt {r['at_resume_updated_at']} inside_freeze={r['update_inside_freeze']}")
        out(f"         post block {r['post_block']} ({r['post_block_ts']}) updatedAt {r['post_updated_at']} answer {r['post_answer']} "
            f"min_after_resume {r['min_after_resume']} j {r['j']:+.5%} ts_matches {r['ts_matches']} probes {r['probes']} {r['note']}")
        m = s6[(s6.closure_id == cid) & (s6.token == r["token"])]
        if len(m):
            m = m.iloc[0]
            out(f"         F01 S6: first_update_after_resume_min {m.first_update_after_resume_min}  reopen_jump {m.reopen_jump:+.5%}  "
                f"P4 <= S6: {r['min_after_resume'] <= m.first_update_after_resume_min + 1e-9}")
out(f"\nlive requests {dict(rpc.live_methods)}  live CU {rpc.cu_live:,}  (incl. cache hits {rpc.cu:,})")
f.save(); rpc.save_headers()
out.save()
