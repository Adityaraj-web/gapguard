"""S6: oracle ground truth. Hourly archive reads of each c-token price source across recent closures."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from spike import config, results, timeutil

UTC = timezone.utc
LRD = ["uint80", "int256", "uint256", "uint256", "uint80"]


def detect_freeze(samples: list[tuple[int, int, int]]) -> dict:
    """samples: (sample_ts, answer, updatedAt) sorted by time. The freeze is the longest stretch of a constant
    answer; start = updatedAt when that answer was published; end = updatedAt of the next answer."""
    if not samples:
        return {}
    groups, cur = [], [samples[0]]
    for s in samples[1:]:
        if s[1] == cur[-1][1]:
            cur.append(s)
        else:
            groups.append(cur)
            cur = [s]
    groups.append(cur)
    best_i = max(range(len(groups)), key=lambda i: groups[i][-1][0] - groups[i][0][0])
    g = groups[best_i]
    start = min(x[2] for x in g)
    nxt = groups[best_i + 1] if best_i + 1 < len(groups) else None
    return {"start": start, "end": (min(x[2] for x in nxt) if nxt else None), "frozen_answer": g[0][1],
            "next_answer": nxt[0][1] if nxt else None, "jump": (nxt[0][1] / g[0][1] - 1) if nxt else None,
            "n_samples_frozen": len(g), "updatedAt_changes_in_freeze": len({x[2] for x in g}) - 1}


def run(now: datetime | None = None) -> dict:
    from spike import gaps
    from spike.chain import blocks
    from spike.chain import rpc as R
    from spike.chain.multicall import Call, Multicall

    now = now or datetime.now(UTC)
    rpc = R.base()
    f = blocks.finder_for(rpc)
    mc = Multicall(rpc)
    prices, _ = gaps.fetch_prices()
    closures = timeutil.closures_from_days(gaps.calendar(prices))
    picks = timeutil.s6_closures(closures, now)
    res = pd.read_csv(config.DATA / "aave_reserves.csv")
    s3 = results.load("s3")
    toks = [(t, res[res.symbol == f"{t}c"].iloc[0]) for t in config.TICKERS]
    rows = []
    for c in picks:
        a, b = timeutil.s6_window(c)
        t = a
        while t <= b:
            blk = f.block_at(int(t.timestamp()))
            calls = [Call(r.price_source, "latestRoundData()", [], [], LRD) for _, r in toks]
            calls += [Call(s3["oracle"], "getReservePrice(uint256)", ["uint256"], [int(r.reserve_id)], ["uint256"]) for _, r in toks]
            out = mc.call(calls, blk)
            bts = rpc.block_ts(blk)
            sess = timeutil.classify_session(datetime.fromtimestamp(bts, UTC), closures)
            for i, (tk, r) in enumerate(toks):
                lrd, gp = out[i], out[len(toks) + i]
                rows.append(dict(closure_id=c.id, token=f"{tk}c", sample_time=t.isoformat(), block=blk,
                                 ts=datetime.fromtimestamp(bts, UTC).isoformat(), answer=(lrd[1] / 1e8 if lrd else None),
                                 updatedAt=(datetime.fromtimestamp(lrd[3], UTC).isoformat() if lrd else None),
                                 updatedAt_unix=(lrd[3] if lrd else None), aave_price=(gp[0] / 1e8 if gp else None), session=sess))
            t += timedelta(hours=1)
    df = pd.DataFrame(rows)
    df.to_csv(config.DATA / "oracle_freeze.csv", index=False)
    summ = []
    for (cid, tok), d in df.groupby(["closure_id", "token"]):
        c = timeutil.Closure.from_id(cid)
        e0, e1 = timeutil.expected_freeze(c)
        s = [(int(timeutil.parse_iso(x.ts).timestamp()), x.answer, int(x.updatedAt_unix)) for x in d.itertuples() if x.answer is not None]
        fr = detect_freeze(sorted(s))
        st = datetime.fromtimestamp(fr["start"], UTC) if fr.get("start") else None
        en = datetime.fromtimestamp(fr["end"], UTC) if fr.get("end") else None
        ups = sorted({int(x.updatedAt_unix) for x in d.itertuples() if x.answer is not None})
        inside = [u for u in ups if e0.timestamp() < u < e1.timestamp()]
        first_after = next((u for u in ups if u >= e1.timestamp()), None)
        summ.append(dict(closure_id=cid, token=tok, updates_inside_expected_window=len(inside),
                         first_update_after_resume_min=((first_after - e1.timestamp()) / 60) if first_after else None,
                         consistent=(len(inside) == 0 and first_after is not None and first_after - e1.timestamp() <= 90 * 60), expected_start=e0.isoformat(), expected_end=e1.isoformat(),
                         observed_start=st.isoformat() if st else None, observed_end=en.isoformat() if en else None,
                         start_offset_min=((st - e0).total_seconds() / 60) if st else None,
                         end_offset_min=((en - e1).total_seconds() / 60) if en else None,
                         frozen_answer=fr.get("frozen_answer"), next_answer=fr.get("next_answer"), reopen_jump=fr.get("jump"),
                         updatedAt_changes_in_freeze=fr.get("updatedAt_changes_in_freeze"),
                         aave_matches_source=bool((d.answer.round(8) == d.aave_price.round(8)).all())))
    sm = pd.DataFrame(summ)
    sm.to_csv(config.DATA / "oracle_freeze_summary.csv", index=False)
    # The feeds are deviation-triggered: "observed start" is the last update before the freeze, which can be well
    # before 20:00 ET (e.g. the Black Friday half day). The test of the reported window is: no update strictly inside
    # the expected window, and a first update within 90 min after the expected resume.
    bad = sm[~sm.consistent]
    if len(bad):
        results.deviation("S6", f"{len(bad)} of {len(sm)} token-closures are inconsistent with the expected freeze window "
                                "(update inside it, or no update within 90 min after 20:00 ET resume); see oracle_freeze_summary.csv.")
    fork_block = int(df.block.iloc[len(df) // 2])
    out = dict(closures=[c.id for c in picks], n_samples=len(df), n_consistent=int(sm.consistent.sum()), n_token_closures=len(sm),
               max_first_update_after_resume_min=float(sm.first_update_after_resume_min.max()), summary=sm.to_dict("records"), fork_block=fork_block,
               median_start_offset_min=float(sm.start_offset_min.median()), median_end_offset_min=float(sm.end_offset_min.median()),
               cu=rpc.cu)
    results.save("s6", out)
    f.save(); rpc.save_headers()
    return out
