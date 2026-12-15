# F08 — Labelled historical replay: status quo vs Gapguard

Data manifest `1dc48c30909f1884…`, git `2cb96cb`, primary run `c037b1e82e18`. Pre-registration: `docs/specs/F08-plan.md`. Every number below is from `summary.json` / `runs/<run_id>.csv`.

## Executive summary

Labelled historical replay: applying the 653 weekend and holiday gaps of 2015–2026 to today's Aave V4 positions (Base block 69,234,122) and today's measured pool depth, **$0** of liquidatable debt would have been stuck at the reopen under the status quo, against **$101.2k** with Gapguard's opening cross (pool-arbitrage demand only, m = 1), and **$0** vs **$0** unresolved after the open, summed over all closures (worst closure **$0** vs **$34.3k**). This is a model: 48 of 51 real liquidations through F01 were on weekdays. Borrowers would have paid **$8.0k** vs **$5.3k** in liquidation cost, lenders would have lost **$0** vs **$0**, and risk mode removes **$448.2k** of borrowing capacity on frozen prices per weekend (mean; min–max $403.9k–$456.9k, P5–P95 $444.8k–$449.2k). Gapguard is not better on: **M2a; M2a in the 7 closures with floor-blocked crosses (+$101.2k)**. (run `c037b1e82e18`)

- Equal in both worlds: M2b, M4.
- Real weekends since launch (run `92117fb492c9`, reported separately, not part of the replay): 13 closures, 2 with eligible positions; liquidatable $693; stuck at resume $0 (status quo) vs $0 (Gapguard); bad debt $0 vs $0.
- Floor-blocked crosses (lots enlisted, freeze-band floor above P_resume, nothing sells; D-022): 19 crosses in 7 closures; Gapguard − status quo there: M2a +$101.2k, M2b $0, M3 -$1.9k, M4 $0.
- M5 is nearly flat across weekends (positions are fixed; only the LOCO band changes).

## Method and inputs

- Positions: freeze snapshot `2026-12-12_freeze_69234122` (Base block 69,234,122), integers; SPCX counted in HF at its frozen price, never seized (plan §2.3).
- Gaps: P_resume = P_freeze · (1 + g) per token for each of the closures in `py/data/gaps.csv`.
- Depth: `depth_summary` `latest_pre_resume` at resume, the latest `post_open` point for the retry; pool re-centred at P_resume (USD-invariant, Q5).
- Bands: F03 fallback band, leave one closure out (σ, quantiles and both widen factors without the closure); the cross floor and the borrow price use the freeze-checkpoint band.
- Status quo: largest debt first, liquidator sells seized − fee, goes ahead if proceeds ≥ repay · 1.005; stuck debt retried at post_open on a fresh curve.
- Gapguard: risk mode at the freeze (M5), opening cross per token (D-022 floor and reserve, ticks 10 bps, ≤ 64 lots, ≤ 256 bids, ≥ 10 USDC), pool-arbitrage demand × m (m = 1), unsold collateral to post_open.
- LOCO widen factors that differ from the shipped ones: {'fallback': 0, 'freeze': 13, 'late': 13, 'mid': 13, 'resume': 13} closures.

## M1–M4 (primary)

