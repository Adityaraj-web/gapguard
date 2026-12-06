# F03 plan — Gap band model

Branch `f03-band-model`. Spec `docs/specs/F03.md`; decisions D-011 and D-012. Approved 2026-12-06 with owner amendments A1–A3 (end of this file).

## Context
F01 found a real but partial weekend signal (pooled corr(r_hl, g) = 0.617). F03 turns it into an honest interval: a conformal band per checkpoint, evaluated leave-one-closure-out (LOCO). Pre-registered rules (§M3) decide which checkpoints ship the signal. The result is frozen into `py/params/band_params.json` plus golden vectors that F07 (TypeScript) must reproduce. F08 imports `gapguard.model.band.compute`.

Dataset at plan time: `py/data/manifest.json` sha256 `16a0866d…3cd365`. Adding `gaps.csv` (step M0) will change this hash.

## Pairs per checkpoint (current dataset, `signals.csv`)
Every row has `r_k` and `g`. There are no NaNs (1,604 rows).

| Checkpoint | n pairs | n closures | AAPL | AMZN | GOOGL | META | MSFT | NVDA | TSLA | With `j` (since launch) |
|---|---|---|---|---|---|---|---|---|---|---|
| freeze | 408 | 59 | 58 | 58 | 58 | 58 | 58 | 59 | 59 | 77 / 11 closures |
| mid | 380 | 55 | 54 | 54 | 54 | 54 | 54 | 55 | 55 | 70 / 10 |
| late | 408 | 59 | 58 | 58 | 58 | 58 | 58 | 59 | 59 | 77 / 11 |
| resume | 408 | 59 | 58 | 58 | 58 | 58 | 58 | 59 | 59 | 77 / 11 |

- **Closure types.** 48 WEEKEND, 7 LONG and 4 MIDWEEK closures. MIDWEEK drops `mid`, which is why `mid` has 4 fewer closures.
- **Ticker counts.** The first closure, 2025-11-14_17, has only NVDA and TSLA. That is why those two tickers show 59 closures.
- **Signal resolution.** About 48% of rows are 4h, 48% are 1h and 5% are 5m.
- **Fallback set.** 651 closures × 7 tickers = 4,557 gaps, 2015-01-02 → 2026-11-30.
  - σ_t: AAPL 0.013904, AMZN 0.012739, GOOGL 0.012114, META 0.013099, MSFT 0.011052, NVDA 0.023538, TSLA 0.025306. These match F01 S1 exactly.
- **Expected after Monday's rebuild** (closure 2026-12-04_07, WEEKEND): freeze, late and resume 415 pairs / 60 closures; mid 387 / 56. Fallback 652 closures. `j` rows 84 / 12 closures.

## Build order (tests first in each step)

### M0 — `gaps.csv` and the dataset loader (owner choice: add the table to F02's P3)
- **P3 change.** P3 already computes `spike.gaps.compute_gaps(ctx.prices)`. It will also write `py/data/gaps.csv` with columns `ticker, closure_id, type, d_prev, d_next, close_prev, open_next, g`, one row per ticker × closure, sorted.
- **Manifest.** Add `gaps.csv` to `manifest.SPEC`, so `gg data check` and `data_manifest_sha256` cover it.
- **Rebuild.** Run `gg data build --offline --only P3,P8`, then `gg data check`. `signals.csv` must stay byte-identical (same sha).
- **Dataset loader.** New `gapguard/model/dataset.py` with `load() -> Dataset(signals, closures, gaps, oracle_reopen, dex_weekend, manifest_sha256)`.
  - It reuses `manifest.SPEC`, `manifest._path` and `manifest.check_files`.
  - It refuses to run if any hash mismatches.
  - It parses numbers and timestamps once. No module reads CSVs ad hoc.
- **Tests written first:**
  - `test_signals.py::test_gap_rows_schema`
  - `test_manifest.py`: `gaps.csv` is in SPEC
  - `test_dataset.py`: a fixture directory with a tampered file → refusal
- Log under Deviations (touches F02 code).

### M1 — Pure maths: `conformal.py`, `band.py`, `fit.py`
- **`conformal.indices(n, a)`.** `i_lo = ⌊(n+1)·a/2⌋`, `i_hi = ⌈(n+1)(1−a/2)⌉`, 1-indexed and clamped to [1, n]. Returns a `clamped` flag.
  - `conformal.quantiles(z, a)` uses those indices.
  - Integer arithmetic on `(n+1)·a` uses `fractions.Fraction`, so 0.975·40 does not hit float edge cases.
