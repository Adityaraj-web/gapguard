"""F09 D1: do the Robinhood testnet faucet stock tokens (TSLA, AMZN) behave like plain ERC-20s?

Read-only on 46630. Reads code size, name, symbol, decimals and totalSupply. Then, using eth_call with a state override
(nothing is sent), it:
  1. finds the balanceOf mapping slot (plain slots 0..20, then the OpenZeppelin v5 ERC20 namespaced slot);
  2. gives a fresh address A a balance and simulates transfer(A → B);
  3. gives A a balance plus an allowance for spender S and simulates transferFrom(A → S) called by S, as the market's
     depositCollateral does.
A revert or a false return means an allowlist, compliance hook or pause: stop F09 and record it (spec §6).
Never prints the RPC URL. Output: py/data/raw/diag/f09_faucet_tokens.txt (gitignored).
Usage: uv run python scripts/diag_f09_faucet_tokens.py
"""
from __future__ import annotations

import json
import sys

from eth_abi import decode, encode
from eth_utils import keccak

from _diag import Tee
from gapguard import paths
from spike import config as sconfig
from spike.chain import rpc as R

OZ5_ERC20 = int("52c63247e1f47db19d5ce0460030c497f067ca4cebf71ba98eeadabe20bace00", 16)  # ERC20Storage, OZ v5
A = "0x" + "a1" * 20
B = "0x" + "b2" * 20
S = "0x" + "c3" * 20
AMT = 10**18


def map_slot(key: str, slot: int) -> str:
    return "0x" + keccak(encode(["address", "uint256"], [key, slot])).hex()


def map2_slot(k1: str, k2: str, slot: int) -> str:
    inner = keccak(encode(["address", "uint256"], [k1, slot]))
    return "0x" + keccak(encode(["address"], [k2]) + inner).hex()


def word(v: int) -> str:
    return "0x" + v.to_bytes(32, "big").hex()


def main() -> int:
    t = Tee("f09_faucet_tokens")
    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = r.chain_id()
    head = r.block_number()
    blk = r.block(head)
    t(f"chain {cid}  block {head:,}  ts {int(blk['timestamp'], 16)}")
    if cid != 46630:
        t("wrong chain id: stop")
        t.save()
        return 1
    addrs = json.loads((paths.REPO / "research/spike/config/addresses.json").read_text())
    toks = {}
    for k, v in addrs.items():
        if isinstance(v, dict) and str(v.get("chain", "")) in ("46630", "robinhood-testnet") or "faucet" in k.lower():
            toks[k] = v
    tsla = "0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E"
    amzn = "0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02"
    t(f"addresses.json entries mentioning the faucet / 46630: {sorted(toks)}")
    bad = 0
    for name, tok in (("TSLA", tsla), ("AMZN", amzn)):
        hb = hex(head)

        def call(data, frm=None, override=None):
            tx = {"to": tok, "data": data}
            if frm:
                tx["from"] = frm
            params = [tx, hb] + ([override] if override else [])
            return r.call("eth_call", params, cache=False, raw_error=True)

        code = r.call("eth_getCode", [tok, hb], cache=False)
        t(f"\n{name} {tok}: code bytes {(len(code) - 2) // 2}")
        for sig, typ in (("name()", "string"), ("symbol()", "string"), ("decimals()", "uint8"), ("totalSupply()", "uint256")):
            res = call(R.calldata(sig))
            val = decode([typ], bytes.fromhex(res[2:]))[0] if isinstance(res, str) else res
            t(f"  {sig} = {val}")
        slot = None
        for cand in list(range(21)) + [OZ5_ERC20]:
            ov = {tok: {"stateDiff": {map_slot(A, cand): word(AMT)}}}
            res = call(R.calldata("balanceOf(address)", ["address"], [A]), override=ov)
            if isinstance(res, str) and int(res, 16) == AMT:
                slot = cand
                break
        t(f"  balanceOf slot: {slot if slot is None or slot < 100 else hex(slot)}")
        if slot is None:
            t("  STOP: balance slot not found; cannot simulate transfers")
            bad += 1
            continue
        allow_slot = slot + 1
        ov = {tok: {"stateDiff": {map_slot(A, slot): word(AMT)}}}
        res = call(R.calldata("transfer(address,uint256)", ["address", "uint256"], [B, AMT // 2]), frm=A, override=ov)
        ok1 = isinstance(res, str) and int(res or "0x0", 16) == 1
        t(f"  transfer(A→B, 0.5) from fresh A: {'OK (returns true)' if ok1 else f'FAILED {res}'}")
        ov = {tok: {"stateDiff": {map_slot(A, slot): word(AMT), map2_slot(A, S, allow_slot): word(AMT)}}}
        res = call(R.calldata("allowance(address,address)", ["address", "address"], [A, S]), override=ov)
        allow_ok = isinstance(res, str) and int(res, 16) == AMT
        t(f"  allowance slot {allow_slot if allow_slot < 100 else hex(allow_slot)} probe: {'OK' if allow_ok else f'not matched {res}'}")
        res = call(R.calldata("transferFrom(address,address,uint256)", ["address", "address", "uint256"], [A, S, AMT]),
                   frm=S, override=ov)
        ok2 = allow_ok and isinstance(res, str) and int(res or "0x0", 16) == 1
        t(f"  transferFrom(A→S, 1.0) by S: {'OK (returns true)' if ok2 else f'FAILED {res}'}")
        res = call(R.calldata("approve(address,uint256)", ["address", "uint256"], [S, AMT]), frm=A)
        ok3 = isinstance(res, str) and int(res or "0x0", 16) == 1
        t(f"  approve(S) from fresh A: {'OK' if ok3 else f'FAILED {res}'}")
        bad += not (ok1 and ok2 and ok3)
    t(f"\nD1 {'PASS: plain ERC-20 behaviour for fresh addresses' if not bad else f'FAIL ({bad}): stop F09 and record'}")
    t.save()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
