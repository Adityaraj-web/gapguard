"""F04 D1 (hard gate) + D3: CRE forwarders and chain selector for Robinhood Chain testnet (46630).

Prints: the forwarder addresses and selector from the CRE CLI JSON (research/spike/data/cre_supported_chains.json)
next to the docs Forwarder Directory (contracts/script/diag/ForwarderDirectory.md); eth_chainId, head block and its
timestamp; per forwarder eth_getCode size and keccak, and typeAndVersion() if it answers; then GATE: PASS|FAIL.
Exits 1 if the MockForwarder has no code or the chain id is not 46630 (F04 §5: that reopens D-010).
Read-only (eth_chainId, eth_blockNumber, eth_getBlockByNumber, eth_getCode, eth_call). Never prints the RPC URL.
Usage: uv run python scripts/diag_cre_forwarder.py
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone

from _diag import Tee
from eth_abi import decode
from eth_utils import keccak, to_checksum_address
from spike import config as sconfig
from spike.chain import rpc as R

from gapguard import paths

NET, CHAIN_ID = "robinhood-testnet", 46630
CLI_JSON = paths.SPIKE / "data" / "cre_supported_chains.json"
DOCS_MD = paths.REPO / "contracts" / "script" / "diag" / "ForwarderDirectory.md"


def docs_table(net: str) -> dict:
    out = {}
    for m in re.finditer(r"^\|\s*([\w-]+)\s*\|\s*(mock|keystone)\s*\|\s*(0x[0-9a-fA-F]{40})\s*\|", DOCS_MD.read_text(), re.M):
        if m.group(1) == net:
            out[m.group(2)] = m.group(3)
    return out


def type_and_version(r: R.RPC, addr: str, block: int) -> str:
    try:
        raw = r.eth_call(addr, "0x" + R.selector("typeAndVersion()").hex(), block)
        return decode(["string"], bytes.fromhex(raw[2:]))[0] if raw and raw != "0x" else "(empty return)"
    except Exception as e:  # noqa: BLE001 - best effort, printed
        return f"(no answer: {str(e)[:80]})"


def main() -> int:
    t = Tee("cre_forwarder")
    cli = next(c for c in json.loads(CLI_JSON.read_text()) if c["chainName"] == NET)
    docs = docs_table(NET)
    t(f"source CLI : {CLI_JSON.relative_to(paths.REPO)} (cre workflow supported-chains --output json, CLI v1.42.0, 2026-12-04)")
    t(f"source docs: {DOCS_MD.relative_to(paths.REPO)}")
    sel = int(cli["chainSelector"])
    t(f"D3 chain selector ({NET}): {sel}  fits uint64: {0 <= sel < 2**64}  (docs page lists no selectors)")
    pairs = {"mock": cli["mockAddress"], "keystone": cli["address"]}
    agree = True
    for role, a in pairs.items():
        d = docs.get(role)
        ok = d is not None and to_checksum_address(a) == to_checksum_address(d)
        agree &= ok
        t(f"{role:8s} CLI {to_checksum_address(a)}  docs {d}  match={ok}")

    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = int(r.call("eth_chainId", [], cache=False), 16)
    head = int(r.call("eth_blockNumber", [], cache=False), 16)
    ts = int(r.call("eth_getBlockByNumber", [hex(head), False], cache=False)["timestamp"], 16)
    t(f"eth_chainId {cid}  head block {head:,}  ts {datetime.fromtimestamp(ts, timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
    sizes = {}
    for role, a in pairs.items():
        code = r.call("eth_getCode", [to_checksum_address(a), hex(head)], cache=False)
        b = bytes.fromhex(code[2:])
        sizes[role] = len(b)
        t(f"{role:8s} {to_checksum_address(a)}  code {len(b)} bytes  keccak {('0x' + keccak(b).hex()) if b else '-'}  "
          f"typeAndVersion: {type_and_version(r, to_checksum_address(a), head) if b else '-'}")
    gate = cid == CHAIN_ID and sizes["mock"] > 0
    if not agree:
        t("NOTE: CLI and docs addresses disagree (record under Deviations)")
    if sizes["keystone"] == 0:
        t("NOTE: KeystoneForwarder has no code (does not gate: deployed workflows need DON access, D-004)")
    t(f"GATE: {'PASS' if gate else 'FAIL'}" + ("" if gate else "  -> stop; this reopens D-010"))
    t.save()
    return 0 if gate else 1


if __name__ == "__main__":
    sys.exit(main())
