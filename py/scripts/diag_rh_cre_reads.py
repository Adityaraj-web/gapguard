"""F07 G8 + G9: read facts on Robinhood Chain testnet (46630) that size the CRE keeper's reads.

G8: does Multicall3 (0xcA11bde05977b3631167028862bE2a173976CA11, github.com/mds1/multicall3) have code on 46630?
    Prints the code size and the result of getBlockNumber() through it.
G9: finality lag: timestamps of the "finalized", "safe" and "latest" blocks, 3 samples 20 s apart.
Read-only. Never prints the RPC URL. Output also goes to py/data/raw/diag/rh_cre_reads.txt (gitignored).
Usage: uv run python scripts/diag_rh_cre_reads.py
"""
from __future__ import annotations

import sys
import time
from datetime import datetime, timezone

from _diag import Tee
from spike import config as sconfig
from spike.chain import rpc as R

MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"


def iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> int:
    t = Tee("rh_cre_reads")
    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = int(r.call("eth_chainId", [], cache=False), 16)
    head = int(r.call("eth_blockNumber", [], cache=False), 16)
    t(f"chain {cid}  head {head:,}")
    if cid != 46630:
        t("wrong chain id: stop")
        t.save()
        return 1
    code = r.call("eth_getCode", [MULTICALL3, hex(head)], cache=False)
    n = (len(code) - 2) // 2
    t(f"G8 Multicall3 {MULTICALL3} code bytes at block {head:,}: {n}")
    if n > 0:
        out = r.call("eth_call", [{"to": MULTICALL3, "data": "0x42cbb15c"}, hex(head)], cache=False)  # getBlockNumber()
        t(f"G8 Multicall3.getBlockNumber() = {int(out, 16):,}")
    t("G9 sample | latest (block, ts) | safe | finalized | lag latest-finalized (s)")
    for i in range(3):
        row = {}
        for tag in ("latest", "safe", "finalized"):
            b = r.call("eth_getBlockByNumber", [tag, False], cache=False, raw_error=True)
            if not isinstance(b, dict) or "number" not in b:
                row[tag] = None
                continue
            row[tag] = (int(b["number"], 16), int(b["timestamp"], 16))
        fmt = lambda v: "n/a" if v is None else f"{v[0]:,} {iso(v[1])}"  # noqa: E731
        lag = "n/a" if not row["latest"] or not row["finalized"] else row["latest"][1] - row["finalized"][1]
        t(f"G9 {i} | {fmt(row['latest'])} | {fmt(row['safe'])} | {fmt(row['finalized'])} | {lag}")
        if i < 2:
            time.sleep(20)
    t.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
