"""F09 diagnostic (read-only on 46630; no sends): the L1 (parent-chain posting) component of every demo transaction.

Robinhood Chain testnet is an Arbitrum Orbit chain. eth_estimateGas there returns L2 execution gas + the L1 posting
cost converted to L2 gas units (posterCost / L2 basefee); the L1 part moves with the chain's L1 price per byte.
This script prices each transaction's calldata with NodeInterface.gasEstimateL1Component (0x…C8, eth_call only):

- inputs: py/demo/runs/anvil/calldata.json (`gapguard.demo.l1`): the calldata of all 248 dry-run transactions, with
  the Anvil execution gas from the committed txs.json files;
- chain facts: ArbOS version (ArbSys 0x64), gas accounting params and L1 pricing (ArbGasInfo 0x6c).

Writes data/raw/diag/f09_l1gas.json (gitignored). The RPC URL is never printed.
Run: set -a && . ../.env && set +a && uv run python scripts/diag_f09_l1gas.py [--block N] (historical: eth_call at N)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from eth_abi import decode, encode
from eth_utils import keccak

from gapguard import paths
from gapguard.demo import chain as CH
from gapguard.demo import l1 as L1

NODE_INTERFACE = "0x00000000000000000000000000000000000000C8"
ARBSYS = "0x0000000000000000000000000000000000000064"
ARBGASINFO = "0x000000000000000000000000000000000000006C"
OUT = paths.DATA / "raw" / "diag" / "f09_l1gas.json"


def sel(sig: str) -> str:
    return "0x" + keccak(text=sig)[:4].hex()


def l1_component(rpc: CH.Rpc, to: str | None, create: bool, data: str, block: str) -> dict:
    cd = sel("gasEstimateL1Component(address,bool,bytes)") + encode(
        ["address", "bool", "bytes"], [to or "0x" + "00" * 20, create, bytes.fromhex(data[2:])]).hex()
    r = rpc.call("eth_call", [{"to": NODE_INTERFACE, "data": cd}, block])
    g, base, l1 = decode(["uint64", "uint256", "uint256"], bytes.fromhex(r[2:]))
    return {"l1_gas": g, "basefee": base, "l1BaseFeeEstimate": l1}


def chain_facts(rpc: CH.Rpc, block: str) -> dict:
    c = lambda to, sig: rpc.call("eth_call", [{"to": to, "data": sel(sig)}, block])   # noqa: E731
    v = int(c(ARBSYS, "arbOSVersion()"), 16)
    out = {"arbOSVersion_raw": v, "arbOS": v - 55}
    sp, pool, maxtx = decode(["uint256", "uint256", "uint256"], bytes.fromhex(c(ARBGASINFO, "getGasAccountingParams()")[2:]))
    out["getGasAccountingParams"] = {"speedLimitPerSecond": sp, "gasPoolMax_or_blockLimit": pool, "maxTxGasLimit": maxtx}
    for name, sig, n in (("getMaxTxGasLimit", "getMaxTxGasLimit()", 1), ("getMaxBlockGasLimit", "getMaxBlockGasLimit()", 1),
                         ("getL1BaseFeeEstimate", "getL1BaseFeeEstimate()", 1),
                         ("getPricesInWei", "getPricesInWei()", 6)):
        try:
            vals = decode(["uint256"] * n, bytes.fromhex(c(ARBGASINFO, sig)[2:]))
            out[name] = vals[0] if n == 1 else dict(zip(("perL2Tx", "perL1CalldataByte", "perStorageAllocation",
                                                          "perArbGasBase", "perArbGasCongestion", "perArbGasTotal"), vals))
        except (CH.RpcError, Exception) as e:   # older ArbOS: the getter does not exist
            out[name] = f"unavailable ({type(e).__name__})"
    return out


def main() -> int:
    url = os.environ.get("RH_TESTNET_RPC_URL") or ""
    if not url:
        print("RH_TESTNET_RPC_URL is not set"); return 2
    rpc = CH.Rpc(url)
    CH.guard_testnet(url, rpc.client(), rpc.chain_id())
    at = sys.argv[sys.argv.index("--block") + 1] if "--block" in sys.argv else "latest"
    b = rpc.block(at if at == "latest" else int(at))
    blk = hex(int(b["number"], 16))
    gp = rpc.gas_price()
    print(f"chain 46630  block {int(blk, 16):,}  ts {int(b['timestamp'], 16)}  gasPrice {gp} wei")
    facts = chain_facts(rpc, blk)
    print("chain facts:", json.dumps(facts))
    pr = L1.Pricer(rpc, block=blk)
    rows = [{**r, "bytes": (len(r["input"]) - 2) // 2, "fn": "CREATE" if r["create"] else r["input"][:10]}
            for r in L1.costs(L1.transactions(), pr)]
    rows = [{k: r[k] for k in ("hash", "run", "step", "role", "fn", "create", "source", "bytes", "anvil_gas", "l1_gas",
                               "total")} for r in rows]
    # plain value transfer (no calldata) for reference
    ref = l1_component(rpc, "0x" + "00" * 19 + "01", False, "0x", blk)
    print(f"\nplain transfer: L1 gas {ref['l1_gas']:,} (basefee {ref['basefee']}, l1BaseFeeEstimate {ref['l1BaseFeeEstimate']})\n")
    print(f"{'step':52s} {"fn":10s} {'bytes':>6s} {'anvil':>11s} {'L1':>11s} {'total':>11s}")
    for r in rows:
        print(f"{r['step'][:52]:52s} {r["fn"]:10s} {r['bytes']:6d} {r['anvil_gas'] or 0:11,d} {r['l1_gas']:11,d} {r['total']:11,d}")
    big = [r for r in rows if r["anvil_gas"] and r["total"] > 32_000_000]
    print(f"\n{len(rows)} transactions priced; total > 32M: {[(r['fn'] or r['step'])[:40] for r in big]}")
    print(f"max anvil (execution) gas of any tx: {max(r['anvil_gas'] or 0 for r in rows):,}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = OUT if at == "latest" else OUT.with_name(f"f09_l1gas_{int(blk, 16)}.json")
    out.write_text(json.dumps({"block": int(blk, 16), "timestamp": int(b["timestamp"], 16), "gas_price_wei": gp,
                               "chain_facts": facts, "plain_transfer": ref, "rows": rows}, indent=1) + "\n")
    print(f"wrote {out.relative_to(paths.PY)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
