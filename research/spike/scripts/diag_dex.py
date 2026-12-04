"""Diag: DEX contracts on Base. Code present, pool discovery and a $100 quote for NVDAc."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from eth_abi import encode  # noqa: E402
from eth_utils import keccak  # noqa: E402

from spike import config  # noqa: E402
from spike.chain import rpc as R  # noqa: E402

_diag.start("diag_dex")
A = json.loads((config.CONFIG / "addresses.json").read_text())
r = R.base()
B = r.block_number()
print("block", B)
for k, v in A.items():
    if v["chain"] == 8453:
        print(f"  {k:32s} {v['address']} code={(len(r.code(v['address'], B)) - 2)//2}")
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
print("USDC symbol/decimals:", r.call_fn(USDC, "symbol()", ["string"], block=B), r.call_fn(USDC, "decimals()", ["uint8"], block=B))
TOK = "0xb20000000000000000000078ee7ce2fE4908108C"  # NVDAc
dec = r.call_fn(TOK, "decimals()", ["uint8"], block=B)[0]
print("NVDAc decimals:", dec, "symbol:", r.call_fn(TOK, "symbol()", ["string"], block=B))
Z = "0x0000000000000000000000000000000000000000"
amt = int(100 / 144.2 * 10**dec)


def q(label, fn):
    try:
        print(f"  {label}: {fn()}")
    except Exception as e:
        print(f"  {label}: ERR {str(e)[:140]}")


for fee in (100, 500, 3000, 10000):
    (p,) = r.call_fn(A["uniswap_v3_factory"]["address"], "getPool(address,address,uint24)", ["address"], ["address", "address", "uint24"], [TOK, USDC, fee], block=B)
    if p != Z:
        L = r.call_fn(p, "liquidity()", ["uint128"], block=B)[0]
        print(f"uni v3 fee {fee}: pool {p} L={L}")
        q("quote $100", lambda: r.call_fn(A["uniswap_v3_quoterv2"]["address"], "quoteExactInputSingle((address,address,uint256,uint24,uint160))",
                                           ["uint256", "uint160", "uint32", "uint256"], ["(address,address,uint256,uint24,uint160)"], [(TOK, USDC, amt, fee, 0)], block=B)[0] / 1e6)
for gen in ("initial", "gaugecaps", "gaugesv3"):
    fac = A[f"slipstream_factory_{gen}"]["address"]
    qk = [k for k in A if k.startswith("slipstream_quoter") and k.endswith(gen)][0]
    for ts in (1, 10, 50, 100, 200, 2000):
        try:
            (p,) = r.call_fn(fac, "getPool(address,address,int24)", ["address"], ["address", "address", "int24"], [TOK, USDC, ts], block=B)
        except Exception as e:
            print(f"slipstream {gen} getPool err {str(e)[:80]}"); break
        if p != Z:
            L = r.call_fn(p, "liquidity()", ["uint128"], block=B)[0]
            print(f"slipstream {gen} ts {ts}: pool {p} L={L}")
            q("quote $100", lambda: r.call_fn(A[qk]["address"], "quoteExactInputSingle((address,address,uint256,int24,uint160))",
                                               ["uint256", "uint160", "uint32", "uint256"], ["(address,address,uint256,int24,uint160)"], [(TOK, USDC, amt, ts, 0)], block=B)[0] / 1e6)
for st in (False, True):
    (p,) = r.call_fn(A["aerodrome_poolfactory"]["address"], "getPool(address,address,bool)", ["address"], ["address", "address", "bool"], [TOK, USDC, st], block=B)
    if p != Z:
        res = r.call_fn(p, "getReserves()", ["uint256", "uint256", "uint256"], block=B)
        print(f"aero classic stable={st}: pool {p} reserves={res[:2]}")
        q("quote $100", lambda: r.call_fn(A["aerodrome_router"]["address"], "getAmountsOut(uint256,(address,address,bool,address)[])", ["uint256[]"],
                                           ["uint256", "(address,address,bool,address)[]"], [amt, [(TOK, USDC, st, A["aerodrome_poolfactory"]["address"])]], block=B)[0][-1] / 1e6)
c0, c1 = sorted([TOK, USDC], key=lambda a: int(a, 16))
for fee, ts in ((100, 1), (500, 10), (3000, 60), (10000, 200)):
    pid = keccak(encode(["address", "address", "uint24", "int24", "address"], [c0, c1, fee, ts, Z]))
    s0 = r.call_fn(A["uniswap_v4_stateview"]["address"], "getSlot0(bytes32)", ["uint160", "int24", "uint24", "uint24"], ["bytes32"], [pid], block=B)
    if s0[0]:
        L = r.call_fn(A["uniswap_v4_stateview"]["address"], "getLiquidity(bytes32)", ["uint128"], ["bytes32"], [pid], block=B)[0]
        print(f"uni v4 fee {fee} ts {ts} hooks=0: L={L}")
print("CU:", r.cu)
