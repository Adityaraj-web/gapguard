"""F05 D1 (hard gate): the Aave V4 contracts on Base run exactly the aave/aave-v4@c1856d5 source.

At each block (65,944,386 = F01 verification block, plus the min and max block of
contracts/test/fixtures/aave_liquidations.json) it reads:
  - the spoke proxy's EIP-1967 implementation slot (expect 0x81a73c28…3b19, CONTEXT / F01)
  - spoke.getLiquidationLogic() (LiquidationLogic is an external linked library with its own address)
  - spoke.ORACLE() and the hub's EIP-1967 implementation slot (the hub itself if it is not a proxy)
Then, for the spoke impl, the library, the hub implementation and the AaveOracle, it fetches Sourcify v2
(https://sourcify.dev/server/v2/contract/8453/<addr>?fields=sources, free, no key) and compares the keccak of every
formula source file (docs/notes/aave-v4-liquidation.md) with GitHub raw at c1856d565a7b63b7c7e75a2797064eb981af15f4.
PASS: same impl/library/hub impl at every block, all four contracts Sourcify match or exact_match, all 12 files
byte-identical. Exits 1 otherwise. Read-only (eth_getStorageAt, eth_call, eth_getCode, HTTPS GET).

The hub implementation is not on Sourcify (404, 2026-12-08). Owner-approved alternative (D-021): a local recompile of
src/hub/instances/HubInstance.sol at c1856d5 with the repo's foundry.toml restriction for that file (solc
0.8.28+commit.7893614a, viaIR, optimizer runs 22300, evm cancun, bytecodeHash none, appendCBOR) whose runtime
bytecode is byte-identical to eth_getCode at every block. Pass the compiled runtime (hex) with --hub-local-runtime;
the recipe is in docs/notes/aave-v4-liquidation.md ("Verification"). Hub.sol, AssetLogic.sol and SharesMath.sol are
then checked against the same GitHub commit the recompile used.
Usage: uv run python scripts/diag_aave_v4_source.py [--blocks 65944386,...] [--hub-local-runtime FILE]
"""
from __future__ import annotations

import argparse
import json
import sys

from _diag import Tee
from eth_utils import keccak
from spike import http
from spike.chain import rpc as R

from gapguard import paths

SHA = "c1856d565a7b63b7c7e75a2797064eb981af15f4"
SPOKE = "0x17905Db0e4A3514467539956c084180616AE7B8D"
HUB = "0xa4d5947Eb727A052bae69C593FfC84247EC9864E"
IMPL = "0x81a73c282faa932de3b2541cee19549f4bf13b19"
EIP1967_IMPL = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
FILES = [
    "src/spoke/Spoke.sol",
    "src/spoke/libraries/LiquidationLogic.sol",
    "src/spoke/libraries/SpokeUtils.sol",
    "src/spoke/libraries/UserPositionUtils.sol",
    "src/spoke/AaveOracle.sol",
    "src/libraries/math/MathUtils.sol",
    "src/libraries/math/PercentageMath.sol",
    "src/libraries/math/WadRayMath.sol",
    "src/dependencies/openzeppelin/Math.sol",
    "src/hub/Hub.sol",
    "src/hub/libraries/AssetLogic.sol",
    "src/hub/libraries/SharesMath.sol",
]
FIXTURE = paths.REPO / "contracts" / "test" / "fixtures" / "aave_liquidations.json"


def addr_of(word: str) -> str:
    return R.checksum("0x" + word[-40:])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--blocks", default=None)
    ap.add_argument("--hub-local-runtime", default=None, help="hex runtime bytecode of HubInstance compiled locally")
    a = ap.parse_args()
    if a.blocks:
        blocks = [int(b) for b in a.blocks.split(",")]
    else:
        fx = [x["block"] for x in json.loads(FIXTURE.read_text())["liquidations"]]
        blocks = [65_944_386, min(fx), max(fx)]
    t = Tee("aave_v4_source")
    r = R.base()
    ok = True
    seen: dict[str, set] = {"impl": set(), "lib": set(), "hubImpl": set(), "oracle": set()}
    for b in blocks:
        impl = addr_of(r.call("eth_getStorageAt", [SPOKE, EIP1967_IMPL, hex(b)]))
        lib = R.checksum(r.call_fn(SPOKE, "getLiquidationLogic()", ["address"], block=b)[0])
        oracle = R.checksum(r.call_fn(SPOKE, "ORACLE()", ["address"], block=b)[0])
        hslot = r.call("eth_getStorageAt", [HUB, EIP1967_IMPL, hex(b)])
        hub_impl = addr_of(hslot) if int(hslot, 16) else R.checksum(HUB)
        t(f"block {b}: spoke impl {impl}  liquidationLogic {lib}  oracle {oracle}  hub impl {hub_impl}")
        seen["impl"].add(impl)
        seen["lib"].add(lib)
        seen["hubImpl"].add(hub_impl)
        seen["oracle"].add(oracle)
        ok &= impl.lower() == IMPL
    for k, v in seen.items():
        stable = len(v) == 1
        ok &= stable
        t(f"{k}: {sorted(v)}  stable={stable}")
    c = http.client()
    github: dict[str, bytes] = {}
    for f in FILES:
        github[f] = c.get_text(f"https://raw.githubusercontent.com/aave/aave-v4/{SHA}/{f}").encode()
    found: dict[str, list[str]] = {f: [] for f in FILES}
    for role in ("impl", "lib", "hubImpl", "oracle"):
        addr = next(iter(seen[role]))
        try:
            j = c.get_json(f"https://sourcify.dev/server/v2/contract/8453/{addr}", params={"fields": "sources,compilation"})
        except http.HTTPFailure as e:
            t(f"sourcify {role} {addr}: NOT VERIFIED ({str(e)[:120]})")
            if role == "hubImpl" and a.hub_local_runtime:
                local = bytes.fromhex(open(a.hub_local_runtime).read().strip().removeprefix("0x"))
                same_all = True
                for b in blocks:
                    chain = bytes.fromhex(r.code(addr, b)[2:])
                    same = chain == local
                    same_all &= same
                    t(f"  local recompile vs eth_getCode @ {b}: {len(local)} vs {len(chain)} bytes, identical={same}")
                ok &= same_all
                if same_all:
                    for f in FILES:
                        if f.startswith("src/hub/"):
                            found[f].append("hubImpl(local recompile):same")
            else:
                ok = False
            continue
        match = j.get("match")
        comp = j.get("compilation", {})
        t(f"sourcify {role} {addr}: match={match} runtime={j.get('runtimeMatch')} creation={j.get('creationMatch')} "
          f"compiler={comp.get('compilerVersion')} name={comp.get('name')}")
        ok &= match in ("match", "exact_match")
        for path, src in (j.get("sources") or {}).items():
            for f in FILES:
                if path.endswith(f):
                    same = keccak(src["content"].encode()) == keccak(github[f])
                    found[f].append(f"{role}:{'same' if same else 'DIFF'}")
                    ok &= same
    for f in FILES:
        present = bool(found[f])
        ok &= present and all(x.endswith("same") for x in found[f])
        t(f"{f:45s} keccak(github@{SHA[:7]}) {keccak(github[f]).hex()[:16]}  sourcify: {', '.join(found[f]) or 'NOT FOUND'}")
    t(f"GATE D1: {'PASS' if ok else 'FAIL'}")
    t.save()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
