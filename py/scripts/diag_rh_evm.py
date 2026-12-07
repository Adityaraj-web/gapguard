"""F04 D2: which evm_version Robinhood Chain testnet (46630) accepts.

For each candidate, compiles one tiny contract whose constructor uses that fork's feature, with the solc pinned for
contracts/ (0.8.39), and runs its creation code with eth_call (no `to`, no transaction) at the head block:
  cancun: TSTORE/TLOAD + MCOPY
  prague: staticcall to the BLS12-381 G1ADD precompile (0x0b) on inf + inf, requiring success and 128 bytes back
  osaka : CLZ opcode, requiring clz(1) == 255
Prints: version | compiled | eth_call ok/revert | returned runtime bytes, the block, a negative control (0xfe must
revert), then CHOSEN evm_version.
Read-only. Never prints the RPC URL. Build files go to py/data/raw/diag/rh_evm/ (gitignored).
Usage: uv run python scripts/diag_rh_evm.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone

from _diag import Tee
from spike import config as sconfig
from spike.chain import rpc as R

from gapguard import paths

SOLC = "0.8.39"
BODY = {
    "cancun": "tstore(0, 1) if iszero(eq(tload(0), 1)) { revert(0, 0) } "
              "mstore(0, 7) mcopy(32, 0, 32) if iszero(eq(mload(32), 7)) { revert(0, 0) }",
    "prague": "let p := mload(0x40) "
              "if iszero(staticcall(gas(), 0x0b, p, 256, p, 128)) { revert(0, 0) } "
              "if iszero(eq(returndatasize(), 128)) { revert(0, 0) }",
    "osaka": "if iszero(eq(clz(1), 255)) { revert(0, 0) }",
}
ORDER = ("cancun", "prague", "osaka")


def compile_one(v: str, root) -> tuple[str | None, str]:
    d = root / v
    shutil.rmtree(d, ignore_errors=True)
    (d / "src").mkdir(parents=True)
    (d / "src" / "T.sol").write_text(
        f"// SPDX-License-Identifier: MIT\npragma solidity {SOLC};\n"
        f"contract T {{ constructor() {{ assembly {{ {BODY[v]} }} }} function ok() external pure returns (uint256) {{ return 1; }} }}\n")
    p = subprocess.run(["forge", "build", "--root", str(d), "--use", SOLC, "--evm-version", v, "--offline"],
                       capture_output=True, text=True)
    if p.returncode != 0:
        p = subprocess.run(["forge", "build", "--root", str(d), "--use", SOLC, "--evm-version", v],
                           capture_output=True, text=True)
    if p.returncode != 0:
        return None, (p.stderr or p.stdout).strip().splitlines()[-1][:160]
    art = json.loads((d / "out" / "T.sol" / "T.json").read_text())
    return art["bytecode"]["object"], "ok"


def main() -> int:
    t = Tee("rh_evm")
    root = paths.RAW / "diag" / "rh_evm"
    r = R.RPC(sconfig.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = int(r.call("eth_chainId", [], cache=False), 16)
    head = int(r.call("eth_blockNumber", [], cache=False), 16)
    ts = int(r.call("eth_getBlockByNumber", [hex(head), False], cache=False)["timestamp"], 16)
    t(f"chain {cid}  block {head:,}  ts {datetime.fromtimestamp(ts, timezone.utc):%Y-%m-%dT%H:%M:%SZ}  solc {SOLC}")
    t("version | compiled | eth_call | runtime bytes")
    chosen = None
    for v in ORDER:
        code, msg = compile_one(v, root)
        if code is None:
            t(f"{v} | no ({msg}) | - | -")
            continue
        try:
            out = r.call("eth_call", [{"from": "0x0000000000000000000000000000000000000000", "data": code}, hex(head)],
                         cache=False, raw_error=True)
            if isinstance(out, dict) and "error" in out:
                t(f"{v} | yes | revert ({str(out['error'])[:120]}) | -")
                continue
            n = (len(out) - 2) // 2
            t(f"{v} | yes | {'ok' if n > 0 else 'empty'} | {n}")
            if n > 0:
                chosen = v
        except Exception as e:  # noqa: BLE001 - printed as the diagnostic result
            t(f"{v} | yes | revert ({str(e)[:120]}) | -")
    ctl = r.call("eth_call", [{"from": "0x0000000000000000000000000000000000000000", "data": "0xfe"}, hex(head)],
                 cache=False, raw_error=True)
    ctl_ok = isinstance(ctl, dict) and "error" in ctl
    t(f"control: creation code 0xfe (INVALID) -> {'reverts (good)' if ctl_ok else 'did NOT revert: results above are not trustworthy'}")
    if not ctl_ok:
        chosen = None
    t(f"CHOSEN evm_version = {chosen}")
    t.save()
    return 0 if chosen and cid == 46630 else 1


if __name__ == "__main__":
    sys.exit(main())