| metric | world | sum | mean / closure | P99 / closure | worst | worst closure | closures > 0 |
|---|---|---|---|---|---|---|---|
| M1 liquidatable debt at resume | status quo | $157.0k | $241 | $5.3k | $34.3k | 2020-03-13_2020-03-16 | 244 |
| M1 liquidatable debt at resume | Gapguard | $157.0k | $241 | $5.3k | $34.3k | 2020-03-13_2020-03-16 | 244 |
| M2a stuck at resume | status quo | $0 | $0 | $0 | $0 | — | 0 |
| M2a stuck at resume | Gapguard | $101.2k | $155 | $1.2k | $34.3k | 2020-03-13_2020-03-16 | 239 |
| M2b unresolved after post_open | status quo | $0 | $0 | $0 | $0 | — | 0 |
| M2b unresolved after post_open | Gapguard | $0 | $0 | $0 | $0 | — | 0 |
| M3 borrower cost | status quo | $8.0k | $12 | $263 | $1.8k | 2020-03-13_2020-03-16 | 244 |
| M3 borrower cost | Gapguard | $5.3k | $8 | $70 | $1.8k | 2020-03-13_2020-03-16 | 244 |
| protocol fee (in M3) | status quo | $804 | $1 | $26 | $177 | 2020-03-13_2020-03-16 | 244 |
| protocol fee (in M3) | Gapguard | $524 | $1 | $7 | $177 | 2020-03-13_2020-03-16 | 239 |
| M4 bad debt | status quo | $0 | $0 | $0 | $0 | — | 0 |
| M4 bad debt | Gapguard | $0 | $0 | $0 | $0 | — | 0 |
| unmodelled (SPCX) | status quo | $0 | $0 | $0 | $0 | — | 0 |
| unmodelled (SPCX) | Gapguard | $0 | $0 | $0 | $0 | — | 0 |
| surplus returned | status quo | $0 | $0 | $0 | $0 | — | 0 |
| surplus returned | Gapguard | $2.8k | $4 | $97 | $890 | 2020-03-06_2020-03-09 | 14 |

## Opening cross diagnostics and the A8 comparison

- Crosses 324, modes {'2': 300, '3': 24}, reserve binds in 0 (0.0%); lot-cap hits 0; bids 24 (merged increments 281, upward remainders 0, coarsened crosses 0, demand ticks below the reserve 0).
- Sold $58.6k of $165.1k supplied (at P_resume); raised $58.6k. m = 1 crosses raising more than the pool for the same quantity: 0 closures.
- On the lots: cross cost $34; the same lots at the actual bonus $8.0k (sold part $2.8k); at the max bonus $8.6k (sold part $3.1k).
- Tokens whose freeze-band cross floor sits above P_resume (the cross cannot sell): 19 token-closures.
- Crosses with no demand: 300 of 324. Floor above P_resume: 19 ($106.4k of collateral at P_resume); whole-cross pool demand under the 10-USDC minimum bid: 281 ($37 in all, largest $3); other: 0 ($0). Their lots go to the normal path at post_open. (Presentation-only breakdown, traced replay of the primary.)

## M5 and M6

| quantity (per weekend) | mean | min | P5 | P95 | max |
|---|---|---|---|---|---|
| cap_at_risk_usd | $62.6k | $0 | $0 | $257.0k | $1.49M |
| cap_gg_usd | $4.73M | $4.72M | $4.73M | $4.74M | $4.78M |
| cap_sq_usd | $5.18M | $5.18M | $5.18M | $5.18M | $5.18M |
| m5_usd | $448.2k | $403.9k | $444.8k | $449.2k | $456.9k |

Risk levels: STRESS tokens (max per closure) 0. Borrow-cap context: Aave's USDC borrow cap was $21M at block 65,965,204 (stale).

| M6 coverage | value |
|---|---|
| freeze_normal | 95.82% |
| freeze_stress | 99.10% |
| late_normal | 95.82% |
| late_stress | 99.10% |
| mid_normal | 95.54% |
| mid_stress | 99.06% |
| n_token_closures | 4571 |
| resume_normal | 95.82% |
| resume_stress | 99.10% |

## Joint-drop closures (F01 S1)

| closure | min g | eligible | M1 | M2a SQ / GG | M2b SQ / GG | M3 SQ / GG | M4 SQ / GG | M5 |
|---|---|---|---|---|---|---|---|---|
| 2015-08-21_2015-08-24 | -12.1% | 17 | $12.2k | $0 / $3.3k | $0 / $0 | $616 / $178 | $0 / $0 | $442.0k |
| 2020-02-21_2020-02-24 | -8.1% | 9 | $5.6k | $0 / $0 | $0 / $0 | $277 / $1 | $0 / $0 | $441.3k |
| 2020-03-06_2020-03-09 | -13.9% | 22 | $20.5k | $0 / $2.6k | $0 / $0 | $1.0k / $146 | $0 / $0 | $443.8k |
| 2020-03-13_2020-03-16 | -14.1% | 31 | $34.3k | $0 / $34.3k | $0 / $0 | $1.8k / $1.8k | $0 / $0 | $448.0k |
| 2024-08-02_2024-08-05 | -14.2% | 25 | $32.9k | $0 / $23.0k | $0 / $0 | $1.7k / $1.2k | $0 / $0 | $440.1k |
| 2025-04-04_2025-04-07 | -7.3% | 5 | $141 | $0 / $0 | $0 / $0 | $7 / $0 | $0 / $0 | $441.3k |

