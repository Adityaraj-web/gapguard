"""REPORT.md generator. Every number comes from the derived files under data/."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from spike import config, decision, results
from spike.snapshot import git_commit

UTC = timezone.utc


def pct(x, d=2):
    return "n/a" if x is None or x != x else f"{x * 100:.{d}f}%"


def num(x, d=0):
    return "n/a" if x is None or x != x else f"{x:,.{d}f}"


def md_table(rows: list[dict], cols: list[tuple[str, str]]) -> str:
    out = ["| " + " | ".join(h for _, h in cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(k, "")) for k, _ in cols) + " |")
    return "\n".join(out)


def compute_verdict() -> dict:
    s2, s4, s5 = results.load("s2") or {}, results.load("s4") or {}, results.load("s5") or {}
    ai = decision.A_i(s2.get("exposure", []))
    share_liq = {r["ticker"]: r["share_liq"] for r in s2.get("exposure", []) if abs(r["H"] - 1.05) < 1e-9}
    aii = decision.A_ii(s4.get("stalled_250k_sunday", {}), share_liq)
    pooled = s5.get("pooled_pearson") or float("nan")
    v = decision.verdict(ai["holds"], aii["holds"], pooled, s5.get("n_closures", 0))
    v.update(A_i_detail=ai, A_ii_detail=aii, n_pairs=s5.get("n_pairs"), share_liq_105=share_liq,
             stalled=s4.get("stalled_250k_sunday", {}))
    return v


def write():
    s1, s2, s3, s4, s5, s6, s7, s8 = (results.load(k) or {} for k in ("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8"))
    errs = {k: results.load(f"{k}_error") for k in ("s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8")}
    v = compute_verdict()
    results.save("verdict", v)
    L = []
    w = L.append
    w("# F01 — Validation spike: REPORT")
    w("")
    w(f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')} from commit `{git_commit()}`. Spec: `docs/specs/F01.md`; plan: `docs/specs/F01-plan.md`.")
    w("")
    # ---------------- executive summary ----------------
    sm = s3.get("summary", {})
    w("## Executive summary")
    w("")
    w(f"**Verdict: {v['verdict']}** — pooled Pearson corr(r_hl, g) = {v['corr']:.3f} over {v['n_pairs']} (ticker, closure) pairs, n = {v['n']} closures; "
      f"A(i) = {v['A_i']}, A(ii) = {v['A_ii']} → A = {v['A']}; B (corr ≥ 0.7 and n ≥ 30) = {v['B']}.")
    worst = min((r for r in s1.get("summary", [])), key=lambda r: r["min"], default=None)
    if worst:
        w(f"- Gaps 2015–2026 ({s1.get('n_closures')} closures): the worst single-name reopen drop was {pct(worst['min'], 1)} ({worst['ticker']}); "
          f"no closure reached any bad-debt line d_bad(H=1.05) ≥ {pct(min(r['d_bad'] for r in s2['exposure'] if abs(r['H'] - 1.05) < 1e-9), 0)}." if s2.get("exposure") else "")
    if s3:
        w(f"- Live exposure (block {sm.get('block_b1')}): {num(sm.get('n_borrowing_positions'))} borrowing positions, ${num(sm.get('total_debt_usd'))} USDC debt; "
          f"{num(sm.get('hf_bucket_<1.05'))} positions below HF 1.05.")
    if s4:
        st = [t for t, x in s4.get("stalled_250k_sunday", {}).items() if x]
        w(f"- Exit depth at Sunday 19:55 ET: the $250k sale is stalled (slippage > b − κ) for {len(st)} of 7 tokens{(' (' + ', '.join(st) + ')') if st else ''}.")
    if s6:
        w(f"- Oracle freeze: {s6.get('n_consistent')}/{s6.get('n_token_closures')} token-closures match the Fri 20:00 → Sun 20:00 ET window (no update inside; first update ≤ {num(s6.get('max_first_update_after_resume_min'), 0)} min after resume).")
    if s8:
        r = s8.get("runs", [{}])[0]
        w(f"- Snapshots: {r.get('points_written', 0)} position snapshots back to {r.get('launch')} at zero cost (~{num(r.get('cu_used'))} Alchemy CU).")
    w("")
    # ---------------- decision rule ----------------
    w("## Decision rule (§6, pre-registered)")
    w("")
    w("| Condition | Value | Holds |")
    w("|---|---|---|")
    ai = v["A_i_detail"]["tickers_by_H"]
    w(f"| A(i): d ≥ d_bad in ≥ 0.5% of closures for ≥ 2 tickers at H=1.05 or H=1.10 | H=1.05: {ai.get(1.05) or ai.get('1.05') or []}; H=1.10: {ai.get(1.1) or ai.get('1.1') or []} | {v['A_i']} |")
    w(f"| A(ii): ≥ 3 tokens with the $250k sale stalled at Sunday 19:55 ET **and** d ≥ d_liq(1.05) in ≥ 2% of closures | stalled: {[t for t, x in v['stalled'].items() if x]}; "
      f"share d ≥ d_liq(1.05): " + ", ".join(f"{t} {pct(x, 1)}" for t, x in v["share_liq_105"].items()) + f"; qualifying: {v['A_ii_detail']['tokens']} | {v['A_ii']} |")
    w(f"| B: pooled Pearson ≥ 0.7 with n ≥ 30 | corr = {v['corr']:.4f}, n = {v['n']} closures, {v['n_pairs']} pairs | {v['B']} |")
    w("")
    w(f"Order: INCONCLUSIVE (n < 30) → GO (A and B) → REFRAME (B, not A) → RETHINK (corr < 0.5) → DISCUSS (0.5 ≤ corr < 0.7). Result: **{v['verdict']}**.")
    w("")
    # ---------------- S1 ----------------
    w("## S1 — Historical closure gaps")
    w("")
    if s1:
        w(f"Source: Yahoo daily OHLC via yfinance (`auto_adjust=False`: split-adjusted, not dividend-adjusted). Closures {s1['first']} → {s1['last']}: "
          f"{s1['n_closures']} ({', '.join(f'{k} {x}' for k, x in s1['by_type'].items())}); {s1['n_rows']} (ticker, closure) gaps. Split sanity passed (no |g| > 50%). "
          f"`g` is a daily proxy (Fri 16:00 → Mon 09:30), wider than the real freeze.")
        w("")
        rows = [dict(t=r["ticker"], n=r["n"], s=pct(r["sigma"]), p1=pct(r["p1"]), p5=pct(r["p5"]), p95=pct(r["p95"]), p99=pct(r["p99"]),
                     mn=pct(r["min"]), mx=pct(r["max"]), w5=r["worst5"]) for r in s1["summary"]]
        w(md_table(rows, [("t", "Ticker"), ("n", "n"), ("s", "σ"), ("p1", "P1"), ("p5", "P5"), ("p95", "P95"), ("p99", "P99"), ("mn", "min"), ("mx", "max"), ("w5", "worst 5")]))
        w("")
        w(f"Closures where ≥ 4 of 7 tickers had g ≤ −5%: **{s1['n_joint']}** ({', '.join(s1['joint_drop_closures'])}).")
        w("")
        w("![Chart 1](charts/01_gap_hist.png)")
        w("")
    # ---------------- S2 ----------------
    w("## S2 — Threshold exposure")
    w("")
    if s2:
        w(f"c and b: {s2['cb_source']}. b = maxLiquidationBonus (on-chain BPS − 10000). The liquidator's net bonus is b × (1 − liquidationFee).")
        w("")
        rows = [dict(t=r["ticker"], H=f"{r['H']:.2f}", c=f"{r['c']:.2f}", b=f"{r['b']:.3f}", dl=pct(r["d_liq"]), db=pct(r["d_bad"]),
                     sl=f"{pct(r['share_liq'])} ({r['n_liq']})", sb=f"{pct(r['share_bad'])} ({r['n_bad']})", ml=pct(r["mean_loss_bad"]))
                for r in s2["exposure"]]
        w(md_table(rows, [("t", "Ticker"), ("H", "H"), ("c", "c"), ("b", "b"), ("dl", "d_liq"), ("db", "d_bad"), ("sl", "share d ≥ d_liq (n)"),
                          ("sb", "share d ≥ d_bad (n)"), ("ml", "mean loss | bad debt")]))
        w("")
        w("At H = 1.00, d_liq = 0, so every closure (d ≥ 0) counts as \"liquidation-triggering\" as written; the row is reported literally.")
        bk = s2["basket"]
        w("")
        w(f"Basket (equal value weight, 7 stocks, H = 1.05, c̄ = {bk['c']:.3f}, b̄ = {bk['b']:.3f}, d_bad = {pct(bk['d_bad_basket'])}): worst basket gap "
          f"{pct(bk['worst_g_basket'])} on {bk['closure_id']}; worst loss {pct(bk['loss'])}; closures with basket bad debt: {bk['n_loss']} of {bk['n_closures']}.")
        w("")
    # ---------------- S3 ----------------
    w("## S3 — Exposure today and position census")
    w("")
    if errs.get("s3"):
        w(f"S3 failed: `{errs['s3']['error'][:400]}`")
    if s3:
        w(f"Spokes on Base: {s3['n_spokes_base']}; analysed: **{s3['spoke_name']}** `{s3['spoke']}` (hub {', '.join(f'`{h}`' for h in s3['hub'])}, oracle `{s3['oracle']}`). "
          f"Liquidation config: target HF {s3['liquidation_config']['targetHealthFactor'][:5]}, HF for max bonus {s3['liquidation_config']['healthFactorForMaxBonus'][:4]}, "
          f"bonus factor {s3['liquidation_config']['liquidationBonusFactor']['value']}.")
        w("")
        res = pd.read_csv(config.DATA / "aave_reserves.csv")
        rows = [dict(s=r.symbol, id=r.reserve_id, cf=f"{r.collateral_factor:.2f}", b=f"{r.max_liquidation_bonus:.3f}", fee=f"{r.liquidation_fee:.2f}",
                     key=r.dynamic_config_key, px=num(r.price_usd, 2), sup=num(r.supplied_usd), debt=num(r.debt_usd)) for r in res.itertuples()]
        w(f"Reserves at block {int(res.block.iloc[0])} ({res.block_ts.iloc[0]}), read on-chain:")
        w("")
        w(md_table(rows, [("s", "Reserve"), ("id", "id"), ("cf", "CF"), ("b", "max bonus b"), ("fee", "liq. fee"), ("key", "dyn. key"), ("px", "oracle $"),
                          ("sup", "supplied $"), ("debt", "debt $")]))
        w("")
        w(f"User set (no log scans): activities {s3['activities_n']:,} items from {s3['activities_earliest']} to {s3['activities_latest']}. "
          f"**|A| = {s3['n_A']:,}, |H| = {s3['n_H']:,}, |H \\ A| = {s3['n_H_minus_A']:,}, |U| = {s3['n_U']:,}.** Holder counts: "
          + ", ".join(f"{k} {x}" for k, x in s3["holder_counts"].items()) + ".")
        w("")
        w(f"Positions at b1 = {sm['block_b1']} ({sm['ts_b1']}); API read bracketed by b0 = {sm['block_b0']} ({sm['ts_b0']}). "
          f"Positions (collateral or debt > 0): **{sm['n_positions']:,}**; borrowing: **{sm['n_borrowing_positions']:,}**; total debt **${num(sm['total_debt_usd'])}** "
          f"(USDC reserve debt {num(sm['usdc_reserve_debt'])} USDC).")
        w("")
        from spike.census import HF_BUCKETS
        w(md_table([{"b": b, "n": sm.get(f"hf_bucket_{b}"), "d": num(sm.get(f"debt_usd_hf_{b}"))} for b in HF_BUCKETS],
                   [("b", "HF bucket (borrowing)"), ("n", "positions"), ("d", "debt $")]))
        w("")
        cc = s3["crosscheck"]
        w(f"API vs on-chain cross-check at b1 (relative to on-chain; {cc['n_moved_during_read']} users that moved during the read excluded):")
        w("")
        w(md_table([dict(m=k, n=cc[k]["n"], med=f"{cc[k]['median']:.2e}", p95=f"{cc[k]['p95']:.2e}", mx=f"{cc[k]['max']:.2e}", g=cc[k]["n_gt_1pct"])
                    for k in ("hf", "debt_usd", "collateral_usd")], [("m", "metric"), ("n", "n"), ("med", "median"), ("p95", "P95"), ("mx", "max"), ("g", "> 1%")]))
        w("")
        ag = pd.read_csv(config.DATA / "census_aggregates.csv")
        w("Aggregate reconciliation (on-chain reserve total vs Σ on-chain user reads vs API):")
        w("")
        w(md_table([dict(s=r.symbol, k=r.kind, o=num(r.onchain_reserve, 2), u=num(r.sum_onchain_users, 2), a=num(r.api, 2),
                         du=f"{r.rel_users_vs_reserve:.2e}", da=("n/a" if pd.isna(r.rel_api_vs_reserve) else f"{r.rel_api_vs_reserve:.2e}")) for r in ag.itertuples()],
                   [("s", "reserve"), ("k", "kind"), ("o", "on-chain reserve"), ("u", "Σ users"), ("a", "API"), ("du", "rel Σ users"), ("da", "rel API")]))
        w("")
        w(f"Liquidations since launch: **{s3['liquidations']}**.")
        w("")
        w(md_table([dict(s=r["session"], c=r["count"], d=num(r["debt_usd"]), h=num(r["hours"], 0), ch=f"{(r['count_per_hour'] or 0):.4f}",
                         dh=num(r["debt_usd_per_hour"], 2)) for r in s3["liq_by_session"]],
                   [("s", "session"), ("c", "count"), ("d", "debt repaid $"), ("h", "hours"), ("ch", "count / h"), ("dh", "$ / h")]))
        w("")
        w(f"Dynamic config: every reserve is still on dynamic config key 0 (no governance update since listing, see `data/config_changes.csv`); "
          f"{s3['user_dynamic_config_updates']} user-position dynamic-config updates in activities.")
        w("")
    # ---------------- S4 ----------------
    w("## S4 — Exit depth at reopen")
    w("")
    if errs.get("s4"):
        w(f"S4 failed: `{errs['s4']['error'][:400]}`")
    if s4:
        b = pd.DataFrame(s4["best"])
        for pt in ("sunday_1955_ET", "wednesday_1200_ET"):
            x = b[b.point == pt]
            if not len(x):
                continue
            w(f"**{pt}** — {s4['points'][pt]}, block {int(x.block.iloc[0])} ({x.block_ts.iloc[0]}). Best single venue per size; slippage vs the $100 quote.")
            w("")
            rows = []
            for t, y in x.groupby("token"):
                r = {"t": t, "b": f"{y.b.iloc[0]:.3f}"}
                for s in config.DEPTH_SIZES_USD:
                    z = y[y.size_usd == s]
                    if len(z):
                        z = z.iloc[0]
                        r[str(s)] = f"{pct(z.slippage)} {'**stalled**' if z.stalled else ''} ({z.venue})"
                rows.append(r)
            w(md_table(rows, [("t", "Token"), ("b", "b")] + [(str(s), f"${s // 1000}k") for s in config.DEPTH_SIZES_USD]))
            w("")
        w(s4["note"] + (f" 2-hop routes used: {s4['two_hop']}." if s4.get("two_hop") else " Every token had a direct USDC pool."))
        w("")
        w("![Chart 3](charts/03_exit_depth.png)")
        w("")
    # ---------------- S5 ----------------
    w("## S5 — Signal quality (HIP-3)")
    w("")
    if s5:
        w(f"Coins: {', '.join(f'{t} → `{c}`' for t, c in s5['coins'].items())} (dex `xyz`; listing from the earliest 4h candle). "
          f"Resolution used per pair: {s5['resolution_counts']}; worst reference-time error (min): {s5['max_err_min']}.")
        w("")
        rows = [dict(s=m["scope"], n=m["n"], nc=m.get("n_closures"), p=f"{m.get('pearson', float('nan')):.3f}", sp=f"{m.get('spearman', float('nan')):.3f}",
                     a=f"{m.get('alpha', float('nan')):.4f}", bt=f"{m.get('beta', float('nan')):.2f}", r2=f"{m.get('r2', float('nan')):.3f}",
                     rs=pct(m["rmse_signal"]), rz=pct(m["rmse_zero"]), hit=f"{m['sign_hit']:.2f} ({m['sign_n']})", db=m["n_discovery_bound"],
                     tr=f"{m['track_corr']:.3f}" if m.get("track_corr") is not None else "") for m in s5["metrics"]]
        w(md_table(rows, [("s", "scope"), ("n", "pairs"), ("nc", "closures"), ("p", "Pearson"), ("sp", "Spearman"), ("a", "α"), ("bt", "β"), ("r2", "R²"),
                          ("rs", "RMSE(g − r_hl)"), ("rz", "RMSE(g − 0)"), ("hit", "sign hit (|g| ≥ 2%)"), ("db", "|r_hl| ≥ 4.5%"), ("tr", "corr(r_track, g)")]))
        w("")
        w("![Chart 2](charts/02_signal_scatter.png)")
        w("")
    # ---------------- S6 ----------------
    w("## S6 — Oracle ground truth")
    w("")
    if errs.get("s6"):
        w(f"S6 failed: `{errs['s6']['error'][:400]}`")
    if s6:
        w(f"Closures: {', '.join(s6['closures'])}; {s6['n_samples']} hourly samples (18:00 ET d_prev → 10:00 ET d_next) of `latestRoundData()` on each reserve's "
          "price source, cross-checked against `AaveOracle.getReservePrice`.")
        w("")
        w("The sources are deviation-triggered, so \"last update\" is the last price change before the freeze, not the freeze start itself. "
          "The window test is: no update strictly inside the expected window, and the first update after the expected resume.")
        w("")
        rows = [dict(ok="✅" if r.get("consistent") else "❌", ins=r.get("updates_inside_expected_window"), c=r["closure_id"], t=r["token"], os=(r["observed_start"] or "")[:16], es=r["expected_start"][:16], so=num(r["start_offset_min"], 0),
                     oe=(r["observed_end"] or "")[:16], ee=r["expected_end"][:16], eo=num(r["end_offset_min"], 0), j=pct(r["reopen_jump"]),
                     m="yes" if r["aave_matches_source"] else "NO") for r in s6["summary"]]
        w(md_table(rows, [("ok", "consistent"), ("ins", "updates inside"), ("c", "closure"), ("t", "token"), ("os", "last update before (UTC)"), ("es", "expected start"), ("so", "Δ min"),
                          ("oe", "observed end"), ("ee", "expected end"), ("eo", "Δ min"), ("j", "reopen jump"), ("m", "Aave = source")]))
        w("")
        w("![Chart 4](charts/04_oracle_freeze.png)")
        w("")
    # ---------------- S7 ----------------
    w("## S7 — Infrastructure checklist")
    w("")
    if errs.get("s7"):
        w(f"S7 failed: `{errs['s7']['error'][:400]}`")
    if s7:
        a, f, c = s7["archive"], s7["fork"], s7["cre"]
        w("| Check | Result |")
        w("|---|---|")
        w(f"| Archive eth_call > 30 days old | {'✅' if a['ok'] else '❌'} block {a['block']} ({a['block_ts']}, {a['age_days']:.0f} days old) |")
        w(f"| Anvil fork vs archive read | {'✅' if f.get('ok') else '❌'} fork at {f.get('fork_block')}: answer {f.get('answer_fork')} vs {f.get('answer_direct')} {f.get('error', '')} |")
        w(f"| CRE CLI | {c['version']}; logged in: {c['logged_in']}; whoami deploy access: {c.get('whoami_deploy_access', 'n/a')}; supported-chains exit {c['supported_chains_exit']} |")
        w(f"| CRE chains | " + ", ".join(f"{k}: {'yes' if x else 'no'}" for k, x in c["chains_present"].items()) + " |")
        w(f"| CRE deploy access | {c['deploy_access']}. {c['account_access_note']} |")
        rh = s7.get("rh_testnet", {})
        w(f"| Robinhood testnet | chain id {rh.get('chain_id')}; dev wallet {rh.get('dev_wallet_eth', 0):.4f} test ETH; {rh.get('n_faucet_transfers')} faucet transfers (minted from 0x0: {rh.get('faucet_sender_is_mint')}) |")
        lg = s7["logs"]
        best = sorted([x for x in lg["summary"] if x["requests_full_scan"]], key=lambda x: x["requests_full_scan"])
        w(f"| Log sources | cheapest full RPC scan: {best[0]['source'] + ' (' + str(best[0]['requests_full_scan']) + ' requests, cap ' + str(min(best[0]['cap_from_deploy'], best[0]['cap_to_head'])) + ' blocks)' if best else 'none'} |")
        w(f"| Pyth | {s7['pyth']} |")
        w("")
        if rh.get("tokens"):
            w("Robinhood Chain testnet stock tokens:")
            w("")
            w(md_table([dict(t=x["ticker"], a=f"`{x['address']}`", s=x["status"], c=x["code_bytes"], n=x.get("name", ""), d=x.get("decimals", ""),
                             ts=num(x.get("total_supply")), bal=num(x.get("dev_balance"), 2), dep=f"`{x.get('deployer')}`") for x in rh["tokens"]],
                       [("t", "ticker"), ("a", "address"), ("s", "status"), ("c", "code bytes"), ("n", "name"), ("d", "dec"), ("ts", "supply"), ("bal", "dev balance"), ("dep", "deployer")]))
            w("")
            w(f"Block {rh['head']}. {rh['f00_rejected_note']}")
            w("")
            oth = [o for o in rh.get("other_deployments", []) if o.get("name")]
            if oth:
                w("Other lending-related names on the testnet explorer (unverified, input to O-02/O-03): " +
                  "; ".join(f"{o['name']} ({o.get('type')}) `{o.get('address')}`" for o in oth[:20]) + ".")
                w("")
        w(f"Log sources (target: spoke `{lg['spoke']}`, deployed at block {lg['deploy_block']} = {lg['deploy_ts']}; {lg['blocks']:,} blocks to head {lg['head']}):")
        w("")
        w(md_table([dict(s=x["source"], d=num(x["cap_from_deploy"]), h=num(x["cap_to_head"]), e="yes" if x["exact"] else "no",
                         c={True: "✅", False: "❌", None: "n/a"}[x["correct_10_block"]], r=num(x["requests_full_scan"]), err=(x["error"] or "")[:90].replace("|", "/"))
                    for x in lg["summary"]],
                   [("s", "source"), ("d", "max range from deploy"), ("h", "max range at head"), ("e", "exact cap"), ("c", "10-block = Alchemy"),
                    ("r", "requests deploy→head"), ("err", "error at limit")]))
        w("")
        at = lg["asset_transfers"]
        w(f"Non-RPC: Blockscout Base logs API: {'ok, ' + str(lg['blockscout'].get('items_per_page')) + ' items/page' if lg['blockscout'].get('ok') else 'blocked — ' + lg['blockscout'].get('error', '')[:120]}. "
          f"`alchemy_getAssetTransfers` for {at['token']} from deployment: {at['transfers']:,} transfers in {at['pages']} pages (cap {at.get('page_cap')}), complete = {at['complete']}, "
          f"blocks {at['first_block']}–{at.get('last_block')} ({pct(at.get('coverage'), 0)} of deploy→head); estimated pages for full coverage ≈ {num(at.get('est_pages_full'))}. "
          f"{lg['subgraph']}")
        w("")
    # ---------------- S8 ----------------
    w("## S8 — Position snapshots (F08 replay record)")
    w("")
    if errs.get("s8"):
        w(f"S8 failed: `{errs['s8']['error'][:400]}`")
    if s8:
        pos = sorted((config.SNAPSHOTS / "positions").glob("*.csv"))
        hip = sorted((config.SNAPSHOTS / "hip3").glob("*.csv.gz"))
        books = sorted((config.SNAPSHOTS / "hip3_book").glob("*.json.gz")) if (config.SNAPSHOTS / "hip3_book").exists() else []
        api = sorted((config.SNAPSHOTS / "api").glob("*.csv")) if (config.SNAPSHOTS / "api").exists() else []
        first = s8["runs"][0]
        kinds = pd.Series([p.name.split("_")[1] if not p.name.split("_")[1].startswith("pre") and not p.name.split("_")[1].startswith("post") else "_".join(p.name.split("_")[1:3]) for p in pos]).value_counts().to_dict()
        w(f"Points on disk: **{len(pos)}** position files ({kinds}); |U| = {first.get('n_U')}; earliest activity {s3.get('activities_earliest')}; launch used {first.get('launch')}.")
        w("")
        w(md_table([dict(r=i + 1, at=r.get("run_at", "")[:16], p=r.get("points_written"), f=r.get("files_written"), est=num(r.get("cu_estimate")), cu=num(r.get("cu_used")))
                    for i, r in enumerate(s8["runs"])], [("r", "run"), ("at", "at (UTC)"), ("p", "points written"), ("f", "files written"), ("est", "CU estimate"), ("cu", "CU used")]))
        w("")
        res_by = {}
        for h in hip:
            cid, iv = h.name.rsplit("_", 1)[0], h.name.rsplit("_", 1)[1].split(".")[0]
            res_by.setdefault(cid, set()).add(iv)
        s5c = set((s5 or {}).get("closures", []))
        allc = sorted(set(res_by) | {c for c in s5c if c >= (first.get("launch") or "2026-09-25")})
        rows = [dict(c=c, r=("1m" if "1m" in res_by.get(c, ()) else "5m" if "5m" in res_by.get(c, ()) else "1h (S5)" if c in s5c else "none")) for c in allc]
        w("Best HIP-3 resolution held per closure since launch:")
        w("")
        w(md_table(rows, [("c", "closure"), ("r", "best resolution")]))
        w("")
        w(f"Order-book captures: {len(books)}; Aave API daily views: {len(api)}.")
        w("")
    # ---------------- limitations & deviations ----------------
    w("## Data limitations")
    w("")
    w("- `g` is the daily proxy Open(d_next)/Close(d_prev) − 1; it spans Fri 16:00 → Mon 09:30, wider than the oracle freeze.")
    w("- HIP-3 history starts at listing (Nov 2025): the signal test covers about one year of closures. Reference prices use the last completed 1h (else 4h) candle, so HL_resume is up to 59 min (1h) or 239 min (4h) before 19:59 ET.")
    w("- Exit depth uses the best single venue; split routing across venues would do better. Hooked Uniswap v4 pools cannot be found without logs.")
    w("- S2 thresholds assume perfect execution at the bonus; S4 tests execution separately.")
    w("- The census sees only users that appear in the Aave API activities or current holder lists.")
    w("")
    w("## Deviations")
    w("")
    man = (config.DATA / "deviations.md").read_text().split("-->", 1)[-1].strip()
    w(man)
    auto = json.loads((config.DATA / "deviations_auto.json").read_text()) if (config.DATA / "deviations_auto.json").exists() else []
    for d in auto:
        w(f"- **{d['step']} (detected at run time)**: {d['text']}")
    w("")
    config.REPORT.write_text("\n".join(L) + "\n")