- **`band.py`.** This is the single implementation, also used by M2:
  - `band_returns(beta, r, sigma, q_lo, q_hi, min_width)`
  - `to_prices(P, lo_ret, hi_ret)`: floor and ceil
  - `dex_widen(lo, hi, D, pad)`
  - `select_checkpoint(checkpoints, freeze_utc, resume_utc, tau)`
  - `compute(params, *, P, ticker, checkpoint, mode, r=None, signal_age_min=None, D=None) -> Band`
- **`fit.py`.**
  - `beta_no_intercept(r, y) = Σry / Σr²`
  - `ols_alpha_beta(r, y)`: α reported only
  - `sigma(gaps, exclude=())`: sample std, ddof = 1, as in F01
  - `fit(ds, exclude=frozenset(), per_ticker=False)` gives `β_k`, `n`, normal/stress `q_lo`/`q_hi`, the fallback quantiles and the clamped flags
  - `gg model fit` writes `py/results/f03/fit.json` (full sample)
- **Tests written first:**
  - `test_conformal.py`:
    - n = 9, 19, 99 × a ∈ {0.05, 0.01}, both tails, against hand-computed indices. For example, n = 99, a = 0.05 gives indices 2 and 98. n = 99, a = 0.01 gives 1 and 99, both clamped. n = 9, a = 0.05 gives 1 and 9, clamped.
    - The minimum n is unclamped: n = 39 for normal and n = 199 for stress. n = 38 and n = 198 are clamped.
    - Sorting and ties.
  - `test_band.py`:
    - Centre and edges.
    - Min-width clamp: symmetric around the centre, exactly 0.01.
    - DEX: D below lo → lo = ⌊D·(1−pad)⌋; D above hi → hi = ⌈D·(1+pad)⌉; D inside → unchanged; the band never narrows.
    - Rounding direction, on values just above and below an integer.
    - Stale rule: age 90 → signal, 91 → fallback, None → fallback.
    - Unknown ticker → `sigma.default`.
    - `select_checkpoint` boundary cases:
      - τ = freeze → freeze
      - τ one second before freeze → None
      - τ = 19:59 → resume
      - τ = resume_utc (20:00) → None
      - a MIDWEEK closure with no `mid`: a τ where `mid` would sit maps to `freeze`
      - a DST-change weekend
  - `test_fit.py`: β exact on synthetic data; σ excludes held-out closures; per-ticker β.

### M2 — LOCO evaluation (`evaluate.py`, `gg model eval`)
- **Signal band.**
  - For each checkpoint k and each closure c among its 59 (55 for mid), refit on the other closures' pairs at k.
  - σ_t is recomputed on all closures except c, so it does not leak.
  - Build the band for every ticker of c at both levels. Rows go to `py/results/f03/loco_pairs.csv`.
- **Fallback band.** Two variants, both with σ and quantiles refit on all closures except c:
  - (i) On the same held-out signal pairs. This is the like-for-like comparison M3 rule 1 uses.
  - (ii) LOCO over all 651 closures × 7 tickers. Reported. It also gives the global `fallback.widen_w`.
- **Min-width clamp.** Applied in evaluation. DEX widening is not: it only exists for 77 pairs, and analysis A covers it.
- **Metrics** (`metrics.csv`, one row per band × checkpoint × level, plus pooled):
  - n, coverage, misses below `lo` and above `hi`, mean width
  - mean Winkler score: `(u−l) + (2/a)(l−y)⁺ + (2/a)(y−u)⁺`, in return space
- **Breakdowns.** By closure type and by signal resolution, reported only.
- **Joint-drop closures.** The 6 from F01 are 2015-08-21, 2020-02-21, 2020-03-06, 2020-03-13, 2024-08-02 and 2025-04-04. All predate HIP-3, so they exist only in fallback variant (ii). See disagreement 2.
- **Tests written first:**
  - `test_evaluate.py::test_loco_no_leak`: for every fold, the training pairs and the gap rows used for σ contain no row of the held-out closure. It uses spy wrappers on `fit` over a small fixture dataset.
  - Coverage, side counts and Winkler score on hand-made cases.
  - The w solver (M3) on a hand case.

