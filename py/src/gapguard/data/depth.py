"""P6: depth panel. out(X) on a size grid per token, at each closure's pre_resume and post_open block and every
Wednesday 12:00 ET since launch, on the venue P5 chose for the closure (Wednesdays: chosen at that block)."""
from __future__ import annotations

import math

import pandas as pd

CU_CALL, CU_HEADER = 26, 16      # = spike config.CU eth_call / eth_getBlockByNumber


def grid_amounts(ref: float, sizes: list[int], dec: int) -> list[int]:
    return [int(s / ref * 10 ** dec) for s in sizes]


def slippage(out_usdc: float, amount_tokens: float, ref: float) -> float:
    return 1 - (out_usdc / amount_tokens) / ref


def out_at(curve: dict[int, float], x: float) -> float:
    """USDC out for a sell worth x USD, linear between grid points, through (0, 0)."""
    pts = [(0, 0.0)] + sorted(curve.items())
    if x > pts[-1][0]:
        raise ValueError(f"{x} beyond grid max {pts[-1][0]}")
    for (a, oa), (b, ob) in zip(pts, pts[1:]):
        if a <= x <= b:
            return oa + (ob - oa) * (x - a) / (b - a)
    raise ValueError(x)


def sequential_out(curve: dict[int, float], xs: list[float]) -> list[float]:
    """Per-step USDC from selling xs in sequence into the same pool at the same block. Path independence (pool
    code; checked on an Anvil fork by scripts/diag_path_independence.sh): step i yields out(sum<=i) - out(sum<i)."""
    out, cum = [], 0.0
    for x in xs:
        out.append(out_at(curve, cum + x) - out_at(curve, cum))
        cum += x
    return out


def classify_quote(o, quoter_ok: bool) -> dict:
    if not quoter_ok:
        return {"out_raw": math.nan, "note": "quoter_unavailable"}
    if not o:
        return {"out_raw": 0, "note": "reverted"}
    return {"out_raw": o, "note": ""}


def summary(df: pd.DataFrame) -> pd.DataFrame:
    """Per token: the latest pre_resume curve, the median per size across points, the worst curve (lowest out at
    $250k)."""
    out = []
    for tok, d in df.dropna(subset=["out_usdc"]).groupby("token"):
        key = ["point", "closure_id", "block_ts"]
        pre = d[d.point == "pre_resume"]
        if len(pre):
            last = pre[pre.block_ts == pre.block_ts.max()]
            out += [dict(r, curve="latest_pre_resume") for r in last.to_dict("records")]
        for s, g in d.groupby("size_usd"):
            out.append(dict(token=tok, curve="median", size_usd=s, out_usdc=float(g.out_usdc.median()), n_points=len(g)))
        at = d[d.size_usd == 250_000]
        if len(at):
            w = at.loc[at.out_usdc.idxmin(), key]
            worst = d[(d[key] == w.values).all(axis=1)]
            out += [dict(r, curve="worst_250k") for r in worst.to_dict("records")]
    s = pd.DataFrame(out)
    first = ["token", "curve", "size_usd", "out_usdc"]
    return s[first + [c for c in s.columns if c not in first]].sort_values(["token", "curve", "size_usd"]).reset_index(drop=True)


def estimate_cu(n_points: int, n_tokens: int, calls_per_pair: int, header_reads: int, cached_fraction: float = 0.0) -> dict:
    calls = round(n_points * n_tokens * calls_per_pair * (1 - cached_fraction))
    return {"requests": calls + header_reads, "cu": calls * CU_CALL + header_reads * CU_HEADER}


def check_budget(est: dict, stop: int) -> None:
    if est["cu"] > stop:
        raise RuntimeError(f"estimated {est['cu']:,} CU exceeds the per-run stop {stop:,}")


def wednesdays(launch, now, hol: dict) -> list:
    """Wednesdays from launch whose 12:00 ET has passed, skipping NYSE full-day holidays."""
    from datetime import timedelta

    from spike.timeutil import et
    off = set(hol.get("full_day", []))
    d = launch + timedelta(days=(2 - launch.weekday()) % 7)
    out = []
    while et(d, 12) <= now:
        if d.isoformat() not in off:
            out.append(d)
        d += timedelta(days=7)
    return out


# ---------------- chain I/O ----------------
def quoter_of(pool: dict, A: dict) -> str:
    return {"v3": A["uniswap_v3_quoterv2"], "aero": A["aero_metaquoter"], "classic": A["aerodrome_router"],
            "v4": A["uniswap_v4_quoter"]}.get(pool["kind"]) or pool["quoter"]


def has_code(rpc, addr: str, block: int) -> bool:
    return rpc.code(addr, block) not in ("0x", "0x0", "")


def oracle_price(rpc, oracle: str, rid: int, block: int) -> float:
    return rpc.call_fn(oracle, "getReservePrice(uint256)", ["uint256"], ["uint256"], [rid], block=block)[0] / 1e8


