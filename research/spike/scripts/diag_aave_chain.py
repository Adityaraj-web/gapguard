"""Diag: Aave V4 spoke on-chain. Verified ABI vs pinned interface, reserves, configs, oracle and price sources."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config, http  # noqa: E402
from spike.chain import rpc as R  # noqa: E402

_diag.start("diag_aave_chain")
SPOKE = json.loads((config.RAW / "aave" / "spokes.json").read_text())[0]["address"]
r = R.base()
head = r.block_number()
print(f"spoke {SPOKE} at block {head}: code {(len(r.code(SPOKE)) - 2)//2} bytes")
# EIP-1967 impl slot
impl = r.call("eth_getStorageAt", [SPOKE, "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc", hex(head)])
impl = "0x" + impl[-40:]
print("EIP-1967 implementation:", impl)
c = http.client()
for addr, label in [(SPOKE, "proxy"), (impl, "impl")]:
    try:
        j = c.get_json(f"https://sourcify.dev/server/v2/contract/8453/{addr}", params={"fields": "abi,compilation"}, cache=False)
        print(f"sourcify {label}: match={j.get('match')} name={j.get('compilation', {}).get('name')} abi_fns={len([x for x in j.get('abi') or [] if x.get('type')=='function'])}")
        if j.get("abi"):
            (config.RAW / "aave" / f"abi_{label}_sourcify.json").write_text(json.dumps(j["abi"]))
    except Exception as e:
        print(f"sourcify {label}: {repr(e)[:200]}")
        try:
            j = c.get_json(f"{config.BLOCKSCOUT_BASE}/smart-contracts/{addr}", cache=False)
            print(f"blockscout {label}: name={j.get('name')} verified={j.get('is_verified')} abi_fns={len([x for x in j.get('abi') or [] if x.get('type')=='function'])}")
            if j.get("abi"):
                (config.RAW / "aave" / f"abi_{label}_blockscout.json").write_text(json.dumps(j["abi"]))
        except Exception as e2:
            print(f"blockscout {label}: {repr(e2)[:200]}")

B = head
(n,) = r.call_fn(SPOKE, "getReserveCount()", ["uint256"], block=B)
print("getReserveCount:", n)
(oracle,) = r.call_fn(SPOKE, "ORACLE()", ["address"], block=B)
print("ORACLE():", oracle)
lc = r.call_fn(SPOKE, "getLiquidationConfig()", ["(uint128,uint64,uint16)"], block=B)
print("getLiquidationConfig (targetHF WAD, hfForMaxBonus WAD, bonusFactor BPS):", lc)
RES_T = "(address,address,address,uint16,uint8,uint24,uint8,uint32)"
for i in range(n):
    # Reserve struct: underlying, ?, hub, assetId, decimals, collateralRisk, flags, dynamicConfigKey
    raw = r.eth_call(SPOKE, R.calldata("getReserve(uint256)", ["uint256"], [i]), B)
    words = [raw[2 + 64 * k: 2 + 64 * (k + 1)] for k in range((len(raw) - 2) // 64)]
    (sym,) = (None,)
    print(f"reserve {i}: getReserve words={len(words)} -> {[w.lstrip('0') or '0' for w in words]}")
    key = int(words[-1], 16)
    dyn = r.call_fn(SPOKE, "getDynamicReserveConfig(uint256,uint32)", ["(uint16,uint32,uint16)"], ["uint256", "uint32"], [i, key], block=B)
    (price,) = r.call_fn(oracle, "getReservePrice(uint256)", ["uint256"], ["uint256"], [i], block=B)
    (src,) = r.call_fn(oracle, "getReserveSource(uint256)", ["address"], ["uint256"], [i], block=B)
    (sup,) = r.call_fn(SPOKE, "getReserveSuppliedAssets(uint256)", ["uint256"], ["uint256"], [i], block=B)
    (debt,) = r.call_fn(SPOKE, "getReserveTotalDebt(uint256)", ["uint256"], ["uint256"], [i], block=B)
    print(f"   dyn(key={key}) CF/maxBonus/fee={dyn[0]} price={price} source={src} supplied={sup} debt={debt}")
    for sig, out in [("decimals()", ["uint8"]), ("description()", ["string"]), ("latestAnswer()", ["int256"]),
                     ("latestRoundData()", ["uint80", "int256", "uint256", "uint256", "uint80"]),
                     ("latestTimestamp()", ["uint256"]), ("aggregator()", ["address"]), ("version()", ["uint256"])]:
        try:
            v = r.call_fn(src, sig, out, block=B)
            print(f"      {sig}: ✓ {v}")
        except Exception as e:
            print(f"      {sig}: ✗ {str(e)[:120]}")
(od,) = r.call_fn(oracle, "decimals()", ["uint8"], block=B)
print("oracle decimals:", od)
print("CU:", r.cu)
