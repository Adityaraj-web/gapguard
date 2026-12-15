"""The E3 selection rule (F09 plan §5, fixed before any run; F1: chosen to show the clearing path, not as evidence).

Candidates: every closure with g for both TSLA and AMZN, except 2020-03-13, 2024-08-02 and 2026-11-20. Each is predicted
with the same code as the dry run (gapguard.demo.predict), the §3 book and F08's anchors.
Qualifies only if (a) at least one lot; (b) every cross with lots fills and sells its whole supply; (c) at least one
borrower gets surplus > 0; (d) no position has HF < 1 after settlement (so no fallback liquidation is needed).
Rank: assets with a filled cross (desc), lots (desc), closure date (latest first). The first one is selected.
"""
from __future__ import annotations

import csv
from pathlib import Path

from gapguard.demo import predict as PR
from gapguard.demo import scenario as SC

EXCLUDED = ("2020-03-13_2020-03-16", "2024-08-02_2024-08-05", "2026-11-20_2026-11-23")
RULE = ("candidates: closures with g for TSLA and AMZN, except 2020-03-13, 2024-08-02, 2026-11-20; qualifies iff "
        "(a) >= 1 lot, (b) every cross with lots fills and sells its whole supply, (c) >= 1 borrower gets surplus > 0, "
        "(d) no position under HF 1 after settlement; rank: assets with a filled cross desc, lots desc, closure date "
        "desc; take the first")


def evaluate(closure_id: str, g: dict[str, float], anchors: dict[str, int], curves: dict[str, dict],
             wallets: dict[str, str]) -> dict:
    s = SC.make(sid=closure_id[:10], closure_id=closure_id, kind="historical-gap", anchors=anchors,
                moves={t: g[t] for t in SC.TICKERS}, curves=curves, sources={})
    p = PR.predict(s, wallets)
    sm = p["summary"]
    with_lots = [c for c in p["crosses"].values() if c["supply"]]
    q = (sm["lots"] >= 1 and all(c["mode"] in PR.X.FILLING and c["sold"] == c["supply"] for c in with_lots)
         and sm["surplus_borrowers"] >= 1 and sm["hf_below_one_after"] == 0 and not p["fallback"])
    return {"closure_id": closure_id, "g_TSLA": g["TSLA"], "g_AMZN": g["AMZN"], "lots": sm["lots"],
            "assets_filled": sm["assets_filled"], "all_sold": sm["all_sold"], "surplus_total": sm["surplus_total"],
            "surplus_borrowers": sm["surplus_borrowers"], "floor_blocked": ";".join(sm["floor_blocked"]),
            "fallback_calls": sm["fallback_calls"], "qualifies": bool(q)}


def rank(gaps: dict[str, dict[str, float]], anchors: dict[str, int], curves: dict[str, dict],
         wallets: dict[str, str]) -> tuple[list[dict], str | None]:
    rows = [evaluate(c, g, anchors, curves, wallets) for c, g in sorted(gaps.items())
            if c not in EXCLUDED and all(t in g for t in SC.TICKERS)]
    rows.sort(key=lambda r: (not r["qualifies"], -r["assets_filled"], -r["lots"], _neg_date(r["closure_id"])))
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    best = rows[0]["closure_id"] if rows and rows[0]["qualifies"] else None
    return rows, best


def _neg_date(cid: str) -> int:
    return -int(cid[:10].replace("-", ""))


def write_csv(rows: list[dict], path: Path) -> None:
    cols = ["rank", "closure_id", "qualifies", "assets_filled", "lots", "all_sold", "surplus_total",
            "surplus_borrowers", "floor_blocked", "fallback_calls", "g_TSLA", "g_AMZN"]
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({c: r[c] for c in cols})