### M3 — Decisions, applied mechanically (`evaluate.decide`)
Order: rule 4 first, because it only chooses the centre model. Then rules 1–2 per checkpoint on the chosen centre. Rule 3 is report-only. No threshold changes after results.

- **Rule 4.** Run the M2 signal LOCO with per-ticker β_{k,t}; residuals stay pooled and σ-standardised.
  - Statistic: mean normal-level Winkler score over all held-out pairs of all checkpoints, pooled.
  - Per-ticker β ships only if `(IS_pooled − IS_ticker) / IS_pooled > 0.05` (strict). If so, it ships for every checkpoint, with pooled β kept as `beta_default` for unknown tickers.
  - The per-checkpoint comparison is recorded either way.
- **Rule 1.** `use_signal[k] = cov_signal_normal[k] ≥ 0.93 and width_signal_normal[k] ≤ 0.90 · width_fallback_normal[k]`.
  - Both widths are means over the same held-out pairs (fallback variant (i)).
  - Ties at exactly 0.93 or 0.90 pass, matching "≥" and "at least 10% narrower".
- **Rule 2.** For the band shipped at k, find the smallest w ≥ 1 that reaches 93% normal LOCO coverage. It is solved exactly, with no grid:
  - For each held-out pair, the w that covers it is `w_i = max(1, z_i/q_hi,i if z_i > q_hi,i; z_i/q_lo,i if z_i < q_lo,i)`. Here `z_i` is the out-of-fold standardised residual.
  - Then `w = max(1, the ⌈0.93·N⌉-th smallest w_i)`.
  - w multiplies `q_lo` and `q_hi` at both levels.
  - Edge case: if `q_lo ≥ 0` or `q_hi ≤ 0`, scaling cannot widen that side. Such pairs get w_i = ∞, and the case is logged as a Deviation.
  - The fallback's own `widen_w` comes from variant (ii) in the same way.
  - Disclosure: w is chosen on the same LOCO results that report coverage. REPORT says so.
- **Rule 3.** Stress coverage is reported, never gated.
- **Too few pairs for the conformal index rule (pre-registered here, before any fit).**
  - The smallest unclamped n is `⌈2/a⌉ − 1`: **39 for normal, 199 for stress**.
  - Below that, the spec's clamp applies: the quantile becomes the sample min or max, and `clamped: true` is recorded. The finite-sample guarantee then no longer holds.
  - Behaviour:
    - If the training n at k is below 39 (in the full fit or any LOCO fold), `use_signal[k] = false` with reason `n<39`.
    - A clamped stress quantile is shipped as computed and flagged in params and REPORT.
  - Current data: the smallest training set is `mid` with 380 pairs (373 in a LOCO fold), and the fallback has about 4,550. Nothing is clamped in M1–M3. Only analysis B (about 70 training pairs) hits the stress clamp.
- **Output.** `py/results/f03/decisions.json` with every input number, the rule outcome and the reason.
- **Tests written first** (`test_decide.py`):
  - Synthetic metric tables at the boundaries: 0.93 exactly, 0.9299…, exactly 10% narrower, a rule 4 improvement of exactly 5% (fails), n = 38.

### M4 — Params and vectors (`vectors.py`, `gg model vectors`)
- **`band_params.json`.** Spec fields, plus these additions (Deviations):
  - `checkpoints[k].{n_pairs, n_closures, clamped}`
  - `checkpoints[k].beta`: a number, or `{ticker: β}` plus `beta_default` if rule 4 triggers
  - `fallback.widen_w`, `fallback.n`
  - `sigma` per ticker, with `default` = the maximum (today TSLA 0.025306)
  - `dex_pad` 0.005, `min_width` 0.01, `max_signal_age_min` 90 (age strictly > 90 is stale), `price_decimals` 8
  - `data_manifest_sha256`
