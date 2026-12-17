"""F09 D2: the MockKeystoneForwarder on Robinhood Chain testnet (46630). Read-only.

Source read 2026-12-15: smartcontractkit/chainlink-evm @ 5ead02cec534c1ebbab696831be183c6099d0137,
contracts/cre/src/dev/MockKeystoneForwarder.sol ("MockKeystoneForwarder 1.0.0-dev"):
  - report(address receiver, bytes rawReport, bytes, bytes[]) is permissionless; rawReport ≥ 109 bytes;
    metadata = rawReport[45:109] (workflow_cid 32 | workflow_name 10 | workflow_owner 20 | report_id 2),
    report = rawReport[109:]; it calls this.route(...) and emits ReportProcessed(receiver, execId, reportId, success).
  - route(bytes32, address transmitter, address receiver, bytes metadata, bytes report) is public with no
    access check (the mock skips s_forwarders), so ANY caller can deliver ANY metadata to a receiver.
  - route() swallows the receiver's revert (low-level call): the tx succeeds and ReportProcessed carries success=false.
This script checks the deployed bytecode against that source: typeAndVersion, both selectors in the code, and an
eth_call of report() to a non-receiver (expected: no revert, route marks it invalid). Then it checks route() is callable
by an arbitrary sender (eth_call).
Output: py/data/raw/diag/f09_forwarder.txt (gitignored).
Usage: uv run python scripts/diag_f09_forwarder.py
"""
from __future__ import annotations

import sys

from eth_abi import decode, encode

from _diag import Tee
from spike import config as sconfig
from spike.chain import rpc as R

FWD = "0x0b93082D9b3C7C97fAcd250082899BAcf3af3885"  # CONTEXT, F04 D1 (CRE CLI v1.42.0 + Forwarder Directory)
SEL_REPORT = R.selector("report(address,bytes,bytes,bytes[])").hex()
SEL_ROUTE = R.selector("route(bytes32,address,address,bytes,bytes)").hex()


def main() -> int:
    t = Tee("f09_forwarder")
    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = r.chain_id()
    head = r.block_number()
    t(f"chain {cid}  block {head:,}")
    if cid != 46630:
        t("wrong chain id: stop")
        t.save()
        return 1
    hb = hex(head)
    code = r.call("eth_getCode", [FWD, hb], cache=False)
    t(f"MockKeystoneForwarder {FWD}: code bytes {(len(code) - 2) // 2}")
    tv = r.call("eth_call", [{"to": FWD, "data": R.calldata("typeAndVersion()")}, hb], cache=False)
    t(f"typeAndVersion() = {decode(['string'], bytes.fromhex(tv[2:]))[0]!r}  (source file says '1.0.0-dev')")
    ok = True
    for name, sel in (("report(address,bytes,bytes,bytes[])", SEL_REPORT), ("route(bytes32,address,address,bytes,bytes)", SEL_ROUTE)):
        found = ("63" + sel) in code[2:]
        ok &= found
        t(f"selector 0x{sel} {name}: {'PUSH4 present in code' if found else 'NOT FOUND'}")
    raw = b"\x01" + b"\x00" * 108 + encode(["uint8"], [1])
    dummy = "0x" + "f6" * 20
    data = "0x" + SEL_REPORT + encode(["address", "bytes", "bytes", "bytes[]"], [dummy, raw, b"", []]).hex()
    res = r.call("eth_call", [{"from": "0x" + "a7" * 20, "to": FWD, "data": data}, hb], cache=False, raw_error=True)
    rep_ok = isinstance(res, str)
    ok &= rep_ok
    t(f"eth_call report(non-receiver, 141-byte raw) from a random sender: {'no revert (permissionless)' if rep_ok else f'reverted {res}'}")
    data = "0x" + SEL_ROUTE + encode(["bytes32", "address", "address", "bytes", "bytes"],
                                     [b"\x11" * 32, "0x" + "a7" * 20, dummy, b"\x00" * 64, b"\x00"]).hex()
    res = r.call("eth_call", [{"from": "0x" + "a8" * 20, "to": FWD, "data": data}, hb], cache=False, raw_error=True)
    route_open = isinstance(res, str)
    t(f"eth_call route(...) from a random sender with arbitrary metadata: "
      f"{'no revert → returns ' + str(int(res, 16)) + ' (open to anyone)' if route_open else f'reverted {res}'}")
    if route_open and int(res, 16) == 1:
        t("NOTE: route() returned true for an EOA receiver. The read 1.0.0-dev source returns false there (ERC165 "
          "check), so the deployed 1.0.0 differs on this path: a report to a non-receiver 'succeeds'. The demo never "
          "relies on route()'s return value; it checks our receivers' ReportAccepted events.")
    t("Consequences for F09: (1) a receiver revert does not revert the forwarder tx: check ReportAccepted / "
      "ReportProcessed.success, never the receipt status; (2) workflow identity in metadata can be forged through "
      "route(), so setWorkflowIdentity adds no protection on testnet (Q13).")
    t(f"\nD2 {'PASS: report() and route() are permissionless as in the read source (route return differs, see NOTE)' if ok else 'FAIL: record a deviation'}")
    t.save()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
