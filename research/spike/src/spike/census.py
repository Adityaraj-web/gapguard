"""S3 census: user sets, position keys, cross-check stats, liquidation sessions. Pure parts first."""
from __future__ import annotations

import hashlib
from datetime import datetime

import numpy as np
import pandas as pd

from spike import timeutil


def position_key(spoke: str, user: str) -> str:
    return hashlib.sha256(f"{spoke.lower()}:{user.lower()}".encode()).hexdigest()[:16]


def user_sets(A, H) -> dict:
    a = {x.lower() for x in A}
    h = {x.lower() for x in H}
    u = a | h
    return {"A": a, "H": h, "U": u, "n_A": len(a), "n_H": len(h), "n_H_minus_A": len(h - a), "n_U": len(u)}


def rel_diff(api: float, chain: float) -> float:
    """Relative to the on-chain value (ground truth)."""
    if chain == 0:
        return 0.0 if api == 0 else float("inf")
    return abs(api - chain) / abs(chain)


def rel_diff_stats(api: dict, chain: dict, tol: float = 0.01) -> dict:
    d = [rel_diff(api[k], chain[k]) for k in api if api.get(k) is not None and chain.get(k) is not None]
    if not d:
        return {"n": 0, "median": float("nan"), "p95": float("nan"), "max": float("nan"), "n_gt_1pct": 0}
    arr = np.array(d)
    return {"n": len(d), "median": float(np.median(arr)), "p95": float(np.quantile(arr, 0.95)),
            "max": float(arr.max()), "n_gt_1pct": int((arr > tol).sum())}


def liquidations_by_session(liqs: list[dict], closures, start: datetime, end: datetime) -> pd.DataFrame:
    hours = timeutil.session_hours(closures, start, end)
    rows = {k: {"session": k, "count": 0, "debt_usd": 0.0} for k in hours}
    for l in liqs:
        s = timeutil.classify_session(timeutil.parse_iso(l["timestamp"]), closures)
        rows[s]["count"] += 1
        rows[s]["debt_usd"] += float(l.get("debt_usd") or 0)
    out = pd.DataFrame(rows.values())
    out["hours"] = out.session.map(hours)
    out["count_per_hour"] = out["count"] / out["hours"].where(out["hours"] > 0)
    out["debt_usd_per_hour"] = out["debt_usd"] / out["hours"].where(out["hours"] > 0)
    return out


def hf_bucket(hf: float) -> str:
    if hf < 1.05:
        return "<1.05"
    if hf < 1.10:
        return "1.05-1.10"
    if hf < 1.25:
        return "1.10-1.25"
    if hf <= 1.50:
        return "1.25-1.50"
    return ">1.50"


HF_BUCKETS = ["<1.05", "1.05-1.10", "1.10-1.25", "1.25-1.50", ">1.50"]


# ======================= S3 orchestration (I/O) =======================
def _ts_iso(rpc, b):
    from datetime import timezone
    return datetime.fromtimestamp(rpc.block_ts(b), timezone.utc).isoformat()


def discover(chain_id: int = 8453) -> dict:
    """Every spoke on Base holding any of the seven tokens, its reserves and hub."""
    from spike import aave_api, config
    sps = aave_api.spokes(chain_id)
    want = {f"{t}c" for t in config.TICKERS}
    keep = []
    for s in sps:
        rs = aave_api.reserves(s["address"], chain_id)
        syms = {r["asset"]["underlying"]["info"]["symbol"] for r in rs}
        if syms & want:
            keep.append({"spoke": s, "reserves": rs})
    return {"all_spokes": len(sps), "spokes": keep}