## Worst 10 closures (primary)

- M2a stuck at resume, sq: none
- M2a stuck at resume, gg: 2020-03-13_2020-03-16 $34.3k, 2024-08-02_2024-08-05 $23.0k, 2019-01-25_2019-01-28 $18.3k, 2025-01-24_2025-01-27 $17.0k, 2015-08-21_2015-08-24 $3.3k, 2020-09-04_2020-09-08 $2.6k, 2020-03-06_2020-03-09 $2.6k, 2022-06-10_2022-06-13 $3, 2024-09-13_2024-09-16 $0, 2018-11-09_2018-11-12 $0
- M2b unresolved after post_open, sq: none
- M2b unresolved after post_open, gg: none
- M3 borrower cost, sq: 2020-03-13_2020-03-16 $1.8k, 2024-08-02_2024-08-05 $1.7k, 2020-03-06_2020-03-09 $1.0k, 2019-01-25_2019-01-28 $957, 2025-01-24_2025-01-27 $944, 2015-08-21_2015-08-24 $616, 2020-02-21_2020-02-24 $277, 2022-08-05_2022-08-08 $249, 2020-09-04_2020-09-08 $159, 2026-12-04_2026-12-07 $118
- M3 borrower cost, gg: 2020-03-13_2020-03-16 $1.8k, 2024-08-02_2024-08-05 $1.2k, 2019-01-25_2019-01-28 $957, 2025-01-24_2025-01-27 $872, 2015-08-21_2015-08-24 $178, 2020-03-06_2020-03-09 $146, 2020-09-04_2020-09-08 $143, 2025-07-03_2025-07-07 $3, 2022-08-05_2022-08-08 $2, 2018-12-31_2019-01-02 $2
- M4 bad debt, sq: none
- M4 bad debt, gg: none

## Sensitivity (one at a time)

| run | id | SQ M2a | SQ M2b | SQ M3 | SQ M4 | GG M2a | GG M2b | GG M3 | GG M4 | M5 mean |
|---|---|---|---|---|---|---|---|---|---|---|
| depth-median | 5e9fc5759e38 | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |
| depth-qty | 22187e0a27e8 | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |
| depth-worst_250k | 0414bed1e3aa | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |
| m-2 | af372bb89e23 | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |
| m-4 | b10a85c6156e | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |
| order-random | efd90fd097d8 | $0 [$0, $0] | $0 [$0, $0] | $8.0k [$8.0k, $8.0k] | $0 [$0, $0] | — | — | — | — | — |
| pos-63186122 | fda0ceade6cd | $0 | $0 | $7.2k | $0 | $91.1k | $0 | $4.6k | $0 | $424.0k |
| pos-66210122 | 377fabbcb9b0 | $0 | $0 | $44.4k | $0 | $120.8k | $0 | $7.0k | $0 | $417.0k |
| primary | c037b1e82e18 | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |
| real-weekends | 92117fb492c9 | $0 | $0 | $34 | $0 | $0 | $0 | $1 | $0 | $281.9k |
| spcx-paused | d92bed14de7d | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $901.7k |
| stale-band | 164962c6ec9e | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $4.95M |
| usdc-1e8 | 2efa3f8e4aa8 | $0 | $0 | $8.0k | $0 | $101.2k | $0 | $5.3k | $0 | $448.2k |

order-random shows the status quo over 200 seeds: mean [P5, P95] of the per-seed sums.

USDC at 1e8 instead of the sidecar price (A3 bound): 0 closures change their eligible count; max |ΔM1| per closure $10.

## Real weekends since launch (separate from the replay)

