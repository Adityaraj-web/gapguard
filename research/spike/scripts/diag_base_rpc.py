"""Diag: Base RPC (Alchemy). chainId, head, block times around Denim, archive call, Multicall3, asset transfers."""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config  # noqa: E402
from spike.chain import rpc as R  # noqa: E402

_diag.start("diag_base_rpc")
r = R.base()
print("host:", config.host_of(r.url))
print("chainId:", r.chain_id())
head = r.block_number()
hts = int(r.block("latest")["timestamp"], 16)
print(f"head={head} ts={hts} ({datetime.fromtimestamp(hts, timezone.utc).isoformat()})")
iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()
now12 = [r.block_ts(head - 20 + i) for i in range(12)]
print("12 recent header ts:", now12, "diffs:", [b - a for a, b in zip(now12, now12[1:])])
old = head - int(40 * 86400 / 0.2)  # rough guess, ~well before Denim
old12 = [r.block_ts(old + i) for i in range(12)]
print(f"12 header ts at {old} ({iso(old12[0])}):", "diffs:", [b - a for a, b in zip(old12, old12[1:])])

# archive eth_call at head - 31 days (by timestamp, bracket by a rough guess then verified)
target = hts - 31 * 86400
guess = old
print(f"block {guess} ts={iso(r.block_ts(guess))} (should be >31 d old: {hts - r.block_ts(guess) > 31*86400})")
code = r.code(config.MULTICALL3, guess)
print(f"Multicall3 code size at {guess}: {(len(code) - 2) // 2} bytes")
(bn,) = r.call_fn(config.MULTICALL3, "getBlockNumber()", ["uint256"], block=guess)
print(f"Multicall3.getBlockNumber() at {guess} -> {bn} (match={bn == guess})")

# Denim switch: first n where ts(n+50)-ts(n) < 50
lo, hi = old, head - 100
assert r.block_ts(lo + 50) - r.block_ts(lo) >= 50
while hi - lo > 1:
    mid = (lo + hi) // 2
    if r.block_ts(mid + 50) - r.block_ts(mid) < 50:
        hi = mid
    else:
        lo = mid
# refine: first block whose successor gap is < 2s region
seq = [(n, r.block_ts(n)) for n in range(hi - 5, hi + 60)]
gaps = [(n2, t2 - t1) for (n1, t1), (n2, t2) in zip(seq, seq[1:])]
print("around switch (block, dt):", gaps[:12])
r.save_headers()

tr = r.call("alchemy_getAssetTransfers", [{"fromBlock": hex(head - 1000), "toBlock": "latest",
          "contractAddresses": ["0xb20000000000000000000078ee7ce2fE4908108C"], "category": ["erc20"],
          "maxCount": "0x3e8", "order": "asc", "withMetadata": False}], cache=False)
print(f"alchemy_getAssetTransfers NVDAc last 1000 blocks: n={len(tr['transfers'])} pageKey={'yes' if tr.get('pageKey') else 'no'}")
print("CU used this diag (est):", r.cu, dict(r.methods))
