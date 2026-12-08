"""M5: results/f03/REPORT.md and charts, from the committed outputs of fit / eval / vectors (no refitting except chart 4)."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd

from gapguard import paths
from gapguard.model.band import MODES

K = ("freeze", "mid", "late", "resume")


def pct(x, d=1) -> str:
    return "n/a" if x is None or x != x else f"{100 * x:.{d}f}%"


def f4(x) -> str:
    return f"{x:.4f}"


def _write_bytes(p: Path, b: bytes) -> bool:
    if p.exists() and p.read_bytes() == b:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b)
    return True


# ---------------- charts ----------------
def charts(M: pd.DataFrame, lp: pd.DataFrame, ds, out: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from gapguard.model import evaluate as E
    from gapguard.model import fit as F

    def save(fig, name):
        b = io.BytesIO()
        fig.savefig(b, format="png", dpi=110, metadata={"Software": None})
        plt.close(fig)
        return name if _write_bytes(out / name, b.getvalue()) else None

    bands = [("signal", "signal (HIP-3)"), ("fallback_same_pairs", "fallback"), ("shipped", "shipped (after w)")]
    ch = []
    # 1 coverage vs nominal
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.8), sharey=False)
    for ax, (m, a) in zip(axs, MODES.items()):
        for i, (b, lab) in enumerate(bands):
            v = [M[(M.band == b) & (M.checkpoint == k) & (M.group == "all") & (M.level == m)].coverage.iloc[0] for k in K]
            ax.bar([j + (i - 1) * 0.27 for j in range(4)], v, 0.27, label=lab)
        ax.axhline(1 - a, color="k", lw=1, ls="--", label=f"nominal {pct(1 - a, 0)}")
        if m == "normal":
            ax.axhline(0.93, color="r", lw=1, ls=":", label="rule 1/2 gate 93%")
        ax.set_xticks(range(4), K)
        ax.set_ylim(0.85 if m == "normal" else 0.9, 1.005)
        ax.set_title(f"LOCO coverage of g, {m} ({pct(1 - a, 0)})")
    axs[0].legend(fontsize=7, loc="lower left")
    fig.tight_layout()
    ch.append(save(fig, "01_coverage.png"))
    # 2 width
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    for i, (b, lab) in enumerate(bands):
        v = [M[(M.band == b) & (M.checkpoint == k) & (M.group == "all") & (M.level == "normal")].width.iloc[0] for k in K]
        ax.bar([j + (i - 1) * 0.27 for j in range(4)], v, 0.27, label=lab)
    ax.set_xticks(range(4), K)
    ax.set_ylabel("mean width (hi_ret − lo_ret)")
    ax.set_title("Mean normal-band width per checkpoint (LOCO)")
    ax.legend(fontsize=7)
    fig.tight_layout()
    ch.append(save(fig, "02_width.png"))
    # 3 y vs band at resume ordered by r
    s = lp[(lp.band == "signal") & (lp.checkpoint == "resume")].sort_values(["r", "closure_id", "ticker"]).reset_index(drop=True)
    sh = lp[(lp.band == "shipped") & (lp.checkpoint == "resume")].set_index(["closure_id", "ticker"]).loc[
        list(zip(s.closure_id, s.ticker))].reset_index()
    fig, ax = plt.subplots(figsize=(10, 4))
    x = range(len(s))
    ax.fill_between(x, sh.normal_lo, sh.normal_hi, color="0.85", step="mid", label="shipped band (normal)")
    ax.plot(x, s.normal_lo, color="C0", lw=0.7, label="signal band (normal)")
    ax.plot(x, s.normal_hi, color="C0", lw=0.7)
    miss = (s.y < sh.normal_lo) | (s.y > sh.normal_hi)
    ax.scatter([i for i in x if not miss[i]], s.y[~miss], s=6, color="k", label="g (held out)")
    ax.scatter([i for i in x if miss[i]], s.y[miss], s=12, color="r", label="g outside shipped band")
    ax.set_ylim(-0.2, 0.2)
    ax.set_xlabel("held-out pairs at resume, ordered by r_resume")
    ax.set_ylabel("return vs Friday close")
    ax.set_title("Held-out gap g vs band at resume (y clipped to ±20%; NVDA 2026-11-20_23 g = +33% off-scale)")
    ax.legend(fontsize=7, loc="upper left")
    fig.tight_layout()
    ch.append(save(fig, "03_resume_band.png"))
    # 4 analysis A: j vs g-calibrated (shipped) and j-calibrated bands at freeze
    k = "freeze"
    jj = ds.signals_gj[ds.signals_gj.checkpoint == k][["ticker", "closure_id", "j"]]
    g = lp[(lp.band == "shipped") & (lp.checkpoint == k)].merge(jj, on=["ticker", "closure_id"])
    jc = E.loco(F.pairs(ds.signals_gj, k, "j"), ds.gaps).rename(columns={"normal_lo": "jl", "normal_hi": "jh"})
    g = g.merge(jc[["ticker", "closure_id", "jl", "jh"]], on=["ticker", "closure_id"]).sort_values(["r", "closure_id", "ticker"]).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(10, 4))
    x = range(len(g))
    ax.fill_between(x, g.normal_lo, g.normal_hi, color="0.85", step="mid", label="g-calibrated shipped band (normal)")
    ax.fill_between(x, g.jl, g.jh, color="C1", alpha=0.35, step="mid", label="j-calibrated LOCO band (normal, report only)")
    ax.scatter(x, g.j, s=8, color="k", label="oracle reopen jump j")
    ax.set_xlabel("token-closures since launch at freeze, ordered by r_freeze")
    ax.set_ylabel("return vs frozen oracle price P")
    ax.set_title("Analysis A: reopen jump j vs bands at freeze")
    ax.legend(fontsize=7, loc="upper left")
    fig.tight_layout()
    ch.append(save(fig, "04_analysis_a_j.png"))
    return [c for c in ch if c]


# ---------------- text ----------------
def mrow(M, band, k, m, group="all") -> dict:
    r = M[(M.band == band) & (M.checkpoint == k) & (M.group == group) & (M.level == m)]
    return r.iloc[0].to_dict() if len(r) else None


def mtable(M, rows) -> list[str]:
    out = ["| Band | Checkpoint | Level | n | Coverage | Below lo | Above hi | Mean width | Winkler |", "|---|---|---|---|---|---|---|---|---|"]
    for band, k, m, g in rows:
        r = mrow(M, band, k, m, g)
        if r is None:
            continue
        lab = band if g == "all" else f"{band} ({g})"
        out.append(f"| {lab} | {k} | {m} | {int(r['n'])} | {pct(r['coverage'])} | {int(r['miss_below'])} | {int(r['miss_above'])} | "
                   f"{pct(r['width'], 2)} | {f4(r['winkler'])} |")
    return out


def build(fit: dict, dec: dict, M: pd.DataFrame, an: dict, params: dict, vec: dict, ds, history: list | None = None) -> str:
    sha = ds.manifest_sha256
    C = dec["checkpoints"]
    L = []
    a = L.append
    a("# F03 — Gap band model: calibration report")
    a("")
    a(f"Generated by `gg model report` from `py/data/manifest.json` sha256 `{sha}`. "
      f"Params sha256 `{vec['params_sha256']}` ({params['version']}). Plan: `docs/specs/F03-plan.md` (amendments A1–A3).")
    a("")
    a("## Summary")
    a("")
    n_sig = sum(C[k]["use_signal"] for k in K)
    a(f"- **What ships:** {'the HIP-3 signal at ' + ', '.join(k for k in K if C[k]['use_signal']) if n_sig else 'the fallback band (no signal) at every checkpoint'}, "
      f"under the pre-registered M3 rules applied as written.")
    a("- **Why not the signal:** the signal band reaches ≥ 93% LOCO normal coverage at every checkpoint. It is not at least 10% narrower than the fallback band on the same held-out pairs, so rule 1 fails at every checkpoint (table below).")
    a(f"- **Shipped coverage:** after widening (rule 2), the shipped band's LOCO normal coverage of g is "
      + ", ".join(f"{k} {pct(C[k]['shipped_coverage_after_w'])} (w = {C[k]['widen_w']:.4f})" for k in K) + ".")
    a(f"- **Fallback (all {params['fallback']['n_closures']} closures):** LOCO normal coverage is {pct(dec['fallback']['coverage_after_w'])}, so w = {dec['fallback']['widen_w']:.4f}.")
    a("- **Against the reopen jump j** (analysis A): the g-calibrated band is conservative. See the analyses and the closing O-11 section; they are report-only and change nothing.")
    a("")
    a("## Data used")
    a("")
    a(f"- **`signals.csv`:** HIP-3 r_k with target g (the daily gap, Friday 16:00 close → next open). Pairs per checkpoint: "
      + ", ".join(f"{k} {fit['checkpoints'][k]['n_pairs']} pairs / {fit['checkpoints'][k]['n_closures']} closures" for k in K) + ".")
    a(f"- **`gaps.csv`** (added in M0): {params['fallback']['n']} gaps over {params['fallback']['n_closures']} closures, used for σ_t and the fallback. "
      "The spec says 651 closures; the count follows the dataset, and Monday's rebuild adds 2026-12-04_07.")
    a(f"- **`oracle_reopen.csv` / `dex_weekend.csv`:** j and r_dex for {an['A']['resume']['n']} token-closures ({an['A']['resume']['n_closures']} closures) since launch. Used only in analyses A and B.")
    a("")
    a("## Fit (full sample)")
    a("")
    a("σ_t (std of g over all closures, ddof 1): " + ", ".join(f"{t} {v:.6f}" for t, v in params["sigma"].items()) + ".")
    a("")
    a("| Checkpoint | β_k (no intercept) | α (OLS, reference only) | normal q_lo / q_hi | stress q_lo / q_hi | n |")
    a("|---|---|---|---|---|---|")
    for k in K:
        f = fit["checkpoints"][k]
        a(f"| {k} | {f['beta']:.4f} | {f['alpha_ref']:.5f} | {f['normal']['q_lo']:.3f} / {f['normal']['q_hi']:.3f} | "
          f"{f['stress']['q_lo']:.3f} / {f['stress']['q_hi']:.3f} | {f['n_pairs']} |")
    fb = fit["fallback"]
    a(f"| fallback | 0 | — | {fb['normal']['q_lo']:.3f} / {fb['normal']['q_hi']:.3f} | {fb['stress']['q_lo']:.3f} / {fb['stress']['q_hi']:.3f} | {fb['n']} |")
    a("")
    ntm = {k: C[k]["rule1"]["n_train_min"] for k in K}
    kmin = min(ntm, key=ntm.get)
    cl = [f"{k} {m}" for k in K for m in MODES if fit["checkpoints"][k][m]["clamped"]] + [f"fallback {m}" for m in MODES if fb[m]["clamped"]]
    a(f"{'Clamped quantiles: ' + ', '.join(cl) + '.' if cl else 'No quantile is clamped.'} The minimum unclamped n is "
      f"{dec['thresholds']['min_n_normal']} for normal and {dec['thresholds']['min_n_stress']} for stress; the smallest LOCO training set is "
      f"`{kmin}`, with {ntm[kmin]} pairs.")
    a("")
    a("## LOCO evaluation (M2)")
    a("")
    a("Each closure is held out with all of its tickers. β, σ_t and the quantiles are refitted without it, so nothing is evaluated in sample. Widths are in return space.")
    a("")
    rows = [(b, k, m, "all") for k in K for m in MODES for b in ("signal", "signal_per_ticker", "fallback_same_pairs", "shipped")]
    rows += [(b, "pooled", m, "all") for m in MODES for b in ("signal", "fallback_same_pairs", "shipped")]
    L += mtable(M, rows)
    a("")
    a("Fallback evaluated LOCO over every closure since 2015, including the F01 joint-drop closures:")
    a("")
    L += mtable(M, [("fallback_all", "all", m, "all") for m in MODES] + [("fallback_all_widened", "all", m, "all") for m in MODES]
                + [("fallback_all_widened", "all", m, "joint_drop") for m in MODES]
                + [("fallback_all", "all", "normal", f"type={t}") for t in ("WEEKEND", "LONG", "MIDWEEK")])
    a("")
    a(f"The joint-drop closures ({len(dec['joint_drop_closures'])}: {', '.join(dec['joint_drop_closures'])}) all predate the HIP-3 listing, so the signal band has "
      f"{dec['joint_drop_signal_pairs']} pairs there (Deviation 2).")
    a("")
    a("Signal band by closure type and by signal resolution (report only):")
    a("")
    grp = sorted(set(M[(M.band == "signal") & (M.group != "all")].group))
    L += mtable(M, [("signal", k, "normal", g) for k in ("freeze", "resume") for g in grp])
    a("")
    a("## Decisions (M3, pre-registered, applied as written)")
    a("")
    r4 = dec["rule4"]
    a(f"**Rule 4 (per-ticker β, applied first):** pooled LOCO normal Winkler score {f4(r4['is_pooled'])} vs per-ticker {f4(r4['is_ticker'])}. "
      f"The improvement is {pct(r4['improvement'], 2)}, which does not exceed the 5% threshold. Pooled β ships." if not r4["per_ticker"] else
      f"**Rule 4:** per-ticker β improves the Winkler score by {pct(r4['improvement'], 2)} > 5%. Per-ticker β ships.")
    a("")
    a("| Checkpoint | use_signal | Signal cov (normal) | Signal width | Fallback width (same pairs) | Reason | Shipped cov before w | w | Shipped cov after w | Shipped stress cov |")
    a("|---|---|---|---|---|---|---|---|---|---|")
    for k in K:
        d, r1 = C[k], C[k]["rule1"]
        a(f"| {k} | {'yes' if d['use_signal'] else 'no'} | {pct(r1['coverage'])} ({r1['covered']}/{r1['n']}) | {pct(r1['width_signal'], 2)} | "
          f"{pct(r1['width_fallback'], 2)} | {r1['reason']} | {pct(d['shipped_coverage_before_w'])} | {d['widen_w']:.4f} | "
          f"{pct(d['shipped_coverage_after_w'])} | {pct(d['stress_coverage_after_w'])} |")
    a("")
    a("- **Rule 2.** w is the exact smallest multiplier that reaches 93% on the LOCO pairs. It is chosen on the same results that report coverage, so the after-w coverage is in sample in w (one scalar).")
    a("- **Rule 3.** Stress coverage is reported, not gated.")
    a("")
    if history:
        from gapguard.model import runs
        a("## Earlier runs")
        a("")
        a("One line per distinct outcome of `gg model eval` (`results/f03/runs.jsonl`, append-only). M3 rules unchanged across runs.")
        a("")
        L.extend(runs.table(history, ds.manifest_sha256))
        a("")
    a("## Analysis A — the shipped band against the oracle reopen jump j (report only)")
    a("")
    a("The protocol-relevant reopen is the oracle's first update, about 0.5 min after 20:00 ET (CONTEXT, 2026-12-06). These are out-of-fold, g-calibrated shipped bands, scored on j. DEX widening uses r_dex at the same checkpoint.")
    a("")
    a("| Checkpoint | Level | n | Coverage of j | Below / above | Mean width | Width / 95% range of j | With DEX widening: coverage (widened) | Coverage of g, same rows |")
    a("|---|---|---|---|---|---|---|---|---|")
    for k in K:
        A = an["A"][k]
        for m in MODES:
            x = A[m]
            a(f"| {k} | {m} | {A['n']} | {pct(x['no_dex']['coverage'])} | {x['no_dex']['miss_below']} / {x['no_dex']['miss_above']} | "
              f"{pct(x['no_dex']['width'], 2)} | {x['width_over_j_range']:.2f}× | {pct(x['with_dex']['coverage'])} ({x['dex_widened']}) | "
              f"{pct(x['g_coverage_same_rows'])} |")
    a("")
    a(f"The empirical 95% range of j is {pct(an['A']['resume']['j_range_95'], 2)} and the mean |j| is {pct(an['A']['resume']['j_abs_mean'], 2)}.")
    a("")
    a("## Analysis B — DEX-centred band vs HIP-3 bands, against j at resume (report only)")
    a("")
    B = an["B"]
    def c3(v):
        return "n/a" if v is None else f"{v:.3f}"
    a(f"LOCO over the {B['DEX_centred']['n_closures']} closures since launch. corr(r_dex_resume, j) = {c3(B['corr']['r_dex_resume_j'])}, "
      f"corr(r_resume, j) = {c3(B['corr']['r_resume_j'])}, corr(g, j) = {c3(B['corr']['g_j'])} (n = {B['corr']['n']}).")
    a("")
    dn = an.get("dropped_nan", {})
    if dn:
        a("Rows of signals.csv left out for missing values, per analysis: fit, M2 and M3 (need g) "
          f"{dn['fit']['rows']} rows ({len(dn['fit']['closures'])} closures); analyses A and B (need g and j) "
          f"{dn['analysis_A_B']['rows']} rows ({len(dn['analysis_A_B']['closures'])} closures).")
        a("")
    a("| Band | Centre | Level | n | Coverage of j | Below / above | Mean width | Winkler | Estimable |")
    a("|---|---|---|---|---|---|---|---|---|")
    for name, cen in (("B1_hip3_g_calibrated", "shipped (g-calibrated)"), ("B2_hip3_j_calibrated", "β·r_resume, β fitted on j"),
                      ("DEX_centred", "r_dex (β = 1)")):
        for m in MODES:
            x = B[name][m]
            est = "yes" if x["estimable"] else f"no (training n {B[name]['n_train_min']} < 199)"
            a(f"| {name} | {cen} | {m} | {B[name]['n']} | {pct(x['coverage'])} | {x['miss_below']} / {x['miss_above']} | {pct(x['width'], 2)} | "
              f"{f4(x['winkler'])} | {est} |")
    a("")
    a(f"*{B['label']}*")
    a("")
    a("## Charts")
    a("")
    for c, t in (("01_coverage.png", "LOCO coverage vs nominal"), ("02_width.png", "Mean width"), ("03_resume_band.png", "Held-out g vs band at resume"),
                 ("04_analysis_a_j.png", "Analysis A: j vs bands at freeze")):
        a(f"- {t}: `charts/{c}`")
    a("")
    a("## Deviations")
    a("")
    devs = [
        "**Gap table.** `py/data` had no all-closure gap table. M0 added `gaps.csv` to F02's P3 and to the manifest (owner decision); `signals.csv` is byte-identical.",
        "**Joint-drop coverage.** All 6 F01 joint-drop closures predate HIP-3, so they are reported for the fallback only.",
        "**Closure count.** The spec's \"651 closures\" follows the dataset; it becomes 652 after the 2026-12-04_07 rebuild.",
        "**Signal age.** 63 training pairs (4h candles) have signal age > 90 min. They are kept as recorded; `max_signal_age_min` applies only at run time.",
        "**Reference points.** r_k and g are measured from 16:00 ET. P (the frozen oracle) is the last pre-freeze update, which can come hours later and tracks after-hours trading. j runs from P to the first update after 20:00 ET. r_freeze ≠ 0 shows the drift.",
        "**Target mismatch.** g includes Monday pre-market news that no weekend signal sees. On NVDA 2026-11-20_23, g = +33.1% (Yahoo close 125.53 → open 167.04, confirmed by HIP-3 5m candles: 136 → 164 at Mon 09:00 ET) while r_resume = +6.3% and j = +2.8%. "
        "Over the HIP-3 era, std(g/σ_t) is 1.19 against 1.00 over all closures (`scripts/diag_band_width.py`). This widens the signal quantiles relative to the long-run fallback, which is the mechanism behind rule 1.",
        "**Two resume times.** A band exists for τ in [freeze_utc, resume_utc): the `resume` checkpoint is 19:59 ET and the oracle resumes at 20:00 ET.",
        "**Schema additions.** `n_pairs`, `n_closures`, `clamped`, `fallback.widen_w`, `fallback.n` and `fallback.n_closures` in params. `fallbackLo`, `synthetic_params` and `selection_cases` in vectors. Extra modules `dataset`, `conformal` and `analysis`.",
        "**Interpretations.**\n  - Rule 1 compares widths on the same held-out pairs.\n  - σ_t is refitted per LOCO fold.\n  - w multiplies both levels.\n  - A `use_signal = false` checkpoint ships the fallback quantiles × that checkpoint's w. A missing or stale signal uses `fallback.widen_w`.",
        "**Min-width clamp.** It never binds with the fitted σ, so the clamp vectors use `synthetic_params` (ticker TINY). The same synthetic params turn the signal on, so the signal path is covered too.",
        "**Signal resolution.** `signals.csv` uses 5m signals for 3 closures (F02 D2).",
    ]
    for i, d in enumerate(devs, 1):
        a(f"{i}. {d}")
    a("")
    a("## Limitations")
    a("")
    a("- **Proxy target.** g spans Friday 16:00 to Monday 09:30, wider than the oracle freeze, so the band is conservative for the oracle reopen. Analysis A measures how much.")
    a("- **Short history.** HIP-3 covers about one year: 59 closures, 4 of them MIDWEEK. Signals are 1h/4h before November 2026, which blurs r.")
    a("- **Thin tail data.** Stress (99%) coverage rests on few tail events. The joint-drop history exists only for the fallback.")
    a("- **In-sample w.** w is chosen on the LOCO results it is then reported against.")
    a("")
    a("## Input to O-11 (target g vs j)")
    a("")
    a("Pre-registered (amendment A3): the shipped target stays g whatever these numbers show. This section presents them side by side, with no recommendation.")
    a("")
    A2 = an["A2"]
    a(f"At `{A2['checkpoint']}` (the band risk mode and the cross floor), token-closures since launch, max bonus {pct(A2['max_bonus'])}:")
    a("")
    a("- borrow haircut = 1 − lo/P")
    a("- floor distance = 1 − lo·(1 − maxBonus)/P")
    a("")
    a("| Band | Level | Coverage of j | Haircut mean / median / P95 | Floor distance mean / median / P95 |")
    a("|---|---|---|---|---|")
    fz = an["A"]["freeze"]

    def trio(s):
        return f"{pct(s['mean'], 2)} / {pct(s['median'], 2)} / {pct(s['p95'], 2)}"
    for m in MODES:
        p = A2["g_calibrated"][m]["pooled"]
        a(f"| g-calibrated (shipped) | {m} | {pct(fz[m]['no_dex']['coverage'])} | {trio(p['haircut'])} | {trio(p['floor_distance'])} |")
    pj = A2["j_calibrated"]["normal"]["pooled"]
    a(f"| j-calibrated (LOCO) | normal | {pct(A2['j_calibrated']['coverage_of_j']['normal']['coverage'])} | {trio(pj['haircut'])} | {trio(pj['floor_distance'])} |")
    a("| j-calibrated (LOCO) | stress | not estimable | not estimable | not estimable |")
    a("")
    a("Per ticker, normal level, haircut mean (g-calibrated → j-calibrated):")
    a("")
    a("| Ticker | g-calibrated haircut | j-calibrated haircut | g-calibrated floor distance | j-calibrated floor distance |")
    a("|---|---|---|---|---|")
    for t in sorted(A2["g_calibrated"]["normal"]["per_ticker"]):
        g = A2["g_calibrated"]["normal"]["per_ticker"][t]
        j = A2["j_calibrated"]["normal"]["per_ticker"].get(t)
        a(f"| {t} | {pct(g['haircut']['mean'], 2)} | {pct(j['haircut']['mean'], 2) if j else 'n/a'} | {pct(g['floor_distance']['mean'], 2)} | "
          f"{pct(j['floor_distance']['mean'], 2) if j else 'n/a'} |")
    a("")
    a(f"Analysis A at the same checkpoint: the g-calibrated normal band covers {pct(fz['normal']['no_dex']['coverage'])} of j with mean width "
      f"{pct(fz['normal']['no_dex']['width'], 2)} ({fz['normal']['width_over_j_range']:.2f}× the 95% range of j). "
      f"The j-calibrated band has {A2['j_calibrated']['n']} pairs over {A2['j_calibrated']['coverage_of_j']['n_closures']} closures "
      f"and a minimum training n of {A2['j_calibrated']['n_train_min']}.")
    return "\n".join(L) + "\n"


def run() -> dict:
    from gapguard.model import dataset
    from gapguard.util import write_if_changed
    ds = dataset.load()
    R = paths.RESULTS
    fit = json.loads((R / "fit.json").read_text())
    dec = json.loads((R / "decisions.json").read_text())
    an = json.loads((R / "analysis.json").read_text())
    params = json.loads((paths.PARAMS / "band_params.json").read_text())
    vec = json.loads((paths.PARAMS / "band_vectors.json").read_text())
    for name, d in (("fit.json", fit), ("decisions.json", dec), ("analysis.json", an), ("band_params.json", params), ("band_vectors.json", vec)):
        if d["data_manifest_sha256"] != ds.manifest_sha256:
            raise RuntimeError(f"{name} was made from another dataset: rerun gg model fit / eval / vectors")
    M = pd.read_csv(R / "metrics.csv")
    lp = pd.read_csv(R / "loco_pairs.csv")
    ch = charts(M, lp, ds, R / "charts")
    from gapguard.model import runs
    rep = write_if_changed(R / "REPORT.md", build(fit, dec, M, an, params, vec, ds, runs.load(runs.RUNS)))
    return {"report_changed": rep, "charts_changed": ch}
