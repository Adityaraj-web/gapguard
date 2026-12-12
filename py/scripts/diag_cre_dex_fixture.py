"""F07 T-D1: ground truth for the CRE workflow's DEX price D (8 decimals) from an Aero CL pool's slot0 on Base.

For each c-token's Aero CL ts10 pool (py/config/addresses.json) at one archive block, reads token0/token1, their
decimals and slot0's sqrtPriceX96, then computes with exact Fractions:
  price = gapguard.data.dex.price_from_sqrt(sqrtP, dec0, dec1, base_is_token0)   (F02's float, for reference)
  D     = floor(price_exact * 10^8)                                             (what the workflow must produce)
Writes cre/gapguard-workflow/test/fixtures/dex_slot0.json (block, timestamp, per pool: sqrtPriceX96, decimals, D).
Read-only archive eth_call; never prints the RPC URL.
Usage: uv run python scripts/diag_cre_dex_fixture.py [--block N]
"""
from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from math import floor

from _diag import Tee
from spike.chain import rpc as R

from gapguard import paths
from gapguard.data.dex import price_from_sqrt

USDC = "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913"
TICKERS = ["AAPL", "AMZN", "GOOGL", "META", "MSFT", "NVDA", "TSLA"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--block", type=int, default=67074121)  # last block of py/config price_source verification range
    a = ap.parse_args()
    t = Tee("cre_dex_fixture")
    rpc = R.base()
    addrs = json.loads((paths.PY / "config" / "addresses.json").read_text())
    blk = a.block
    ts = rpc.block_ts(blk)
    t(f"chain {rpc.chain_id()} block {blk:,} ts {ts}")
    out = {"source": "py/scripts/diag_cre_dex_fixture.py", "chain": 8453, "block": blk, "timestamp": ts, "pools": []}
    for tk in TICKERS:
        pool = addrs[f"pool_{tk}c_aero_cl_ts10"]["address"]
        t0 = rpc.call_fn(pool, "token0()", ["address"], block=blk)[0].lower()
        t1 = rpc.call_fn(pool, "token1()", ["address"], block=blk)[0].lower()
        d0 = rpc.call_fn(t0, "decimals()", ["uint8"], block=blk)[0]
        d1 = rpc.call_fn(t1, "decimals()", ["uint8"], block=blk)[0]
        raw = bytes.fromhex(rpc.eth_call(pool, R.calldata("slot0()"), blk)[2:])
        sp = int.from_bytes(raw[:32], "big")
        base_is_token0 = t0 != USDC
        p_exact = Fraction(sp * sp, 2 ** 192) * Fraction(10 ** d0, 10 ** d1)
        p_exact = p_exact if base_is_token0 else 1 / p_exact
        D = floor(p_exact * 10 ** 8)
        pf = price_from_sqrt(sp, d0, d1, base_is_token0)
        t(f"{tk}c pool {pool} token0 {'USDC' if t0 == USDC else t0} dec {d0}/{d1} sqrtPriceX96 {sp} price {pf:.8f} D {D}")
        out["pools"].append({"ticker": tk, "pool": pool, "token0IsUsdc": t0 == USDC, "dec0": d0, "dec1": d1,
                             "sqrtPriceX96": str(sp), "priceFloat": pf, "D": str(D)})
    dest = paths.REPO / "cre" / "gapguard-workflow" / "test" / "fixtures" / "dex_slot0.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1) + "\n")
    t(f"wrote {dest.relative_to(paths.REPO)}")
    t.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
