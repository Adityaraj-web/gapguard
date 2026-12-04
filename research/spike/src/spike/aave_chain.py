"""On-chain reads of the Aave V4 spoke via Multicall3 (units per ISpoke NatSpec, verified in diag_aave_chain)."""
from __future__ import annotations

from dataclasses import dataclass

from spike.chain.multicall import Call, Multicall

WAD, RAY, VALUE = 10**18, 10**27, 10**26     # Value = USD * 1e26 (checked against the API)
ACCT = ["(uint256,uint256,uint256,uint256,uint256,uint256,uint256)"]
MAX_UINT = 2**256 - 1


@dataclass
class ReserveInfo:
    rid: int
    underlying: str
    hub: str
    asset_id: int
    decimals: int
    dyn_key: int
    cf: float
    max_bonus: float      # b, as a fraction (on-chain BPS - 10000) / 10000
    liq_fee: float
    price: float          # USD, oracle 8 decimals
    source: str
    supplied: int
    debt: int


def read_reserves(rpc, spoke: str, oracle: str, block: int) -> list[ReserveInfo]:
    mc = Multicall(rpc)
    (n,) = rpc.call_fn(spoke, "getReserveCount()", ["uint256"], block=block)
    calls = []
    for i in range(n):
        calls += [Call(spoke, "getReserve(uint256)", ["uint256"], [i], ["(address,address,uint16,uint8,uint24,uint8,uint32)"]),
                  Call(oracle, "getReservePrice(uint256)", ["uint256"], [i], ["uint256"]),
                  Call(oracle, "getReserveSource(uint256)", ["uint256"], [i], ["address"]),
                  Call(spoke, "getReserveSuppliedAssets(uint256)", ["uint256"], [i], ["uint256"]),
                  Call(spoke, "getReserveTotalDebt(uint256)", ["uint256"], [i], ["uint256"])]
    res = mc.call(calls, block)
    out = []
    for i in range(n):
        (rv,), (pr,), (src,), (sup,), (debt,) = res[5 * i: 5 * i + 5]
        key = rv[6]
        (dyn,) = rpc.call_fn(spoke, "getDynamicReserveConfig(uint256,uint32)", ["(uint16,uint32,uint16)"], ["uint256", "uint32"], [i, key], block=block)
        out.append(ReserveInfo(i, rv[0], rv[1], rv[2], rv[3], key, dyn[0] / 1e4, (dyn[1] - 10000) / 1e4, dyn[2] / 1e4,
                               pr / 1e8, src, sup, debt))
    return out


def read_users(rpc, spoke: str, users: list[str], reserve_ids: list[int], block: int, chunk_users: int = 20) -> dict[str, dict]:
    """Per user: account data + per-reserve supplied assets and total debt (raw token units)."""
    mc = Multicall(rpc, max_calls=chunk_users * (1 + 2 * len(reserve_ids)))
    calls = []
    for u in users:
        calls.append(Call(spoke, "getUserAccountData(address)", ["address"], [u], ACCT))
        for r in reserve_ids:
            calls.append(Call(spoke, "getUserSuppliedAssets(uint256,address)", ["uint256", "address"], [r, u], ["uint256"]))
            calls.append(Call(spoke, "getUserTotalDebt(uint256,address)", ["uint256", "address"], [r, u], ["uint256"]))
    res = mc.call(calls, block)
    per = 1 + 2 * len(reserve_ids)
    out = {}
    for k, u in enumerate(users):
        chunk = res[k * per:(k + 1) * per]
        ad = chunk[0][0] if chunk[0] else None
        sup = {r: (chunk[1 + 2 * j][0] if chunk[1 + 2 * j] else None) for j, r in enumerate(reserve_ids)}
        debt = {r: (chunk[2 + 2 * j][0] if chunk[2 + 2 * j] else None) for j, r in enumerate(reserve_ids)}
        out[u] = {
            "ok": ad is not None,
            "hf": (None if ad is None or ad[2] >= MAX_UINT // 2 else ad[2] / WAD),
            "avg_cf": None if ad is None else ad[1] / WAD,
            "coll_usd": None if ad is None else ad[3] / VALUE,
            "debt_usd": None if ad is None else ad[4] / RAY / VALUE,
            "borrow_count": None if ad is None else ad[6],
            "supplied": sup, "debt": debt,
        }
    return out