def curve(rpc, A, pool: dict, tok: str, usdc: str, px: float, dec: int, sizes: list[int], block: int) -> list[dict]:
    """Rows for one (pool, block): spike S4's $100 reference, then exact-in quotes on the grid."""
    from spike import depth as sd
    q_ok = has_code(rpc, quoter_of(pool, A), block)
    a100 = int(100 / px * 10 ** dec)
    o100 = sd.quote(rpc, A, pool, tok, usdc, a100, block) if q_ok else None
    if not o100:
        return [dict(size_usd=s, ref_price=math.nan, amount_in=math.nan, out_usdc=math.nan, slippage=math.nan,
                     quoter_ok=q_ok, note="quoter_unavailable" if not q_ok else "ref_quote_failed") for s in sizes]
    ref = (o100 / 1e6) / (a100 / 10 ** dec)
    rows = []
    for s, amt in zip(sizes, grid_amounts(ref, sizes, dec)):
        c = classify_quote(sd.quote(rpc, A, pool, tok, usdc, amt, block), True)
        out = c["out_raw"] / 1e6
        rows.append(dict(size_usd=s, ref_price=ref, amount_in=amt / 10 ** dec, out_usdc=out,
                         slippage=slippage(out, amt / 10 ** dec, ref), quoter_ok=True, note=c["note"]))
    return rows


def build(ctx) -> dict:
    """data/depth.csv and data/depth_summary.csv. Prints the request/CU estimate first and stops above cu_stop."""
    from spike import config as sconfig
    from spike import depth as sd
    from spike import thresholds
    from spike.timeutil import boundaries, et

    from gapguard import io, paths
    from gapguard.data.dex import Venues, pool_from_json
    from gapguard.data.oracle_reopen import iso, oracle_address, split_closures
    done, pend = split_closures(ctx.closures_upto_now, ctx.launch, ctx.now)
    ctx.pending["P6"] = pend
    sizes = ctx.params["depth_sizes_usd"]
    weds = wednesdays(ctx.launch, ctx.now, ctx.holidays)
    res = pd.read_csv(sconfig.DATA / "aave_reserves.csv")
    toks = [(f"{t}c", res[res.symbol == f"{t}c"].iloc[0]) for t in sconfig.TICKERS]
    pts = [(n, c.id, boundaries(c)[n]) for c in done for n in ("pre_resume", "post_open")]
    pts += [("wednesday", "", et(d, 12)) for d in weds]
    n_c, n_w = 2 * len(done) * len(toks), len(weds) * len(toks)
    per = (n_c * (len(sizes) + 3) + n_w * (len(sizes) + 3 + 50)) / max(1, n_c + n_w)    # +50: venue choice on Wednesdays
    est = estimate_cu(len(pts), len(toks), round(per), header_reads=3 * len(pts))
    print(f"   P6 plan: {len(pts)} points x {len(toks)} tokens, ~{est['requests']:,} requests, ~{est['cu']:,} CU if cold "
          f"(stop {ctx.params['cu_stop']:,})", flush=True)
    check_budget(est, ctx.params["cu_stop"])
    rpc = io.base_rpc()
    f = io.finder(rpc)
    A = sd.addrs()
    usdc = A["USDC"]
    oracle = oracle_address()
    ven = Venues(paths.RAW / "venues.json")
    rows = []
    for point, cid, t in pts:
        blk = f.block_at(int(t.timestamp()))
        bts = iso(rpc.block_ts(blk))
        for sym, r in toks:
            tok, dec, b = A[sym], int(r.decimals), float(r.max_liquidation_bonus)
            px = oracle_price(rpc, oracle, int(r.reserve_id), blk)
            key = cid or f"wed_{t.date().isoformat()}"
            v = ven.get(rpc, A, key, sym, tok, usdc, px, dec, blk)     # closures: P5's choice at pre_resume (cached)
            pool = pool_from_json(v["pool"]) if v["pool"] else None
            base = dict(point=point, closure_id=cid, token=sym, venue=pool["venue"] if pool else None,
                        pool=pool["pool"] if pool else None, block=blk, block_ts=bts, oracle_price=px)
            if pool is None:
                rows += [dict(base, size_usd=s, ref_price=math.nan, amount_in=math.nan, out_usdc=math.nan,
                              slippage=math.nan, quoter_ok=None, note="no_venue", b=b, stalled=None) for s in sizes]
                continue
            for q in curve(rpc, A, pool, tok, usdc, px, dec, sizes, blk):
                st = None if math.isnan(q["slippage"]) else thresholds.stalled(q["slippage"], b, sconfig.KAPPA)
                rows.append(dict(base, **q, b=b, stalled=st))
    ven.save(); f.save(); rpc.save_headers()
    df = pd.DataFrame(rows)
    df = df.sort_values(["block", "token", "size_usd"]).reset_index(drop=True)
    ctx.write_csv("depth.csv", df)
    sm = summary(df)
    ctx.write_csv("depth_summary.csv", sm)
    at = df[df.size_usd == 250_000]
    return {"points": len(pts), "rows": len(df), "pending": pend, "venues": df.drop_duplicates(["block", "token"]).venue.value_counts().to_dict(),
            "notes": df.note[df.note.fillna("") != ""].value_counts().to_dict(), "stalled_250k": int(at.stalled.fillna(False).astype(bool).sum()),
            "cu_live": rpc.cu_live, "live_methods": dict(rpc.live_methods)}