- **`band_vectors.json`.**
  - `{version, params_sha256, data_manifest_sha256, formula, synthetic_params, cases[], selection_cases[]}`
  - The integer price scale is 8 decimals: P = 341.513 is written as `34151300000`.
  - All JSON numbers are float64. Floats are written with Python's shortest round-trip repr, which JS `JSON.parse` reads to the same double.
  - **`formula`** fixes the float64 operation order:
    1. `c = beta*r`
    2. `lo_ret = c + sigma*q_lo` and `hi_ret = c + sigma*q_hi`
    3. If `hi_ret − lo_ret < min_width`: `lo_ret = c − min_width/2` and `hi_ret = c + min_width/2`
    4. `lo = floor(P*(1+lo_ret))` and `hi = ceil(P*(1+hi_ret))`
    5. DEX: if `D < lo`, `lo = floor(D*(1−dex_pad))`; if `D > hi`, `hi = ceil(D*(1+dex_pad))`
  - **Case fields.**
    - Inputs: `id, params ("shipped"|"synthetic"), ticker, checkpoint, mode, P, r|null, signal_age_min|null, D|null`
    - Expected: `lo, hi, kind ("signal"|"fallback"), reason ("ok"|"no_signal"|"stale"|"use_signal_false"), dex ("none"|"lo"|"hi"), min_width_clamped, lo_ret, hi_ret`
  - **Matrix.** 4 checkpoints × 2 modes × {signal, fallback} × {no DEX, DEX outside} × {min-width off, on} = 64.
    - Min-width cannot bind with real σ: widths are about 4σ, ≥ 4%. "On" cases therefore use `synthetic_params`, which equal the shipped params plus ticker `TINY` with σ 0.001.
  - **Extra cases.** D inside the band; D below vs above; age exactly 90 and 91; an unknown ticker; values near an integer for rounding; a `use_signal=false` checkpoint if any. About 76 cases in total.
  - **`selection_cases`.** About 12 cases of (closure from `schedule/closures_upcoming.json`, τ) → checkpoint or null. They include a MIDWEEK closure with dropped checkpoints and the τ boundaries from M1.
- **Determinism.**
  - Keys are sorted, the JSON layout is fixed, and files are written via `util.write_if_changed`.
  - `generated_at` and `git_commit` are carried over from the existing file when all other content is identical, as in F02's schedule. A second run therefore writes nothing.
- **Tests written first:**
  - `test_vectors.py`: every case round-trips through `compute` exactly; every case has a valid `params_sha256`; a second serialisation is byte-identical.
  - The 64-matrix is complete.

**Sample (format only).** σ values are real. β and q here are illustrative; the shipped values come from the fit.

```json
{"id":"resume-normal-signal-nodex","params":"shipped","ticker":"AAPL","checkpoint":"resume","mode":"normal",
 "P":34151300000,"r":-0.004,"signal_age_min":3,"D":null,
 "expect":{"lo":33031192002,"hi":34978034671,"kind":"signal","reason":"ok","dex":"none","min_width_clamped":false,
           "lo_ret":-0.0327984,"hi_ret":0.024208}}          // β=0.9, σ=0.013904, q=(-2.1, 2.0)
{"id":"resume-normal-fallback-nodex","params":"shipped","ticker":"NVDA","checkpoint":"resume","mode":"normal",
 "P":18120000000,"r":null,"signal_age_min":null,"D":null,
 "expect":{"lo":16669870896,"hi":19442176536,"kind":"fallback","reason":"no_signal","dex":"none","min_width_clamped":false,
           "lo_ret":-0.0800292,"hi_ret":0.0729678}}         // β=0, σ=0.023538, q=(-3.4, 3.1)
{"id":"resume-normal-signal-dexhi","params":"shipped","ticker":"NVDA","checkpoint":"resume","mode":"normal",
 "P":18120000000,"r":0.012,"signal_age_min":10,"D":19400000000,
 "expect":{"lo":17420028024,"hi":19497000000,"kind":"signal","reason":"ok","dex":"hi","min_width_clamped":false,
           "lo_ret":-0.0386298,"hi_ret":0.057876}}          // hi before DEX 19168713120 < D → ceil(D·1.005)
```

### M5 — Report (`report.py`, `gg model report`)
- **`py/results/f03/REPORT.md`** covers:
  - data used: manifest sha, n per checkpoint, and the 651 vs 652 note
  - α and β per checkpoint, σ_t, quantiles
  - the M2 tables, with miss sides
  - the M3 decisions with their inputs, and w
  - joint-drop coverage (fallback only)
  - analyses A and B below
  - deviations and limitations: proxy target, about one year of HIP-3, 1h/4h before November 2026, w chosen in-sample
- **Charts** (`charts/`):
  - coverage vs nominal per checkpoint, signal vs fallback
  - mean width per checkpoint
  - held-out `y` vs the band at `resume`, ordered by r
  - one extra chart for analysis A
- **`metrics.csv`** is committed.

