"""F09 D3: gas price and the Arbitrum L1 surcharge on Robinhood Chain testnet (46630). Read-only.

Prints eth_gasPrice, the latest block's baseFeePerGas, ArbGasInfo (0x…6c) getPricesInWei() and getL1BaseFeeEstimate(),
and eth_estimateGas for a plain 1-wei transfer from a fresh address (with a state-override balance). On Nitro the
estimate includes the L1 posting cost expressed in L2 gas, so estimate − 21,000 is the L1 surcharge for a minimal tx.
Anvil gas never includes it (gapguard.demo.gas adds it per tx, scaled by calldata size).
Output: py/data/raw/diag/f09_gas.txt and f09_gas.json (gitignored), read by `gg demo budget`.
Usage: uv run python scripts/diag_f09_gas.py
"""
from __future__ import annotations

import json
import sys

from eth_abi import decode

from _diag import Tee
from gapguard import paths
from spike import config as sconfig
from spike.chain import rpc as R

ARB_GAS_INFO = "0x000000000000000000000000000000000000006C"
FRESH = "0x" + "d4" * 20
TO = "0x" + "e5" * 20


def main() -> int:
    t = Tee("f09_gas")
    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = r.chain_id()
    if cid != 46630:
        t(f"chain {cid}: not 46630, stop")
        t.save()
        return 1
    head = r.block_number()
    blk = r.call("eth_getBlockByNumber", [hex(head), False], cache=False)
    ts = int(blk["timestamp"], 16)
    gp = int(r.call("eth_gasPrice", [], cache=False), 16)
    base = int(blk.get("baseFeePerGas", "0x0"), 16)
    t(f"chain {cid}  block {head:,}  ts {ts}")
    t(f"eth_gasPrice {gp:,} wei ({gp / 1e9:.6f} gwei)   baseFeePerGas {base:,} wei")
    res = r.call("eth_call", [{"to": ARB_GAS_INFO, "data": R.calldata("getPricesInWei()")}, hex(head)], cache=False)
    prices = decode(["uint256"] * 6, bytes.fromhex(res[2:]))
    names = ["perL2Tx", "perL1CalldataByte", "perStorageAllocation", "perArbGasBase", "perArbGasCongestion", "perArbGasTotal"]
    for n, v in zip(names, prices):
        t(f"ArbGasInfo.getPricesInWei {n:<22} {v:,}")
    l1 = int(r.call("eth_call", [{"to": ARB_GAS_INFO, "data": R.calldata("getL1BaseFeeEstimate()")}, hex(head)],
                    cache=False), 16)
    t(f"ArbGasInfo.getL1BaseFeeEstimate {l1:,} wei")
    ov = {FRESH: {"balance": hex(10**18)}}
    est = int(r.call("eth_estimateGas", [{"from": FRESH, "to": TO, "value": "0x1"}, "latest", ov], cache=False), 16)
    surcharge = est - 21_000
    t(f"eth_estimateGas plain transfer: {est:,} gas  → L1 surcharge {surcharge:,} L2 gas for a minimal tx")
    per_byte_l2 = prices[1] / gp if gp else 0.0
    t(f"L1 cost per calldata byte in L2 gas ≈ perL1CalldataByte / gasPrice = {per_byte_l2:.2f}")
    out = {"chain_id": cid, "block": head, "timestamp": ts, "gas_price_wei": gp, "base_fee_wei": base,
           "prices_in_wei": dict(zip(names, prices)), "l1_base_fee_estimate_wei": l1,
           "estimate_plain_transfer": est, "l1_surcharge_min_tx": surcharge, "l1_gas_per_calldata_byte": per_byte_l2}
    p = paths.RAW / "diag" / "f09_gas.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1) + "\n")
    t.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
