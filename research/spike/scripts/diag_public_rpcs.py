"""Diag: keyless Base RPCs. chainId, head, latency, archive eth_call 31+ days back. No getLogs here."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config  # noqa: E402
from spike.chain import rpc as R  # noqa: E402

_diag.start("diag_public_rpcs")
OLD = 48664029  # 2026-07-15, from diag_base_rpc
for url in config.PUBLIC_BASE_RPCS:
    r = R.RPC(url)
    t0 = time.time()
    try:
        cid = r.chain_id(); head = r.block_number(); lat = (time.time() - t0) * 1000 / 2
        try:
            (bn,) = r.call_fn(config.MULTICALL3, "getBlockNumber()", ["uint256"], block=OLD)
            arch = f"archive ok ({bn == OLD})"
        except Exception as e:
            arch = f"archive ERR {str(e)[:120]}"
        print(f"{url}: chainId={cid} head={head} latency~{lat:.0f}ms {arch}")
    except Exception as e:
        print(f"{url}: ERR {str(e)[:200]}")
