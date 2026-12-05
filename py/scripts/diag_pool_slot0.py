"""Ground truth for P5: for NVDAc and AAPLc at the S4 point (block 64,048,622) and at the 2026-10-02_05 pre_resume
block (before the Aero CLFactory was deployed): discovered direct USDC pools, token0/1, on-chain decimals, raw slot0
length, sqrtPriceX96, the derived price vs the oracle price vs the $100-quote price. Read-only archive eth_call."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from _diag import Tee  # noqa: E402
from spike import depth  # noqa: E402
from spike.timeutil import Closure, boundaries  # noqa: E402

from gapguard import io  # noqa: E402
from gapguard.data import dex as D  # noqa: E402
from gapguard.data import oracle_reopen as O  # noqa: E402

out = Tee("pool_slot0")
rpc = io.base_rpc()
f = io.finder(rpc)
A = depth.addrs()
usdc = A["USDC"]
oracle = O.oracle_address()
rid = dict(O.tokens())
early = f.block_at(int(boundaries(Closure.from_id("2026-10-02_2026-10-05"))["pre_resume"].timestamp()))
out(f"usdc decimals {D.decimals(rpc, usdc, 64048622)}")
for label, blk in (("S4 sunday 2026-11-29 19:55 ET", 64048622), ("2026-10-02_05 pre_resume", early)):
    out(f"\n== {label}: block {blk} ts {O.iso(rpc.block_ts(blk))}")
    for sym in ("NVDAc", "AAPLc"):
        tok = A[sym]
        (px,) = rpc.call_fn(oracle, "getReservePrice(uint256)", ["uint256"], ["uint256"], [rid[sym]], block=blk)
        px = px / 1e8
        dec = D.decimals(rpc, tok, blk)
        pools = depth.discover(rpc, A, tok, usdc, blk)
        out(f"  {sym} token {tok} decimals {dec} oracle {px:.6f}  pools found {len(pools)}")
        for p in pools:
            st = D.pool_price(rpc, A, p, tok, blk)
            a100 = int(100 / px * 10**dec)
            o100 = depth.quote(rpc, A, p, tok, usdc, a100, blk)
            q = (o100 / 1e6) / (a100 / 10**dec) if o100 else None
            extra = (f"slot0 bytes {st['slot0_len']} sqrtPriceX96 {st['sqrt_price_x96']}" if "sqrt_price_x96" in st
                     else f"reserves {st['reserve0']} / {st['reserve1']}")
            out(f"    {p['venue']:28s} {p['pool']}  {st['method']}  token0 {st['token0'][:10]}.. (dec {st['dec0']}) "
                f"token1 {st['token1'][:10]}.. (dec {st['dec1']})  base_is_token0 {st['base_is_token0']}")
            out(f"      {extra}")
            out(f"      spot {st['price']:.6f}  vs oracle {st['price'] / px - 1:+.4%}  $100 quote {q if q is None else round(q, 6)}"
                f"{'' if q is None else f'  spot vs quote {st['price'] / q - 1:+.4%}'}")
f.save(); rpc.save_headers()
out(f"\nlive requests {dict(rpc.live_methods)}  live CU {rpc.cu_live:,}")
out.save()