## Extra analyses — reported only, never used for any M3 choice
**A. The shipped band against the oracle reopen jump `j`.**
- Covers 77 token-closures since launch, at all 4 checkpoints (mid: 70).
- Uses the out-of-fold bands from M2, which are calibrated on g with no look-ahead, at both levels, with and without DEX widening. D comes from `dex_weekend.csv` at the same checkpoint.
- Reports: coverage of `j`, miss sides, mean width, and width relative to the empirical 95% range of `j`.
- Reading: since 6 Dec the protocol-relevant reopen is the oracle update about 0.5 min after 20:00 ET (CONTEXT, 2026-12-06), so this measures how conservative calibrating on g is.
- Preview from the raw data, no model: since launch std(g) = 4.26% vs std(j) = 0.72%; corr(g, j) = 0.57 at resume.

**B. DEX-centred band vs HIP-3 band, both against `j`, resume only, LOCO over the 11 closures.**
- **DEX band:** centre = `r_dex` at resume, with β fixed at 1, because `r_dex` is already relative to the frozen oracle price P. Residual `z = (j − r_dex)/σ_t`, with the same conformal width method.
- **HIP-3 band, two versions:**
  - B1: the g-calibrated LOCO band from analysis A
  - B2: centre `β·r_resume` with β fitted on j inside each fold, and the same conformal method. This is the like-for-like comparison.
- **Training size.** About 70 pairs per fold: the normal level is unclamped (≥ 39) and the stress level is clamped (< 199), so stress is reported as "not estimable".
- **Metrics:** coverage, miss sides, width, Winkler score.
- **Known correlations:** F02 measured corr(r_dex_resume, j) = 0.957 (re-checked: 0.9567, n = 77) vs corr(r_resume, j) = 0.863.
- REPORT labels this "evidence for a possible later decision; D-011 unchanged (DEX only widens)".

## Determinism and dataset changes mid-branch
- `band_params.json` and `band_vectors.json` record `data_manifest_sha256`, the sha256 of the bytes of `py/data/manifest.json`. The vectors also record `params_sha256`.
- Every `gg model` command first runs the dataset loader's hash check and refuses to run on a mismatch.
- `report` and a test check that params, vectors and REPORT all name the same manifest sha.
- **Monday 7 Dec.** After 10:30 ET the owner runs `uv run spike snapshot` (spike), then `uv run gg data build` (py). That adds 2026-12-04_07, about 28 signal rows, 7 `j` rows and 652 closures, and changes the manifest sha.
  - Commit the data as `data(f02): add closure 2026-12-04_07` on this branch.
  - Rerun `gg model fit && eval && vectors && report`.
  - Commit `chore(f03): refit on data manifest <sha8>`.
  - The M3 rules are reapplied unchanged. If any decision or w changes, REPORT keeps an "Earlier run" note with the previous sha and outcomes.
  - The PR ships the params of the latest dataset.

## Spec vs F02 data — disagreements (go under Deviations in REPORT)
1. **σ_t / fallback "from py/data".** `py/data` had no gap table for all closures. M0 adds `gaps.csv` (owner decision).
2. **Joint-drop coverage for signal bands.** All 6 joint-drop closures predate the HIP-3 listing (2025-11-14), so the signal band has n = 0 there. They are reported for the fallback only.
3. **"651 closures".** The count changes to 652 after Monday. F03 uses every closure in `gaps.csv` and reports n; nothing is hard-coded.
4. **Signal age.** 63 training pairs (all 4h) have `err_min` > 90 (max 239). That would be "stale" under `max_signal_age_min`. Training keeps them as recorded; the age rule applies only at run time in `compute`.
5. **Reference points differ.**
   - `r_k` and `g` are measured from HL / close at 16:00 ET.
   - P (the frozen oracle) is the last pre-freeze update, which tracks after-hours and comes up to 10.3 h before 20:00 ET.
   - `j` runs from P to the first update about 20:00:30 ET on the resume day.
   - So `β·r` applied to P mixes reference points. `r_freeze` ≠ 0 (std 0.47%) shows the 16:00→20:00 drift.
   - F03 follows the spec; analysis A quantifies the effect.
