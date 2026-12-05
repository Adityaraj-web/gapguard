"""P4: oracle reopen panel. For each closure since launch and each c-token price source: the last update before
the freeze, the first update at or after the 20:00 ET resume (bisection on block number over latestRoundData at
archive blocks; no hourly sampling, no logs), the reopen jump j, and a flag for any update inside the freeze."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

UTC = timezone.utc
LRD = ["uint80", "int256", "uint256", "uint256", "uint80"]   # = spike.oracle.LRD


def first_block(lo: int, hi: int, pred: Callable[[int], bool]) -> tuple[int | None, int]:
    """Smallest b in [lo, hi] with pred(b) true, for a monotone pred. (None, probes) if pred(hi) is false."""
    probes = 1
    if not pred(hi):
        return None, probes
    probes += 1
    if pred(lo):
        return lo, probes
    while hi - lo > 1:                     # invariant: pred(lo) false, pred(hi) true
        mid = (lo + hi) // 2
        probes += 1
        if pred(mid):
            hi = mid
        else:
            lo = mid
    return hi, probes


def reopen_values(pre_answer, pre_updated, at_resume_updated, post_answer, post_updated, post_block_ts,
                  freeze_ts, resume_ts) -> dict:
    return {"j": (post_answer / pre_answer - 1) if post_answer is not None else None,
            "min_after_resume": (post_updated - resume_ts) / 60 if post_updated is not None else None,
            "update_inside_freeze": bool(at_resume_updated > freeze_ts),
            "ts_matches": (post_block_ts == post_updated) if post_updated is not None else None}


# ---------------- chain I/O ----------------
def tokens() -> list[tuple[str, int]]:
    """(symbol, reserve_id) for the 7 model tokens, from the spike's on-chain reserve table."""
    import pandas as pd
    from spike import config as sconfig
    res = pd.read_csv(sconfig.DATA / "aave_reserves.csv")
    return [(f"{t}c", int(res[res.symbol == f"{t}c"].reserve_id.iloc[0])) for t in sconfig.TICKERS]


def oracle_address() -> str:
    from spike.depth import addrs
    return addrs()["aave_oracle"]


def read_sources(rpc, oracle: str, toks, block: int) -> dict[str, str]:
    from spike.chain.multicall import Call, Multicall
    out = Multicall(rpc).call([Call(oracle, "getReserveSource(uint256)", ["uint256"], [rid], ["address"]) for _, rid in toks], block)
    return {sym: v[0] for (sym, _), v in zip(toks, out)}


def read_meta(rpc, srcs: dict[str, str], block: int) -> dict[str, dict]:
    from spike.chain.multicall import Call, Multicall
    syms = list(srcs)
    out = Multicall(rpc).call([Call(srcs[s], "decimals()", [], [], ["uint8"]) for s in syms]
                              + [Call(srcs[s], "description()", [], [], ["string"]) for s in syms], block)
    return {s: {"decimals": out[i][0], "description": out[len(syms) + i][0] if out[len(syms) + i] else None}
            for i, s in enumerate(syms)}


def read_lrd(rpc, srcs: dict[str, str], block: int) -> dict[str, tuple]:
    from spike.chain.multicall import Call, Multicall
    syms = list(srcs)
    out = Multicall(rpc).call([Call(srcs[s], "latestRoundData()", [], [], LRD) for s in syms], block)
    return dict(zip(syms, out))


def lrd_one(rpc, src: str, block: int) -> tuple:
    return rpc.call_fn(src, "latestRoundData()", LRD, block=block)


def iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def closure_rows(rpc, finder, c, toks, oracle, now: datetime, on_probe=None) -> list[dict]:
    from spike.timeutil import expected_freeze
    freeze, resume = expected_freeze(c)
    fts, rts = int(freeze.timestamp()), int(resume.timestamp())
    b_pre = finder.block_at(fts) - 1
    b_res = finder.block_at(rts) - 1
    srcs = read_sources(rpc, oracle, toks, b_res)
    meta = read_meta(rpc, srcs, b_res)
    pre, at_res = read_lrd(rpc, srcs, b_pre), read_lrd(rpc, srcs, b_res)
    his = []
    for h in (3, 12):
        t = resume + timedelta(hours=h)
        if t <= now:
            his.append(finder.block_at(int(t.timestamp())))
    rows = []
    for sym, _ in toks:
        src, dec = srcs[sym], 10 ** meta[sym]["decimals"]
        found, probes, note = None, 0, ""

        def pred(b, src=src, sym=sym):
            u = lrd_one(rpc, src, b)
            if on_probe:
                on_probe(sym, b, rpc.block_ts(b), u)
            return u[3] >= rts

        for hi in his:
            found, p = first_block(b_res + 1, hi, pred)
            probes += p
            if found is not None:
                break
        if found is None:
            note = "no_update_within_12h" if len(his) == 2 else "pending_upper_bound"
        post = lrd_one(rpc, src, found) if found is not None else None
        post_ts = rpc.block_ts(found) if found is not None else None
        v = reopen_values(pre[sym][1] / dec, pre[sym][3], at_res[sym][3], post[1] / dec if post else None,
                          post[3] if post else None, post_ts, fts, rts)
        rows.append(dict(closure_id=c.id, type=c.type, token=sym, source=src, source_description=meta[sym]["description"],
                         decimals=meta[sym]["decimals"], freeze_utc=iso(fts), resume_utc=iso(rts),
                         pre_block=b_pre, pre_block_ts=iso(rpc.block_ts(b_pre)), pre_round_id=pre[sym][0],
                         pre_updated_at=iso(pre[sym][3]), pre_answer=pre[sym][1] / dec,
                         pre_hours_before_freeze=(fts - pre[sym][3]) / 3600,
                         at_resume_block=b_res, at_resume_block_ts=iso(rpc.block_ts(b_res)),
                         at_resume_updated_at=iso(at_res[sym][3]), update_inside_freeze=v["update_inside_freeze"],
                         post_block=found, post_block_ts=iso(post_ts) if post_ts else None,
                         post_round_id=post[0] if post else None, post_updated_at=iso(post[3]) if post else None,
                         post_answer=post[1] / dec if post else None, min_after_resume=v["min_after_resume"],
                         j=v["j"], ts_matches=v["ts_matches"], probes=probes, note=note))
    return rows
