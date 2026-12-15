"""`gg replay check` (B8 checkpoint): ground truth before the real run, written to py/results/f08/check.json.

- HF check (plan §2.2, B4) on every snapshot the grid uses: the 13 real-weekend freezes (which include the primary and
  the two sensitivity snapshots).
- Real weekends: snapshot price vs oracle_reopen.pre_answer (Q14), own pre_resume and post_open depth points and own
  freeze snapshot (B7).
- Every depth curve the grid uses: concavity, and the m = 1 no-free-money check of the cross against the pool.
"""
from __future__ import annotations

import json

from gapguard.replay import cross as X
from gapguard.replay import depth as DP
from gapguard.replay import inputs as IN
from gapguard.replay import run as RN
from gapguard.replay.inputs import TICKERS


def curve_checks(curves: dict, price: int) -> dict:
    """Per token: concave?, and the worst raised − pool value (USDC units) over a grid of supplies and gaps at m = 1."""
    out = {}
    k = X.unit_factor(8, 6)
    for t, c in curves.items():
        worst = -10**30
        for gap in (-0.15, -0.05, 0.0):
            p_res = int(price * (1 + gap))
            lo = int(price * 0.95)
            fl = X.floor_price(lo, 10_550)
            d = X.tick_size(price)
            res = X.reserve_price(fl, p_res, 10_550)
            mt = X.min_tick(fl, d, res)
            pool = DP.make_pool(c, p_res)
            for usd in (5e3, 5e4, 2e5, 1e6, 5e6):
                supply = int(usd / (p_res / 1e8) * 1e8)
                bids, st = DP.build_bids(pool, fl, d, mt, supply)
                r = X.clear_ticks(bids, fl, d, supply, k, res)
                if r.sold:
                    ex = r.raised - int(pool.value(pool.notional(r.sold)) * 1e6) - len(bids)
                    worst = max(worst, ex)
        out[t] = {"concave": c.is_concave(), "max_excess_units": worst if worst > -10**30 else None}
    return out


def no_debt_acf(book, mk) -> int:
    """Diagnostic only (D1 covers HF-check failures): positions without debt whose avg_cf disagrees with the port."""
    from gapguard.replay import engine as EN
    n = 0
    for i in range(len(book.keys)):
        if book.debts[i] or book.avg_cf[i] is None:
            continue
        a = EN.account(book.amounts[i], 0, book.spcx[i], book.prices, mk)
        if a.total_collateral_value and abs(a.weighted / (1e4 * a.total_collateral_value) - book.avg_cf[i]) > 1e-9:
            n += 1
    return n


def run() -> dict:
    ds = IN.load_dataset()
    reserves = IN.load_reserves()
    real = IN.real_weekends(ds)
    res = {"manifest_sha256": ds.manifest_sha256, "snapshots": [], "price_mismatches": [], "b7_missing_depth":
           IN.check_real_depth([r.closure_id for r in real]), "curves": {}}
    names = sorted({r.snapshot for r in real} | {IN.PRIMARY, *IN.SENSITIVITY})
    off_rows = []
    for n in names:
        b = IN.load_book(n)
        mk = IN.market_for(b, reserves)
        r = IN.hf_check(b, mk)
        r["n_fails"] = len(r["fails"])
        r["fails"] = r["fails"][:20]
        off = IN.infer_off(b, mk)                       # D1; raises if any failure has no unique match
        b2 = IN.apply_off(b, off)
        r2 = IN.hf_check(b2, mk)
        r["after_d1"] = {"ok": r2["ok"], "n_fails": len(r2["fails"]), "max_abs_diff": r2["max_abs_diff"],
                         "max_avg_cf_diff": r2["max_avg_cf_diff"], "n_off_rows": len({o["position_key"] for o in off})}
        r["no_debt_avg_cf_mismatch"] = no_debt_acf(b, mk)
        r["ok"] = r2["ok"]
        res["snapshots"].append(r)
        off_rows += [{k: v for k, v in o.items() if not k.startswith("_")} for o in off]
    res["collateral_off_rows"] = len(off_rows)
    for rw in real:
        b = IN.load_book(rw.snapshot)
        for j, t in enumerate(TICKERS):
            if b.prices[j] != rw.pre_answer[t]:
                res["price_mismatches"].append({"closure_id": rw.closure_id, "ticker": t, "snapshot": b.prices[j],
                                                "pre_answer": rw.pre_answer[t]})
    prim = IN.load_book(IN.PRIMARY)
    px = dict(zip(TICKERS, prim.prices))
    sets = {f"summary:{c}": IN.summary_curves(c) for c in ("latest_pre_resume", "median", "worst_250k")}
    sets["post_open:latest"] = IN.latest_post_open()[1]
    for rw in real:
        for pt in ("pre_resume", "post_open"):
            sets[f"{pt}:{rw.closure_id}"] = IN.point_curves(pt, rw.closure_id)
    for name, cs in sets.items():
        res["curves"][name] = {t: curve_checks({t: cs[t]}, px[t])[t] for t in TICKERS}
    res["ok"] = (all(s["ok"] for s in res["snapshots"]) and not res["b7_missing_depth"])
    res["free_money_violations"] = [(n, t) for n, cs in res["curves"].items() for t, v in cs.items()
                                    if v["max_excess_units"] is not None and v["max_excess_units"] > 0]
    res["non_concave"] = [(n, t) for n, cs in res["curves"].items() for t, v in cs.items() if not v["concave"]]
    from gapguard.util import write_if_changed
    import pandas as pd
    cols = ["snapshot", "position_key", "token", "debt_usd", "hf"]
    write_if_changed(RN.RESULTS / "collateral_off.csv",
                     pd.DataFrame(off_rows, columns=cols).sort_values(["snapshot", "position_key", "token"])
                     .to_csv(index=False, float_format="%.8g"))
    write_if_changed(RN.RESULTS / "check.json", json.dumps(res, indent=1, sort_keys=True) + "\n")
    return res