6. **Target mismatch.** corr(g, j) = 0.57 and std(g) is about 6× std(j) since launch. The g-calibrated band will be much wider than the reopen needs; analysis A shows by how much.
7. **Two "resume" times.** The `resume` checkpoint is 19:59 ET; the oracle resume (`resume_utc`) is 20:00 ET. A band exists for τ ∈ [freeze_utc, resume_utc). Pre-registered here.
8. **Schema additions** to M4: `fallback.widen_w`, `n`/`clamped` fields, per-ticker β form, `synthetic_params` in vectors. Also two extra modules, `dataset.py` and `conformal.py`, beyond §5's list.
9. **Interpretations.**
   - Rule 1 compares widths on the same held-out pairs.
   - σ is recomputed per LOCO fold (guardrail 7), while the shipped σ uses all closures.
   - w applies to both levels.
10. **Min-width never binds** with the fitted σ, so the clamp cases in the vectors need synthetic params.
11. **5m signals.** `signals.csv` uses 5m signals for 3 closures (F02 D2), so pooled corr can differ slightly from F01's 0.617.

## Files
- New: `py/src/gapguard/model/{__init__,dataset,conformal,band,fit,evaluate,vectors,report}.py`; `py/tests/test_{dataset,conformal,band,fit,evaluate,decide,vectors}.py` plus small fixtures; `py/params/`; `py/results/f03/`.
- Changed:
  - `py/src/gapguard/data/signals.py`: gaps writer
  - `py/src/gapguard/data/manifest.py`: SPEC
  - `py/src/gapguard/cli.py`: `gg model fit|eval|vectors|report`
  - `py/data/gaps.csv`, `py/data/manifest.json`
  - `py/README.md` (tables)
  - `CLAUDE.md` (repo map, commands, status)
  - `docs/CONTEXT.md`: dated σ entry and the g-vs-j finding
- Reused:
  - `manifest.SPEC/_path/check_files`
  - `closures.checkpoints`
  - `spike.gaps.compute_gaps`
  - `util.write_if_changed/sha256_file`
  - `build.Ctx`
  - the conftest network block
  - matplotlib, as in the spike charts

## Verification
- `uv run pytest`, offline.
- `uv run gg data check`: OK with `gaps.csv`, and `signals.csv` sha unchanged.
- `uv run gg model fit && uv run gg model eval && uv run gg model vectors && uv run gg model report`, with no network.
- Rerun all four and confirm `git status` shows no change to `py/params/` (byte determinism).
- REPORT states the M3 decision per checkpoint, the shipped LOCO normal coverage (≥ 93%, or w), and analyses A and B.
- Commits are small, per milestone, with the Co-Authored-By trailer. No push, merge or rebase.

## Owner amendments (2026-12-06, at approval)

### A1 — `fallbackLo` in every vector
- F04's `BandUpdate` needs `fallbackLo`, and F07 must compute it identically.
- `fallbackLo = floor(P*(1 + sigma_t*fallback.stress.q_lo*fallback.widen_w))`.
- `formula` fixes the float64 operation order: `x = sigma_t*q_lo`, `x = x*widen_w`, `y = 1 + x`, `fallbackLo = floor(P*y)`.
  - `sigma_t` is the ticker's σ, or `sigma.default` for an unknown ticker.
  - `fallbackLo` does not depend on r, D, mode, checkpoint or signal age.
- Every case's `expect` carries `fallbackLo`. `band.compute` returns it, and `test_vectors.py` checks it.

### A2 — Product-impact metrics in analysis A (report only)
- At the `freeze` checkpoint, the one the band risk mode and the cross floor use (F06/F08). Reported per ticker and pooled, over the token-closures since launch.
- Metrics:
  - borrow haircut = `1 − lo/P` (mean, median, P95)
  - floor distance = `1 − lo·(1 − maxBonus)/P`, with `maxBonus = 0.055` (mean, median, P95)
- Two bands:
  - the g-calibrated LOCO band (normal and stress)
  - a j-calibrated LOCO band: centre `β·r_freeze` with β fitted on j in-fold, the same conformal width method, LOCO over the 11 closures. Normal level only; stress is "not estimable" (n < 199).
- `lo/P = 1 + lo_ret` in return space. No price rounding is applied for this metric.

### A3 — Target pre-registered as g
- The shipped target stays g, as the spec says, whatever analysis A shows.
- REPORT ends with a section "Input to O-11 (target g vs j)". It presents A and A2 side by side, with no recommendation.
- No change to the target or to any M3 rule.

### Monday data
- If `gg data build` is still running after 21:00 IST, commit the spike snapshot and the `gg data build` output as separate data commits on this branch, then refit as in "Determinism and dataset changes mid-branch".
