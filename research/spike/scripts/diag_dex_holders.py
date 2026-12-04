"""Diag: which contracts hold the most of each c-token among recent transfer counterparties (find the real venues)."""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config  # noqa: E402
from spike.chain import rpc as R  # noqa: E402

_diag.start("diag_dex_holders")
A = json.loads((config.CONFIG / "addresses.json").read_text())
r = R.base()
head = r.block_number()
for tk in ("NVDAc", "GOOGLc"):
    tok = A[tk]["address"]
    dec = r.call_fn(tok, "decimals()", ["uint8"], block=head)[0]
    tr = r.call("alchemy_getAssetTransfers", [{"fromBlock": hex(head - 300_000), "toBlock": hex(head), "contractAddresses": [tok],
               "category": ["erc20"], "maxCount": "0x3e8", "order": "desc", "withMetadata": False}], cache=False)["transfers"]
    cp = Counter()
    for t in tr:
        cp[t["from"]] += 1
        cp[t["to"]] += 1
    rows = []
    for a, n in cp.most_common(40):
        code = r.code(a, head)
        if len(code) <= 2:
            continue
        bal = r.call_fn(tok, "balanceOf(address)", ["uint256"], ["address"], [a], block=head)[0] / 10**dec
        info = []
        for sig, out in (("token0()", ["address"]), ("token1()", ["address"]), ("factory()", ["address"]), ("tickSpacing()", ["int24"]), ("fee()", ["uint24"])):
            try:
                info.append(f"{sig[:-2]}={r.call_fn(a, sig, out, block=head)[0]}")
            except Exception:
                pass
        rows.append((bal, a, n, " ".join(info)))
    print(f"\n{tk}: {len(tr)} transfers in last ~300k blocks")
    for bal, a, n, info in sorted(rows, reverse=True)[:12]:
        print(f"  {a} bal={bal:,.2f} transfers={n} {info}")
