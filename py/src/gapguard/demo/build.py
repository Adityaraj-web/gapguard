"""Build the committed scenario files and selection.csv from F08's pinned inputs (read-only; E10).

Sources: F08's primary freeze snapshot (Base block 69,234,122) for the anchors of historical-gap scenarios (Q4);
py/data/gaps.csv g; depth_summary.csv `latest_pre_resume` curves (Q5); oracle_reopen.csv for 2026-11-20 (Q3).
All through gapguard.replay.inputs, which refuses a data manifest other than F08's pin.
"""
from __future__ import annotations

import pandas as pd

from gapguard import paths
from gapguard.demo import book as BK
from gapguard.demo import scenario as SC
from gapguard.demo import select as SL
from gapguard.replay import inputs as IN

HIST_SOURCES = {
    "anchors": f"F08 primary freeze snapshot {IN.PRIMARY} (Base block 69,234,122): TSLAc/AMZNc oracle prices (Q4)",
    "g": "py/data/gaps.csv (Yahoo close d_prev → open d_next), F08 resume rule round-half-even(anchor·(1+g))",
    "depth": "py/data/depth_summary.csv curve latest_pre_resume (F08 primary depth, Q5)",
    "manifest_sha256": IN.PINNED_MANIFEST,
}
# role → placeholder address used only for the selection rule (real runs predict at the real wallets)
PLACEHOLDER_WALLETS = {r: "0x" + f"{i + 1:02x}" * 20 for i, r in enumerate(BK.ROLES)}


def anchors() -> dict[str, int]:
    b = IN.load_book(IN.PRIMARY)
    return {t: b.prices[IN.TICKERS.index(t)] for t in SC.TICKERS}


def curves() -> dict[str, dict]:
    cs = IN.summary_curves("latest_pre_resume")
    return {t: {"sizes_usd": list(cs[t].xs[1:]), "out_usdc": list(cs[t].ys[1:]), "ref_price": cs[t].ref_price,
                "label": cs[t].label} for t in SC.TICKERS}


def gaps() -> dict[str, dict[str, float]]:
    return IN.gap_table(IN.load_dataset())


def historical(closure_id: str, g: dict[str, float], notes=()) -> dict:
    return SC.make(sid=closure_id[:10], closure_id=closure_id, kind="historical-gap", anchors=anchors(),
                   moves={t: g[t] for t in SC.TICKERS}, curves=curves(), sources=dict(HIST_SOURCES), notes=notes)


def real_reopen(closure_id: str, notes=()) -> dict:
    o = pd.read_csv(paths.DATA / "oracle_reopen.csv")
    o = o[o.closure_id == closure_id]
    a, r, j = {}, {}, {}
    for t in SC.TICKERS:
        row = o[o.token == f"{t}c"].iloc[0]
        a[t], r[t], j[t] = IN.px_int(row.pre_answer), IN.px_int(row.post_answer), float(row.j)
    src = {"anchors": "py/data/oracle_reopen.csv pre_answer (last oracle answer before the freeze)",
           "resume": "py/data/oracle_reopen.csv post_answer (first oracle answer after the 20:00 ET resume), j",
           "depth": HIST_SOURCES["depth"], "manifest_sha256": IN.PINNED_MANIFEST}
    return SC.make(sid=closure_id[:10], closure_id=closure_id, kind="real-reopen", anchors=a, moves=j, resumes=r,
                   curves=curves(), sources=src, notes=notes)


def build_all() -> dict:
    g = gaps()
    rows, best = SL.rank(g, anchors(), curves(), PLACEHOLDER_WALLETS)
    if best is None:
        raise RuntimeError("no closure qualifies under the E3 rule: stop and report")
    SC.DIR.mkdir(parents=True, exist_ok=True)
    SL.write_csv(rows, SC.DIR / "selection.csv")
    out = {}
    s1 = historical("2020-03-13_2020-03-16", g["2020-03-13_2020-03-16"], notes=[
        "fallback band under shipped params (D-023 Q4)",
        "F08 (D-025) counts this closure among the floor-blocked crosses; O-12 handled by option A, D-022 unchanged"])
    s2 = historical(best, g[best], notes=[
        "chosen by the E3 rule to show the clearing path, not as evidence (F1); evidence: F08, D-025",
        f"rule: {SL.RULE}", "ranking: py/demo/scenarios/selection.csv (placeholder wallet addresses, role order)",
        "fallback band under shipped params (D-023 Q4)"])
    s2["selection"] = {"rule": SL.RULE, "csv": "py/demo/scenarios/selection.csv", "rank": 1,
                       "qualifying": sum(1 for r in rows if r["qualifies"]), "candidates": len(rows)}
    s3 = real_reopen("2026-11-20_2026-11-23", notes=[
        "fallback band under shipped params; signal path not exercised (Q3, D-023 Q4)",
        "real oracle reopen (j), not the Yahoo daily gap g"])
    for s in (s1, s2, s3):
        SC.save(s)
        out[s["id"]] = s
    return {"scenarios": list(out), "selected": best, "qualifying": s2["selection"]["qualifying"],
            "candidates": len(rows)}
