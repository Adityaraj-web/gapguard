"""F09 D4: the Robinhood Chain testnet block explorer. Read-only HTTP GETs.

Source: docs.robinhood.com/chain/connecting (read 2026-12-15), Block Explorer row: testnet
https://explorer.testnet.chain.robinhood.com (mainnet robinhoodchain.blockscout.com); chain id row: testnet 46630.
Checks the explorer answers, that it is Blockscout (/api/v2), and that the latest block it indexes is close to the
RPC head of chain 46630, so tx links /tx/<hash> resolve. Output: py/data/raw/diag/f09_explorer.txt (gitignored).
Usage: uv run python scripts/diag_f09_explorer.py
"""
from __future__ import annotations

import json
import sys
import urllib.request

from _diag import Tee
from spike import config as sconfig
from spike.chain import rpc as R

EXPLORER = "https://explorer.testnet.chain.robinhood.com"


def get(path: str):
    req = urllib.request.Request(f"{EXPLORER}{path}", headers={"User-Agent": "gapguard-diag"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, resp.read()


def main() -> int:
    t = Tee("f09_explorer")
    st, body = get("/")
    title = body.split(b"<title", 1)[1].split(b">", 1)[1].split(b"</title>", 1)[0].decode() if b"<title" in body else "?"
    t(f"GET / → {st}; title: {title}")
    st, body = get("/api/v2/config/backend-version")
    t(f"GET /api/v2/config/backend-version → {st} {body.decode()[:80]}")
    st, body = get("/api/v2/blocks?type=block")
    items = json.loads(body).get("items", [])
    top = max((int(b["height"]) for b in items), default=0)
    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid, head = r.chain_id(), r.block_number()
    t(f"explorer latest indexed block {top:,}; RPC chain {cid} head {head:,}; lag {head - top:,} blocks")
    ok = cid == 46630 and "Blockscout" in title and 0 <= head - top < 50_000
    t(f"\nD4 {'PASS' if ok else 'FAIL'}: tx links {EXPLORER}/tx/<hash>, addresses {EXPLORER}/address/<addr>")
    t.save()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