def run(max_hours: float = 3.0) -> dict:
    import json
    import time
    from datetime import timezone

    from spike import aave_api, aave_chain, config, results, timeutil
    from spike.chain import rpc as R

    raw = config.RAW / "aave"
    disc = discover()
    if len(disc["spokes"]) != 1:
        results.deviation("S3", f"{len(disc['spokes'])} spokes hold the seven tokens; F01 analyses the first ({disc['spokes'][0]['spoke']['name']}).")
    sp = disc["spokes"][0]["spoke"]
    api_res = disc["spokes"][0]["reserves"]
    spoke, spoke_id = sp["address"], sp["id"]
    rpc = R.base()
    (oracle,) = rpc.call_fn(spoke, "ORACLE()", ["address"], block=rpc.block_number())

    # ---- user set ----
    acts = aave_api.activities(spoke)
    A = [a["user"] for a in acts if a.get("user")]
    ts = sorted(a["timestamp"] for a in acts if a.get("timestamp"))
    by_type: dict[str, int] = {}
    for a in acts:
        by_type[a["__typename"]] = by_type.get(a["__typename"], 0) + 1
    sym = {r["id"]: r["asset"]["underlying"]["info"]["symbol"] for r in api_res}
    H = []
    holder_counts = {}
    for r in api_res:
        s = sym[r["id"]]
        if s in {f"{t}c" for t in config.TICKERS}:
            h = aave_api.holders(r["id"], "SUPPLIED")
            holder_counts[f"{s}_SUPPLIED"] = len(h)
            H += [x["address"] for x in h]
        if s == "USDC":
            h = aave_api.holders(r["id"], "BORROWED")
            holder_counts["USDC_BORROWED"] = len(h)
            H += [x["address"] for x in h]
    us = user_sets(A, H)
    if us["n_H_minus_A"]:
        results.deviation("S3", f"|H \\ A| = {us['n_H_minus_A']}: reserve holders missing from activities (data-quality finding; U = A ∪ H covers them).")
    U = sorted(us["U"])
    (raw / "census_users.json").write_text(json.dumps({"spoke": spoke, "spoke_id": spoke_id, "oracle": oracle, "U": U,
                                                       "H_minus_A": sorted(us["H"] - us["A"])}))
    earliest = ts[0] if ts else None
    if earliest and timeutil.parse_iso(earliest).date() > datetime(2026, 9, 26).date():
        results.deviation("S3", f"activities start at {earliest}, after launch 2026-09-25 + 1 day (R2).")

    # ---- bracketed API read ----
    est_h = 3 * len(U) / 2 / 3600
    ucache = raw / "users" / datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cached = len(list(ucache.glob("*.json"))) if ucache.exists() else 0
    if est_h * (1 - cached / max(1, len(U))) > max_hours:
        raise RuntimeError(f"per-user API read estimated {est_h:.1f} h > {max_hours} h (R1b): stop and report")
    print(f"  S3: |U|={len(U)}, per-user API read ~{est_h * 60:.0f} min ({cached} cached)")
    b0 = rpc.block_number()
    t_b0 = rpc.block_ts(b0)
    views = {}
    for i, u in enumerate(U):
        views[u] = aave_api.user_view(u, spoke_id, spoke, ucache)
        if i and i % 250 == 0:
            print(f"    {i}/{len(U)} users")
    b1 = rpc.block_number()
    t_b1 = rpc.block_ts(b1)
    # bracket start = the earliest per-user cache write (a resumed read can predate b0)
    t_start = min([t_b0] + [int(f.stat().st_mtime) for f in ucache.glob("*.json")])
    acts_now = aave_api.activities(spoke)       # refresh: picks up activity during the read
    moved = {a["user"].lower() for a in acts_now if a.get("user") and t_start <= timeutil.parse_iso(a["timestamp"]).timestamp() <= t_b1 + 60}
    acts = acts_now

    # ---- on-chain at b1 ----
    res = aave_chain.read_reserves(rpc, spoke, oracle, b1)
    rids = [r.rid for r in res]
    chain = aave_chain.read_users(rpc, spoke, U, rids, b1)
    sym_by_rid = {}
    for r in res:
        (s,) = rpc.call_fn(r.underlying, "symbol()", ["string"], block=b1)
        sym_by_rid[r.rid] = s
    usdc_rid = next(r for r, s in sym_by_rid.items() if s == "USDC")
    usdc_dec = next(r.decimals for r in res if r.rid == usdc_rid)

    # ---- compare ----
    api_hf, api_debt, api_coll, ch_hf, ch_debt, ch_coll = {}, {}, {}, {}, {}, {}
    n_pos = n_borrow = 0
    for u in U:
        c = chain[u]
        if not c["ok"]:
            continue
        has = (c["coll_usd"] or 0) > 0 or (c["debt_usd"] or 0) > 0
        if not has:
            continue
        n_pos += 1
        n_borrow += (c["debt_usd"] or 0) > 0
        if u in moved:
            continue
        p = views[u]["positions"]
        if not p:
            api_debt[u] = 0.0
            api_coll[u] = 0.0
        else:
            api_debt[u] = float(p[0]["totalDebt"]["current"]["value"])
            api_coll[u] = float(p[0]["totalCollateral"]["current"]["value"])
            if p[0]["healthFactor"]["current"] is not None and c["hf"] is not None:
                api_hf[u] = float(p[0]["healthFactor"]["current"])
        ch_debt[u], ch_coll[u] = c["debt_usd"], c["coll_usd"]
        if c["hf"] is not None:
            ch_hf[u] = c["hf"]
    cross = {"hf": rel_diff_stats(api_hf, ch_hf), "debt_usd": rel_diff_stats({k: v for k, v in api_debt.items() if ch_debt[k] > 0}, ch_debt),
             "collateral_usd": rel_diff_stats({k: v for k, v in api_coll.items() if ch_coll[k] > 0}, ch_coll),
             "n_moved_during_read": len(moved & set(U))}

    # ---- aggregates ----
    reserve_rows = []
    agg = []
    api_by_rid = {int(r["onChainId"]): r for r in api_res}
    for r in res:
        s = sym_by_rid[r.rid]
        sum_sup = sum((chain[u]["supplied"][r.rid] or 0) for u in U if chain[u]["ok"])
        sum_debt = sum((chain[u]["debt"][r.rid] or 0) for u in U if chain[u]["ok"])
        ar = api_by_rid.get(r.rid)
        api_sup = float(ar["summary"]["supplied"]["amount"]["value"]) if ar else None
        api_bor = float(ar["summary"]["borrowed"]["amount"]["value"]) if ar else None
        scale = 10 ** r.decimals
        row = dict(symbol=s, reserve_id=r.rid, underlying=r.underlying, decimals=r.decimals, dynamic_config_key=r.dyn_key,
                   collateral_factor=r.cf, max_liquidation_bonus=r.max_bonus, liquidation_fee=r.liq_fee,
                   price_usd=r.price, price_source=r.source, supplied=r.supplied / scale, debt=r.debt / scale,
                   supplied_usd=r.supplied / scale * r.price, debt_usd=r.debt / scale * r.price,
                   api_cf=float(ar["settings"]["collateralFactor"]["value"]) if ar else None,
                   api_max_bonus=float(ar["settings"]["maxLiquidationBonus"]["value"]) if ar else None,
                   supply_cap=float(ar["settings"]["supplyCap"]["amount"]["value"]) if ar else None,
                   borrow_cap=float(ar["settings"]["borrowCap"]["amount"]["value"]) if ar else None,
                   block=b1, block_ts=_ts_iso(rpc, b1))
        reserve_rows.append(row)
        for kind, onc, users_sum, api_v in (("supplied", r.supplied / scale, sum_sup / scale, api_sup), ("debt", r.debt / scale, sum_debt / scale, api_bor)):
            if onc == 0 and users_sum == 0:
                continue
            d_users = rel_diff(users_sum, onc)
            d_api = rel_diff(api_v, onc) if api_v is not None else None
            agg.append(dict(symbol=s, kind=kind, onchain_reserve=onc, sum_onchain_users=users_sum, api=api_v,
                            rel_users_vs_reserve=d_users, rel_api_vs_reserve=d_api, block=b1))
            if d_users > 0.01 or (d_api is not None and d_api > 0.01):
                results.deviation("S3", f"{s} {kind}: Σusers={users_sum:,.2f}, reserve={onc:,.2f}, API={api_v} differ by >1% at block {b1}.")
    pd.DataFrame(reserve_rows).to_csv(config.DATA / "aave_reserves.csv", index=False)

    # ---- exposure summary ----
    buckets = {k: 0 for k in HF_BUCKETS}
    debt_by_bucket = {k: 0.0 for k in HF_BUCKETS}
    total_debt = 0.0
    for u in U:
        c = chain[u]
        if c["ok"] and (c["debt_usd"] or 0) > 0:
            b = hf_bucket(c["hf"])
            buckets[b] += 1
            debt_by_bucket[b] += c["debt_usd"]
            total_debt += c["debt_usd"]
    coll_by_token = {f"collateral_usd_{row['symbol']}": row["supplied_usd"] for row in reserve_rows if row["collateral_factor"] > 0}
    summary = dict(block_b0=b0, ts_b0=_ts_iso(rpc, b0), block_b1=b1, ts_b1=_ts_iso(rpc, b1), n_users_U=len(U),
                   n_positions=n_pos, n_borrowing_positions=n_borrow, total_debt_usd=total_debt,
                   usdc_reserve_debt=next(r.debt for r in res if r.rid == usdc_rid) / 10 ** usdc_dec,
                   **coll_by_token, **{f"hf_bucket_{k}": v for k, v in buckets.items()},
                   **{f"debt_usd_hf_{k}": v for k, v in debt_by_bucket.items()})
    pd.DataFrame([summary]).to_csv(config.DATA / "exposure_summary.csv", index=False)
    cc = []
    for k in ("hf", "debt_usd", "collateral_usd"):
        cc.append(dict(metric=k, **cross[k], block=b1))
    pd.DataFrame(cc).assign(n_moved_during_read=cross["n_moved_during_read"]).to_csv(config.DATA / "census_crosscheck.csv", index=False)
    pd.DataFrame(agg).to_csv(config.DATA / "census_aggregates.csv", index=False)

    # ---- history ----
    from spike import gaps as G
    try:
        prices, _ = G.fetch_prices()
        closures = timeutil.closures_from_days(G.calendar(prices))
    except Exception:
        closures = []
    liqs = []
    for a in acts:
        if a["__typename"] == "LiquidatedActivity":
            liqs.append({"timestamp": a["timestamp"], "debt_usd": float(a["debt"]["exchange"]["value"]),
                         "collateral_usd": float(a["collateral"]["exchange"]["value"]), "hf": a.get("liquidationHealthFactor")})
    start = timeutil.parse_iso(earliest) if earliest else datetime(2026, 9, 25, tzinfo=timezone.utc)
    end = datetime.fromtimestamp(t_b1, timezone.utc)
    lbs = liquidations_by_session(liqs, closures, start, end)
    lbs.to_csv(config.DATA / "liquidations_by_session.csv", index=False)
    cfg = []
    for r in res:
        cfg.append(dict(level="reserve", symbol=sym_by_rid[r.rid], latest_dynamic_config_key=r.dyn_key,
                        n_keys=r.dyn_key + 1, note="key 0 only: no governance dynamic-config update since listing" if r.dyn_key == 0 else "see keys"))
    user_cfg = [a for a in acts if a["__typename"] == "UpdatedDynamicConfigActivity"]
    for a in user_cfg:
        cfg.append(dict(level="user-position", symbol=sym.get(a["reserve"]["id"]), timestamp=a["timestamp"],
                        cf_before=a["collateralFactor"]["before"]["value"], cf_after=a["collateralFactor"]["after"]["value"],
                        bonus_before=a["maxLiquidationBonus"]["before"]["value"], bonus_after=a["maxLiquidationBonus"]["after"]["value"],
                        fee_before=a["liquidationFee"]["before"]["value"], fee_after=a["liquidationFee"]["after"]["value"]))
    pd.DataFrame(cfg).to_csv(config.DATA / "config_changes.csv", index=False)

    out = dict(spoke=spoke, spoke_name=sp["name"], hub=[h["hub"]["address"] for h in sp["connectedHubs"]], oracle=oracle,
               n_spokes_base=disc["all_spokes"], activities_n=len(acts), activities_earliest=earliest,
               activities_latest=ts[-1] if ts else None, activities_by_type=by_type, holder_counts=holder_counts,
               n_A=us["n_A"], n_H=us["n_H"], n_H_minus_A=us["n_H_minus_A"], n_U=us["n_U"], crosscheck=cross,
               summary=summary, liquidations=len(liqs), liq_by_session=lbs.to_dict("records"),
               user_dynamic_config_updates=len(user_cfg), cu=rpc.cu,
               liquidation_config=sp["liquidationConfig"])
    results.save("s3", out)
    rpc.save_headers()
    return out
