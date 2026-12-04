"""S4: exit depth at reopen. Read-only eth_call quotes on Uniswap v3/v4 and Aerodrome classic/Slipstream."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
from eth_abi import encode
from eth_utils import keccak

from spike import config, results, thresholds, timeutil
from spike.chain import blocks
from spike.chain import rpc as R

Z = "0x0000000000000000000000000000000000000000"
V3_FEES = (100, 500, 3000, 10000)
CL_SPACINGS = (1, 10, 50, 100, 200, 2000)
V4_KEYS = ((100, 1), (500, 10), (3000, 60), (10000, 200))
QOUT = ["uint256", "uint160", "uint32", "uint256"]


def addrs():
    return {k: v["address"] for k, v in json.loads((config.CONFIG / "addresses.json").read_text()).items()}


def discover(rpc, A, tok, quote, block) -> list[dict]:
    """Pools tok/quote with non-zero liquidity at `block`."""
    pools = []
    for fee in V3_FEES:
        (p,) = rpc.call_fn(A["uniswap_v3_factory"], "getPool(address,address,uint24)", ["address"], ["address", "address", "uint24"], [tok, quote, fee], block=block)
        if p != Z and rpc.call_fn(p, "liquidity()", ["uint128"], block=block)[0] > 0:
            pools.append(dict(venue=f"uniswap_v3_{fee}", pool=p, kind="v3", fee=fee))
    for gen in ("initial", "gaugecaps", "gaugesv3"):
        fac = A[f"slipstream_factory_{gen}"]
        qk = [k for k in A if k.startswith("slipstream_quoter") and k.endswith(gen)][0]
        for ts in CL_SPACINGS:
            try:
                (p,) = rpc.call_fn(fac, "getPool(address,address,int24)", ["address"], ["address", "address", "int24"], [tok, quote, ts], block=block)
            except Exception:   # factory not deployed at this block (empty return) or revert
                break
            if p != Z and rpc.call_fn(p, "liquidity()", ["uint128"], block=block)[0] > 0:
                pools.append(dict(venue=f"slipstream_{gen}_ts{ts}", pool=p, kind="cl", ts=ts, quoter=A[qk]))
    for ts in CL_SPACINGS:   # Aero CLFactory (derived on-chain; quoted through the Metaquoter by pool address)
        try:
            (p,) = rpc.call_fn(A["aero_clfactory"], "getPool(address,address,int24)", ["address"], ["address", "address", "int24"], [tok, quote, ts], block=block)
        except Exception:
            break
        if p != Z and rpc.call_fn(p, "liquidity()", ["uint128"], block=block)[0] > 0:
            pools.append(dict(venue=f"aero_cl_ts{ts}", pool=p, kind="aero", ts=ts))
    for st in (False, True):
        (p,) = rpc.call_fn(A["aerodrome_poolfactory"], "getPool(address,address,bool)", ["address"], ["address", "address", "bool"], [tok, quote, st], block=block)
        if p != Z:
            r0, r1, _ = rpc.call_fn(p, "getReserves()", ["uint256", "uint256", "uint256"], block=block)
            if r0 > 0 and r1 > 0:
                pools.append(dict(venue=f"aerodrome_classic_{'stable' if st else 'volatile'}", pool=p, kind="classic", stable=st))
    c0, c1 = sorted([tok, quote], key=lambda a: int(a, 16))
    for fee, ts in V4_KEYS:
        pid = keccak(encode(["address", "address", "uint24", "int24", "address"], [c0, c1, fee, ts, Z]))
        try:
            L = rpc.call_fn(A["uniswap_v4_stateview"], "getLiquidity(bytes32)", ["uint128"], ["bytes32"], [pid], block=block)[0]
        except Exception:
            break
        if L > 0:
            pools.append(dict(venue=f"uniswap_v4_{fee}_{ts}", pool="0x" + pid.hex(), kind="v4", key=(c0, c1, fee, ts, Z)))
    return pools


def quote(rpc, A, pool, tin, tout, amt, block) -> int | None:
    try:
        k = pool["kind"]
        if k == "v3":
            return rpc.call_fn(A["uniswap_v3_quoterv2"], "quoteExactInputSingle((address,address,uint256,uint24,uint160))", QOUT,
                               ["(address,address,uint256,uint24,uint160)"], [(tin, tout, amt, pool["fee"], 0)], block=block)[0]
        if k == "cl":
            return rpc.call_fn(pool["quoter"], "quoteExactInputSingle((address,address,uint256,int24,uint160))", QOUT,
                               ["(address,address,uint256,int24,uint160)"], [(tin, tout, amt, pool["ts"], 0)], block=block)[0]
        if k == "aero":
            return rpc.call_fn(A["aero_metaquoter"], "quoteExactInputSingleV3(address,address,uint256,uint160)", ["uint256", "uint160", "uint32"],
                               ["address", "address", "uint256", "uint160"], [pool["pool"], tin, amt, 0], block=block)[0]
        if k == "classic":
            return rpc.call_fn(A["aerodrome_router"], "getAmountsOut(uint256,(address,address,bool,address)[])", ["uint256[]"],
                               ["uint256", "(address,address,bool,address)[]"], [amt, [(tin, tout, pool["stable"], A["aerodrome_poolfactory"])]], block=block)[0][-1]
        if k == "v4":
            zf = int(tin, 16) < int(tout, 16)
            return rpc.call_fn(A["uniswap_v4_quoter"], "quoteExactInputSingle(((address,address,uint24,int24,address),bool,uint128,bytes))",
                               ["uint256", "uint256"], ["((address,address,uint24,int24,address),bool,uint128,bytes)"],
                               [(pool["key"], zf, amt, b"")], block=block)[0]
    except Exception:
        return None
    return None


def quote_route(rpc, A, route, tin, amt, block):
    """route: list of (pool, token_out) hops."""
    x, t = amt, tin
    for pool, tout in route:
        x = quote(rpc, A, pool, t, tout, x, block)
        if not x:
            return None
        t = tout
    return x


def run(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    A = addrs()
    rpc = R.base()
    f = blocks.finder_for(rpc)
    sun, wed = timeutil.s4_points(now)
    pts = {"sunday_1955_ET": sun, "wednesday_1200_ET": wed}
    res = pd.read_csv(config.DATA / "aave_reserves.csv")
    s3 = results.load("s3") or {}
    oracle = s3.get("oracle")
    usdc = A["USDC"]
    weth = A["weth"]
    rows, routes_used = [], {}
    for label, t in pts.items():
        blk = f.block_at(int(t.timestamp()))
        bts = datetime.fromtimestamp(rpc.block_ts(blk), timezone.utc).isoformat()
        weth_usdc = [p for p in discover(rpc, A, weth, usdc, blk)]
        for tk in config.TICKERS:
            r = res[res.symbol == f"{tk}c"].iloc[0]
            tok, dec, b, rid = A[f"{tk}c"], int(r.decimals), float(r.max_liquidation_bonus), int(r.reserve_id)
            (px,) = rpc.call_fn(oracle, "getReservePrice(uint256)", ["uint256"], ["uint256"], [rid], block=blk)
            px = px / 1e8
            direct = discover(rpc, A, tok, usdc, blk)
            cands = [([(p, usdc)], p["venue"], "direct") for p in direct]
            if not direct:
                for p1 in discover(rpc, A, tok, weth, blk):
                    for p2 in weth_usdc:
                        cands.append(([(p1, weth), (p2, usdc)], f"{p1['venue']}>{p2['venue']}", "2hop_weth"))
            for route, venue, kind in cands:
                a100 = int(100 / px * 10**dec)
                o100 = quote_route(rpc, A, route, tok, a100, blk)
                if not o100:
                    continue
                ref = (o100 / 1e6) / (a100 / 10**dec)      # USDC per token on a $100 trade
                for size in config.DEPTH_SIZES_USD:
                    amt = int(size / ref * 10**dec)
                    o = quote_route(rpc, A, route, tok, amt, blk)
                    if o is None:
                        slip, out = 1.0, 0.0       # quote reverted: insufficient liquidity -> treated as full slippage
                    else:
                        out = o / 1e6
                        slip = 1 - (out / (amt / 10**dec)) / ref
                    rows.append(dict(point=label, token=f"{tk}c", venue=venue, route=kind, pool=route[0][0]["pool"],
                                     block=blk, block_ts=bts, oracle_price=px, ref_price=ref, size_usd=size,
                                     amount_in=amt / 10**dec, out=out, slippage=slip, b=b,
                                     stalled=thresholds.stalled(slip, b, config.KAPPA)))
            if not cands:
                results.deviation("S4", f"{tk}c: no USDC route (direct or via WETH) at block {blk}; counted as stalled (R5).")
                for size in config.DEPTH_SIZES_USD:
                    rows.append(dict(point=label, token=f"{tk}c", venue="none", route="none", pool=None, block=blk, block_ts=bts,
                                     oracle_price=px, ref_price=None, size_usd=size, amount_in=None, out=0.0, slippage=1.0, b=b, stalled=True))
    df = pd.DataFrame(rows)
    df.to_csv(config.DATA / "exit_depth.csv", index=False)
    best = df.sort_values("slippage").groupby(["point", "token", "size_usd"], as_index=False).first()
    best.to_csv(config.DATA / "exit_depth_best.csv", index=False)
    sund = best[(best.point == "sunday_1955_ET") & (best.size_usd == 250_000)]
    stalled_250k = {r.token.removesuffix("c"): bool(r.stalled) for r in sund.itertuples()}
    out = dict(points={k: v.isoformat() for k, v in pts.items()}, stalled_250k_sunday=stalled_250k,
               best=best.to_dict("records"), n_rows=len(df), cu=rpc.cu,
               two_hop=sorted({r.token for r in df.itertuples() if r.route == "2hop_weth"}),
               note="Best single venue per size; no split routing across venues. Hooked Uniswap v4 pools cannot be discovered without logs.")
    results.save("s4", out)
    f.save(); rpc.save_headers()
    return out