| closure | snapshot | eligible | M1 | SQ M2a | GG M2a | SQ M3 | GG M3 | DEX-widened bands | min j |
|---|---|---|---|---|---|---|---|---|---|
| 2026-09-25_2026-09-28 | 2026-09-26_freeze_51795727 | 0 | — | — | — | — | — | 0 | -0.37% |
| 2026-10-02_2026-10-05 | 2026-10-03_freeze_52098127 | 0 | — | — | — | — | — | 0 | -0.07% |
| 2026-10-09_2026-10-12 | 2026-10-10_freeze_52400527 | 0 | — | — | — | — | — | 0 | -0.06% |
| 2026-10-16_2026-10-19 | 2026-10-17_freeze_52702927 | 0 | — | — | — | — | — | 0 | +0.20% |
| 2026-10-23_2026-10-26 | 2026-10-24_freeze_53005327 | 1 | $693 | $0 | $0 | $34 | $1 | 0 | -0.36% |
| 2026-10-30_2026-11-02 | 2026-10-31_freeze_53307727 | 0 | — | — | — | — | — | 0 | +0.26% |
| 2026-11-06_2026-11-09 | 2026-11-07_freeze_54114122 | 1 | $0 | $0 | $0 | $0 | $0 | 0 | -2.62% |
| 2026-11-13_2026-11-16 | 2026-11-14_freeze_57138122 | 0 | — | — | — | — | — | 0 | +0.49% |
| 2026-11-20_2026-11-23 | 2026-11-21_freeze_60162122 | 0 | — | — | — | — | — | 0 | +0.74% |
| 2026-11-25_2026-11-27 | 2026-11-26_freeze_62322122 | 0 | — | — | — | — | — | 0 | -0.16% |
| 2026-11-27_2026-11-30 | 2026-11-28_freeze_63186122 | 0 | — | — | — | — | — | 0 | +0.13% |
| 2026-12-04_2026-12-07 | 2026-12-05_freeze_66210122 | 0 | — | — | — | — | — | 0 | +0.22% |
| 2026-12-11_2026-12-14 | 2026-12-12_freeze_69234122 | 0 | — | — | — | — | — | 0 | +0.07% |

Snapshot price vs `pre_answer` mismatches: 0.

## Limitations

- Daily-proxy gaps (Yahoo close → open) stand in for the oracle's reopen jump; the oracle jump j is smaller (F03 Analysis A).
- Static positions: nobody tops up, repays or adds positions in response to a gap.
- Single-venue depth: the deepest c-token/USDC pool at one block; pool re-centred at the reopened price (Q5; B2 is the alternative).
- Modelled demand: cross bidders are pool arbitrageurs (m = 1) — no outside bidders; m = 2, 4 are assumptions.
- No gas, no MEV, no partial-block timing; liquidators are rational at κ = 0.5 %.
- Lots are enlisted largest collateral first; the F07 keeper enlists in bundle asset order (F09 limitation).
- The cross fallback is modelled at post_open, not at crossEndsAt (resume + 1 h).
- Not-enabled collateral (D1, deviation from §2.2): the snapshot has no collateral-enabled flag. For every HF-check failure the disabled token is inferred as the unique one whose removal reproduces both the snapshot's hf and avg_cf, and is left out of HF and seizure (`collateral_off.csv`). Positions without debt cannot be checked by HF; 15 (primary snapshot) of them show an avg_cf mismatch of the same kind and are left as supplied, which overstates M5 capacity for those positions. Follow-up (not F08): store the on-chain flag in the spike snapshot (a D-014 deviation like D-024).
- The port assumes drawnIndex = RAY (on-chain 1.0063 RAY at block 69,234,122; totals unaffected) and premium = 0 (SPCX has risk premium 1000); the HF check confirms total debt (D3).

## Presentation-only changes after the run

No rule, parameter or metric definition changed after the first real run (F08-plan.md §10). Changes:
- `fix(f08)`: the per-closure cross count is kept in the run CSV (it was dropped with the traced per-cross list), so the cross diagnostics above are filled in. A rerun left every other CSV column and every summary.json value identical; run ids unchanged.
- Missing values (no eligible position in a closure) are shown as "—" instead of "$nan".
- The M5 table has no sum over closures (D2): mean, min, P5, P95 and max per weekend.
- The no-demand crosses are broken down (floor-blocked, under the 10-USDC minimum bid, other).

## Charts

1. `charts/1_m3_per_closure.png` · 2. `charts/2_stuck_vs_gap.png` · 3. `charts/3_worst_closure.png` · 4. `charts/4_m5_per_closure.png`

