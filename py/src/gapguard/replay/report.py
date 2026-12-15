"""`gg replay report`: py/results/f08/{REPORT.md, headline.json, charts/1–4} from summary.json and the run CSVs.

Every headline number is taken from summary.json exactly as computed and cites its run id (F08 spec §7.3, plan §5).
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd

from gapguard.replay import run as RN

LABEL = "Labelled historical replay"
METRIC_NAMES = {"m1_usd": "M1 liquidatable debt at resume", "m2a_usd": "M2a stuck at resume",
                "m2b_usd": "M2b unresolved after post_open", "m3_usd": "M3 borrower cost", "m4_usd": "M4 bad debt",
                "spcx_unmodelled_usd": "unmodelled (SPCX)", "fee_usd": "protocol fee (in M3)",
                "surplus_usd": "surplus returned"}


def money(x: float | None) -> str:
    if x is None:
        return "n/a"
    if x != x:                                   # NaN: no eligible position in that closure (presentation)
        return "—"
    a = abs(x)
    s = "-" if x < 0 else ""
    if a >= 1e6:
        return f"{s}${a / 1e6:,.2f}M"
    if a >= 1e3:
        return f"{s}${a / 1e3:,.1f}k"
    return f"{s}${a:,.0f}"


def _runs(summary: dict) -> dict:
    return summary["runs"]


def not_better(prim: dict) -> tuple[list[str], list[str]]:
    """Plan §5: not better if the Gapguard sum is larger (M2a, M2b, M3, M4) or M5 ≤ 0. Also lists ties.
    D4: a metric on which the floor-blocked closures make Gapguard worse is named too, even if the total is better."""
    worse, equal = [], []
    for m in ("m2a_usd", "m2b_usd", "m3_usd", "m4_usd"):
        a, b = prim["sq"][m]["sum"], prim["gg"][m]["sum"]
        if b > a:
            worse.append(METRIC_NAMES[m].split(" ", 1)[0])
        elif b == a:
            equal.append(METRIC_NAMES[m].split(" ", 1)[0])
    if prim["m5"]["m5_usd"]["mean"] <= 0:
        worse.append("M5")
    fb = prim.get("floor_blocked") or {}
    for m, d in (fb.get("gg_minus_sq") or {}).items():
        if d > 0:
            worse.append(f"{METRIC_NAMES[m].split(' ', 1)[0]} in the {fb['closures']} closures with floor-blocked "
                         f"crosses (+{money(d)})")
    return worse, equal


def headline(summary: dict, commit: str) -> dict:
    R = _runs(summary)
    p = R["primary"]
    s = p["summary"]
    rid = p["run_id"]
    worse, equal = not_better(s)
    h = {
        "label": LABEL, "data_manifest_sha256": summary["manifest_sha256"], "git_commit": commit,
        "primary_run_id": rid, "positions_block": 69_234_122, "n_closures": s["n_closures"],
        "A_sq_stuck_at_resume_usd": s["sq"]["m2a_usd"]["sum"], "B_gg_stuck_at_resume_usd": s["gg"]["m2a_usd"]["sum"],
        "C_sq_unresolved_usd": s["sq"]["m2b_usd"]["sum"], "D_gg_unresolved_usd": s["gg"]["m2b_usd"]["sum"],
        "E_sq_worst_closure_stuck": [s["sq"]["m2a_usd"]["worst_closure"], s["sq"]["m2a_usd"]["max"]],
        "F_gg_worst_closure_stuck": [s["gg"]["m2a_usd"]["worst_closure"], s["gg"]["m2a_usd"]["max"]],
        "G_sq_borrower_cost_usd": s["sq"]["m3_usd"]["sum"], "H_gg_borrower_cost_usd": s["gg"]["m3_usd"]["sum"],
        "I_sq_bad_debt_usd": s["sq"]["m4_usd"]["sum"], "J_gg_bad_debt_usd": s["gg"]["m4_usd"]["sum"],
        "K_capacity_removed_usd_per_weekend": {k: s["m5"]["m5_usd"][k] for k in ("mean", "min", "max", "p5", "p95")},
        "floor_blocked": s.get("floor_blocked"),
        "M1_liquidatable_usd": s["sq"]["m1_usd"]["sum"],
        "not_better_on": worse, "equal_on": equal,
        "run_ids": {k: v["run_id"] for k, v in R.items()},
    }
    if "real-weekends" in R:
        rs = R["real-weekends"]["summary"]
        h["real_weekends"] = {"run_id": R["real-weekends"]["run_id"], "n": rs["n_closures"],
                              "closures_with_eligible": rs["closures_with_eligible"],
                              **{f"{w}_{m}": rs[w][m]["sum"] for w in ("sq", "gg") if w in rs
                                 for m in ("m1_usd", "m2a_usd", "m2b_usd", "m3_usd", "m4_usd")}}
    return h


def headline_sentence(h: dict) -> str:
    worse = "; ".join(h["not_better_on"]) or "none"
    k = h["K_capacity_removed_usd_per_weekend"]
    return (f"{LABEL}: applying the {h['n_closures']} weekend and holiday gaps of 2015–2026 to today's Aave V4 positions "
            f"(Base block {h['positions_block']:,}) and today's measured pool depth, **{money(h['A_sq_stuck_at_resume_usd'])}** "
            f"of liquidatable debt would have been stuck at the reopen under the status quo, against "
            f"**{money(h['B_gg_stuck_at_resume_usd'])}** with Gapguard's opening cross (pool-arbitrage demand only, m = 1), "
            f"and **{money(h['C_sq_unresolved_usd'])}** vs **{money(h['D_gg_unresolved_usd'])}** unresolved after the open, "
            f"summed over all closures (worst closure **{money(h['E_sq_worst_closure_stuck'][1])}** vs "
            f"**{money(h['F_gg_worst_closure_stuck'][1])}**). This is a model: 48 of 51 real liquidations through F01 were "
            f"on weekdays. Borrowers would have paid **{money(h['G_sq_borrower_cost_usd'])}** vs "
            f"**{money(h['H_gg_borrower_cost_usd'])}** in liquidation cost, lenders would have lost "
            f"**{money(h['I_sq_bad_debt_usd'])}** vs **{money(h['J_gg_bad_debt_usd'])}**, and risk mode removes "
            f"**{money(k['mean'])}** of borrowing capacity on frozen prices per weekend (mean; min–max "
            f"{money(k['min'])}–{money(k['max'])}, P5–P95 {money(k['p5'])}–{money(k['p95'])}). "
            f"Gapguard is not better on: **{worse}**.")


def _table(rows: list[list], head: list[str]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(x) for x in r) + " |" for r in rows]
    return "\n".join(out)


def _load(out: Path, rid: str) -> pd.DataFrame:
    return pd.read_csv(out / "runs" / f"{rid}.csv")


def build(out: Path = RN.RESULTS, commit: str | None = None, ctx=None) -> dict:
    from gapguard.util import write_if_changed
    if commit is None:
        from spike.snapshot import git_commit
        commit = git_commit()
    summary = json.loads((out / "summary.json").read_text())
    R = _runs(summary)
    h = headline(summary, commit)
    p = R["primary"]
    s, rid = p["summary"], p["run_id"]
    df = _load(out, rid)
    ck = out / "check.json"
    off_note = "n/a"
    if ck.exists():
        cj = json.loads(ck.read_text())
        prim_ck = [x for x in cj["snapshots"] if x["snapshot"] == "2026-12-12_freeze_69234122"]
        if prim_ck:
            off_note = f"{prim_ck[0]['no_debt_avg_cf_mismatch']} (primary snapshot)"
    md = [f"# F08 — {LABEL}: status quo vs Gapguard", "",
          f"Data manifest `{summary['manifest_sha256'][:16]}…`, git `{commit}`, primary run `{rid}`. "
          "Pre-registration: `docs/specs/F08-plan.md`. Every number below is from `summary.json` / `runs/<run_id>.csv`.", "",
          "## Executive summary", "", headline_sentence(h) + f" (run `{rid}`)", ""]
    if h["equal_on"]:
        md.append(f"- Equal in both worlds: {', '.join(h['equal_on'])}.")
    if "real_weekends" in h:
        rw = h["real_weekends"]
        md.append(f"- Real weekends since launch (run `{rw['run_id']}`, reported separately, not part of the replay): "
                  f"{rw['n']} closures, {rw['closures_with_eligible']} with eligible positions; liquidatable "
                  f"{money(rw.get('sq_m1_usd'))}; stuck at resume {money(rw.get('sq_m2a_usd'))} (status quo) vs "
                  f"{money(rw.get('gg_m2a_usd'))} (Gapguard); bad debt {money(rw.get('sq_m4_usd'))} vs "
                  f"{money(rw.get('gg_m4_usd'))}.")
    fb = s.get("floor_blocked") or {}
    md.append(f"- Floor-blocked crosses (lots enlisted, freeze-band floor above P_resume, nothing sells; D-022): "
              f"{fb.get('crosses', 0)} crosses in {fb.get('closures', 0)} closures; Gapguard − status quo there: "
              + ", ".join(f"{METRIC_NAMES[m].split(' ', 1)[0]} {'+' if v > 0 else ''}{money(v)}"
                          for m, v in (fb.get("gg_minus_sq") or {}).items()) + ".")
    md.append("- M5 is nearly flat across weekends (positions are fixed; only the LOCO band changes).")
    md += ["", "## Method and inputs", "",
           "- Positions: freeze snapshot `2026-12-12_freeze_69234122` (Base block 69,234,122), integers; SPCX counted in "
           "HF at its frozen price, never seized (plan §2.3).",
           "- Gaps: P_resume = P_freeze · (1 + g) per token for each of the closures in `py/data/gaps.csv`.",
           "- Depth: `depth_summary` `latest_pre_resume` at resume, the latest `post_open` point for the retry; pool "
           "re-centred at P_resume (USD-invariant, Q5).",
           "- Bands: F03 fallback band, leave one closure out (σ, quantiles and both widen factors without the closure); "
           "the cross floor and the borrow price use the freeze-checkpoint band.",
           "- Status quo: largest debt first, liquidator sells seized − fee, goes ahead if proceeds ≥ repay · 1.005; "
           "stuck debt retried at post_open on a fresh curve.",
           "- Gapguard: risk mode at the freeze (M5), opening cross per token (D-022 floor and reserve, ticks 10 bps, "
           "≤ 64 lots, ≤ 256 bids, ≥ 10 USDC), pool-arbitrage demand × m (m = 1), unsold collateral to post_open.",
           f"- LOCO widen factors that differ from the shipped ones: {summary.get('loco_w_changed')} closures.", "",
           "## M1–M4 (primary)", ""]
    rows = []
    for m in ("m1_usd", "m2a_usd", "m2b_usd", "m3_usd", "fee_usd", "m4_usd", "spcx_unmodelled_usd", "surplus_usd"):
        for w in ("sq", "gg"):
            x = s[w][m]
            rows.append([METRIC_NAMES[m], {"sq": "status quo", "gg": "Gapguard"}[w], money(x["sum"]), money(x["mean"]),
                         money(x["p99"]), money(x["max"]), x["worst_closure"] or "—", x["n_positive"]])
    md += [_table(rows, ["metric", "world", "sum", "mean / closure", "P99 / closure", "worst", "worst closure",
                         "closures > 0"]), ""]
    cr = s["gg"].get("cross", {})
    a8 = cr.get("a8", {})
    md += ["## Opening cross diagnostics and the A8 comparison", "",
           f"- Crosses {cr.get('crosses')}, modes {cr.get('modes')}, reserve binds in {cr.get('reserve_binds')} "
           f"({cr.get('reserve_bind_share', 0):.1%}); lot-cap hits {cr.get('lot_cap_hits')}; bids {cr.get('bids')} "
           f"(merged increments {cr.get('bid_merges')}, upward remainders {cr.get('bid_upward')}, coarsened crosses "
           f"{cr.get('bid_coarsened')}, demand ticks below the reserve {cr.get('ticks_below_reserve')}).",
           f"- Sold {money(cr.get('sold_usd'))} of {money(cr.get('supply_usd'))} supplied (at P_resume); raised "
           f"{money(cr.get('raised_usd'))}. m = 1 crosses raising more than the pool for the same quantity: "
           f"{cr.get('free_money_closures')} closures.",
           f"- On the lots: cross cost {money(a8.get('cross_cost_usd'))}; the same lots at the actual bonus "
           f"{money(a8.get('a8_actual_bonus_usd'))} (sold part {money(a8.get('a8_actual_bonus_sold_usd'))}); at the max "
           f"bonus {money(a8.get('a8_max_bonus_usd'))} (sold part {money(a8.get('a8_max_bonus_sold_usd'))}).",
           f"- Tokens whose freeze-band cross floor sits above P_resume (the cross cannot sell): "
           f"{s.get('floor_above_resume')} token-closures.", *no_demand_lines(ctx), "",
           "## M5 and M6", ""]
    m5 = s["m5"]
    md += [_table([[k, money(v["mean"]), money(v["min"]), money(v["p5"]), money(v["p95"]), money(v["max"])]
                   for k, v in m5.items() if isinstance(v, dict)],
                  ["quantity (per weekend)", "mean", "min", "P5", "P95", "max"]), "",
           f"Risk levels: STRESS tokens (max per closure) {m5.get('stress_tokens_max')}. Borrow-cap context: Aave's USDC "
           "borrow cap was $21M at block 65,965,204 (stale).", "",
           _table([[k, f"{v:.2%}" if isinstance(v, float) else v] for k, v in s["m6"].items()], ["M6 coverage", "value"]), ""]
    jd = RN_joint(df)
    md += ["## Joint-drop closures (F01 S1)", "", jd, ""]
    md += ["## Worst 10 closures (primary)", ""]
    for m in ("m2a_usd", "m2b_usd", "m3_usd", "m4_usd"):
        for w in ("sq", "gg"):
            lst = s[w][m]["worst10"]
            md.append(f"- {METRIC_NAMES[m]}, {w}: " + (", ".join(f"{c} {money(v)}" for c, v in lst) or "none"))
    md += ["", "## Sensitivity (one at a time)", ""]
    rows = []
    for name, r in R.items():
        ss = r["summary"]
        if "sq_by_seed" in ss:
            b = ss["sq_by_seed"]
            rows.append([name, r["run_id"], *(f"{money(b[m]['mean'])} [{money(b[m]['p5'])}, {money(b[m]['p95'])}]"
                                              for m in ("m2a_usd", "m2b_usd", "m3_usd", "m4_usd")), "—", "—", "—", "—", "—"])
            continue
        if "sq" not in ss:
            continue
        rows.append([name, r["run_id"], *(money(ss["sq"][m]["sum"]) for m in ("m2a_usd", "m2b_usd", "m3_usd", "m4_usd")),
                     *(money(ss["gg"][m]["sum"]) if "gg" in ss else "—" for m in ("m2a_usd", "m2b_usd", "m3_usd", "m4_usd")),
                     money(ss["m5"]["m5_usd"]["mean"]) if "m5" in ss else "—"])
    md += [_table(rows, ["run", "id", "SQ M2a", "SQ M2b", "SQ M3", "SQ M4", "GG M2a", "GG M2b", "GG M3", "GG M4",
                         "M5 mean"]), "",
           "order-random shows the status quo over 200 seeds: mean [P5, P95] of the per-seed sums.", ""]
    if "usdc-1e8" in R:
        d2 = _load(out, R["usdc-1e8"]["run_id"])
        a = df[df.world == "sq"].set_index("closure_id")
        b = d2[d2.world == "sq"].set_index("closure_id")
        flips = int((a.n_eligible.fillna(0) != b.n_eligible.fillna(0)).sum())
        dm1 = float((a.m1_usd.fillna(0) - b.m1_usd.fillna(0)).abs().max())
        md += [f"USDC at 1e8 instead of the sidecar price (A3 bound): {flips} closures change their eligible count; "
               f"max |ΔM1| per closure {money(dm1)}.", ""]
    if "real-weekends" in R:
        dr = _load(out, R["real-weekends"]["run_id"])
        rows = []
        for c, g in dr.groupby("closure_id"):
            sq, gg = g[g.world == "sq"].iloc[0], g[g.world == "gg"].iloc[0]
            rows.append([c, sq.get("snapshot"), int(sq.n_eligible), money(sq.get("m1_usd", 0)),
                         money(sq.get("m2a_usd", 0)), money(gg.get("m2a_usd", 0)), money(sq.get("m3_usd", 0)),
                         money(gg.get("m3_usd", 0)), int(sq.get("dex_widened", 0)), f"{sq.gap_min:+.2%}"])
        md += ["## Real weekends since launch (separate from the replay)", "",
               _table(rows, ["closure", "snapshot", "eligible", "M1", "SQ M2a", "GG M2a", "SQ M3", "GG M3",
                             "DEX-widened bands", "min j"]),
               "", f"Snapshot price vs `pre_answer` mismatches: {len(R['real-weekends']['notes'].get('price_mismatches', []))}.", ""]
    md += ["## Limitations", "",
           "- Daily-proxy gaps (Yahoo close → open) stand in for the oracle's reopen jump; the oracle jump j is smaller "
           "(F03 Analysis A).",
           "- Static positions: nobody tops up, repays or adds positions in response to a gap.",
           "- Single-venue depth: the deepest c-token/USDC pool at one block; pool re-centred at the reopened price (Q5; "
           "B2 is the alternative).",
           "- Modelled demand: cross bidders are pool arbitrageurs (m = 1) — no outside bidders; m = 2, 4 are assumptions.",
           "- No gas, no MEV, no partial-block timing; liquidators are rational at κ = 0.5 %.",
           "- Lots are enlisted largest collateral first; the F07 keeper enlists in bundle asset order (F09 limitation).",
           "- The cross fallback is modelled at post_open, not at crossEndsAt (resume + 1 h).",
           "- Not-enabled collateral (D1, deviation from §2.2): the snapshot has no collateral-enabled flag. For every "
           "HF-check failure the disabled token is inferred as the unique one whose removal reproduces both the "
           "snapshot's hf and avg_cf, and is left out of HF and seizure (`collateral_off.csv`). Positions without debt "
           f"cannot be checked by HF; {off_note} of them show an avg_cf mismatch of the same kind and are left as "
           "supplied, which overstates M5 capacity for those positions. Follow-up (not F08): store the on-chain flag in "
           "the spike snapshot (a D-014 deviation like D-024).",
           "- The port assumes drawnIndex = RAY (on-chain 1.0063 RAY at block 69,234,122; totals unaffected) and "
           "premium = 0 (SPCX has risk premium 1000); the HF check confirms total debt (D3).",
           "", "## Presentation-only changes after the run", "",
           "No rule, parameter or metric definition changed after the first real run (F08-plan.md §10). Changes:",
           "- `fix(f08)`: the per-closure cross count is kept in the run CSV (it was dropped with the traced per-cross "
           "list), so the cross diagnostics above are filled in. A rerun left every other CSV column and every "
           "summary.json value identical; run ids unchanged.",
           "- Missing values (no eligible position in a closure) are shown as \"—\" instead of \"$nan\".",
           "- The M5 table has no sum over closures (D2): mean, min, P5, P95 and max per weekend.",
           "- The no-demand crosses are broken down (floor-blocked, under the 10-USDC minimum bid, other).",
           "", "## Charts", "", "1. `charts/1_m3_per_closure.png` · 2. `charts/2_stuck_vs_gap.png` · "
           "3. `charts/3_worst_closure.png` · 4. `charts/4_m5_per_closure.png`", ""]
    text = "\n".join(md) + "\n"
    changed = [n for n, t in (("REPORT.md", text), ("headline.json", json.dumps(h, indent=1, sort_keys=True) + "\n"))
               if write_if_changed(out / n, t)]
    changed += charts(df, summary, out, ctx)
    return {"changed": changed, "headline": headline_sentence(h)}


def no_demand_breakdown(ctx=None) -> dict:
    """Presentation only: replay the primary with tracing (same model, inputs and rules) and classify every cross that
    found no demand: floor above P_resume (D4), whole-cross demand under the 10-USDC minimum bid (B1), or other."""
    from gapguard.replay import bands as BD
    from gapguard.replay import cross as X
    from gapguard.replay import depth as DP
    from gapguard.replay import engine as EN
    from gapguard.replay import inputs as IN
    ctx = ctx or RN.context(real=False)
    book = ctx.book(IN.PRIMARY)
    mk = IN.market_for(book, ctx.reserves)
    res, post = IN.summary_curves("latest_pre_resume"), ctx.post_open[1]
    out = {"crosses": 0, "no_demand": 0, "floor_blocked": 0, "under_min_bid": 0, "other": 0,
           "floor_blocked_supply_usd": 0.0, "under_min_bid_supply_usd": 0.0, "under_min_bid_max_usd": 0.0,
           "other_supply_usd": 0.0}
    for c in ctx.closures:
        pr = IN.resume_prices(book.prices, ctx.gaps.get(c, {}))
        lo = tuple(BD.bands_for(ctx.loco, c, t, book.prices[j])[("freeze", "normal")].lo for j, t in enumerate(IN.TICKERS))
        ci = EN.ClosureInputs(c, book.prices, pr, lo, {t: DP.make_pool(res[t], pr[j]) for j, t in enumerate(IN.TICKERS)},
                              {t: DP.make_pool(post[t], pr[j]) for j, t in enumerate(IN.TICKERS)})
        r = EN.replay_closure(book, mk, ci, RN.order_size, trace=True)
        for x in ((r.get("worlds") or {}).get("gg") or {}).get("crosses", []):
            if not x["supply"]:
                continue
            out["crosses"] += 1
            if x["mode"] != X.NO_DEMAND:
                continue
            out["no_demand"] += 1
            j = IN.TICKERS.index(x["ticker"])
            usd = EN.coll_usd(x["supply"], pr[j])
            if x["floor"] > pr[j]:
                out["floor_blocked"] += 1
                out["floor_blocked_supply_usd"] += usd
            elif x["stats"]["dropped_total"]:
                out["under_min_bid"] += 1
                out["under_min_bid_supply_usd"] += usd
                out["under_min_bid_max_usd"] = max(out["under_min_bid_max_usd"], usd)
            else:
                out["other"] += 1
                out["other_supply_usd"] += usd
    return out


def no_demand_lines(ctx=None) -> list[str]:
    b = no_demand_breakdown(ctx)
    return [f"- Crosses with no demand: {b['no_demand']} of {b['crosses']}. Floor above P_resume: {b['floor_blocked']} "
            f"({money(b['floor_blocked_supply_usd'])} of collateral at P_resume); whole-cross pool demand under the "
            f"10-USDC minimum bid: {b['under_min_bid']} ({money(b['under_min_bid_supply_usd'])} in all, largest "
            f"{money(b['under_min_bid_max_usd'])}); other: {b['other']} ({money(b['other_supply_usd'])}). Their lots go to "
            "the normal path at post_open. (Presentation-only breakdown, traced replay of the primary.)"]


def RN_joint(df: pd.DataFrame) -> str:
    from gapguard.replay import inputs as IN
    rows = []
    for c in IN.joint_drops():
        g = df[df.closure_id == c]
        if g.empty:
            rows.append([c, "not in dataset"] + ["—"] * 7)
            continue
        sq, gg = g[g.world == "sq"].iloc[0], g[g.world == "gg"].iloc[0]
        rows.append([c, f"{sq.gap_min:+.1%}", int(sq.n_eligible), money(sq.get("m1_usd", 0) or 0),
                     f"{money(sq.get('m2a_usd', 0) or 0)} / {money(gg.get('m2a_usd', 0) or 0)}",
                     f"{money(sq.get('m2b_usd', 0) or 0)} / {money(gg.get('m2b_usd', 0) or 0)}",
                     f"{money(sq.get('m3_usd', 0) or 0)} / {money(gg.get('m3_usd', 0) or 0)}",
                     f"{money(sq.get('m4_usd', 0) or 0)} / {money(gg.get('m4_usd', 0) or 0)}", money(sq.m5_usd)])
    return _table(rows, ["closure", "min g", "eligible", "M1", "M2a SQ / GG", "M2b SQ / GG", "M3 SQ / GG",
                         "M4 SQ / GG", "M5"])


def charts(df: pd.DataFrame, summary: dict, out: Path, ctx=None) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from gapguard.util import write_if_changed  # noqa: F401
    od = out / "charts"
    od.mkdir(parents=True, exist_ok=True)
    changed = []

    def save(fig, name):
        b = io.BytesIO()
        fig.savefig(b, format="png", dpi=110, metadata={"Software": None})
        plt.close(fig)
        p = od / name
        if not p.exists() or p.read_bytes() != b.getvalue():
            p.write_bytes(b.getvalue())
            changed.append(f"charts/{name}")

    sq = df[df.world == "sq"].set_index("closure_id")
    gg = df[df.world == "gg"].set_index("closure_id")
    act = sq.index[sq.n_eligible.fillna(0) > 0]
    # 1: M3 per closure
    fig, ax = plt.subplots(figsize=(10, 4))
    if len(act):
        order = sq.loc[act, "m3_usd"].fillna(0).sort_values(ascending=False).index
        x = range(len(order))
        ax.bar([i - 0.2 for i in x], sq.loc[order, "m3_usd"].fillna(0), width=0.4, label="status quo", color="#8c8c8c")
        ax.bar([i + 0.2 for i in x], gg.loc[order, "m3_usd"].fillna(0), width=0.4, label="Gapguard", color="#2f6db5")
        ax.legend(frameon=False)
    ax.set_title(f"M3 borrower cost per closure with eligible positions ({LABEL.lower()})")
    ax.set_ylabel("USD")
    ax.set_xlabel("closures, sorted by status-quo cost")
    save(fig, "1_m3_per_closure.png")
    # 2: stuck vs gap
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.scatter(sq.gap_wavg * 100, sq.m2a_usd.fillna(0), s=12, label="status quo", color="#8c8c8c")
    ax.scatter(gg.gap_wavg * 100, gg.m2a_usd.fillna(0), s=12, label="Gapguard", color="#2f6db5", marker="x")
    ax.set_xlabel("collateral-weighted gap (%)")
    ax.set_ylabel("M2a stuck at resume (USD)")
    ax.set_title("Stuck debt at the reopen vs gap size")
    ax.legend(frameon=False)
    save(fig, "2_stuck_vs_gap.png")
    # 3: worst closure, step by step (status quo calls vs the cross price), from a traced rerun
    fig, ax = plt.subplots(figsize=(9, 4.2))
    tr = worst_trace(summary, ctx)
    if tr:
        ax.plot(range(1, len(tr["sq"]) + 1), [t["avg_price"] for t in tr["sq"]], "o-", color="#8c8c8c",
                label="status quo: liquidator's average sale price / oracle (attempts in order)")
        for c in tr["crosses"]:
            ax.axhline(c["price_rel"], color="#2f6db5", lw=1.5, label=f"Gapguard cross {c['ticker']} price / oracle")
        ax.axhline(1 / 1.055, color="#c44", ls=":", lw=1, label="max-bonus price (1 / 1.055)")
        ax.set_title(f"Worst closure {tr['closure_id']} ({tr['ticker']}): sequential sales vs one clearing price")
        ax.set_xlabel("liquidation attempt")
        ax.set_ylabel("price / oracle at resume")
        ax.legend(frameon=False, fontsize=7)
    save(fig, "3_worst_closure.png")
    # 4: M5 per closure
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.plot(range(len(sq)), sq.m5_usd, lw=0.8, color="#2f6db5")
    ax.set_title("M5 weekend borrowing capacity removed by risk mode, per closure (nearly flat: fixed positions)")
    ax.set_ylabel("USD")
    ax.set_xlabel("closures, chronological")
    save(fig, "4_m5_per_closure.png")
    return changed


def worst_trace(summary: dict, ctx=None) -> dict | None:
    """Rerun the primary on its worst closure (by status-quo M2a, else M3) with tracing, for chart 3."""
    from gapguard.replay import bands as BD
    from gapguard.replay import depth as DP
    from gapguard.replay import engine as EN
    from gapguard.replay import inputs as IN
    s = summary["runs"]["primary"]["summary"]
    c = s["sq"]["m2a_usd"]["worst_closure"] or s["sq"]["m3_usd"]["worst_closure"]
    if not c:
        return None
    ctx = ctx or RN.context(real=False)
    book = ctx.book(IN.PRIMARY)
    mk = IN.market_for(book, ctx.reserves)
    pr = IN.resume_prices(book.prices, ctx.gaps.get(c, {}))
    res, post = IN.summary_curves("latest_pre_resume"), ctx.post_open[1]
    lo = tuple(BD.bands_for(ctx.loco, c, t, book.prices[j])[("freeze", "normal")].lo for j, t in enumerate(IN.TICKERS))
    ci = EN.ClosureInputs(c, book.prices, pr, lo, {t: DP.make_pool(res[t], pr[j]) for j, t in enumerate(IN.TICKERS)},
                          {t: DP.make_pool(post[t], pr[j]) for j, t in enumerate(IN.TICKERS)})
    out = EN.replay_closure(book, mk, ci, RN.order_size, trace=True)
    w = out["worlds"]
    calls = w["sq"]["trace"]["resume"]
    if not calls:
        return None
    tk = max(set(t["ticker"] for t in calls), key=lambda x: sum(1 for t in calls if t["ticker"] == x))
    j = IN.TICKERS.index(tk)
    sq_pts = [{"avg_price": (t["proceeds"] / 1e6) / (t["qty"] * pr[j] / 1e16) if t["qty"] else 0.0}
              for t in calls if t["ticker"] == tk]
    crosses = [{"ticker": x["ticker"], "price_rel": x["price"] / pr[j]} for x in w["gg"]["crosses"]
               if x["ticker"] == tk and x["sold"]]
    return {"closure_id": c, "ticker": tk, "sq": sq_pts, "crosses": crosses}


def run() -> dict:
    return build()
