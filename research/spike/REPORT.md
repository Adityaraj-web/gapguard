# F01 — Validation spike: REPORT

Generated 2026-12-04 12:08 UTC from commit `049dfce-dirty`. Spec: `docs/specs/F01.md`; plan: `docs/specs/F01-plan.md`.

## Executive summary

**Verdict: DISCUSS** — pooled Pearson corr(r_hl, g) = 0.617 over 408 (ticker, closure) pairs, n = 59 closures; A(i) = False, A(ii) = False → A = False; B (corr ≥ 0.7 and n ≥ 30) = False.
- Gaps 2015–2026 (651 closures): the worst single-name reopen drop was -14.9% (TSLA); no closure reached any bad-debt line d_bad(H=1.05) ≥ 21%.
- Live exposure (block 65965204): 379 borrowing positions, $8,764,692 USDC debt; 2 positions below HF 1.05.
- Exit depth at Sunday 19:55 ET: the $250k sale is stalled (slippage > b − κ) for 1 of 7 tokens (MSFT).
- Oracle freeze: 21/21 token-closures match the Fri 20:00 → Sun 20:00 ET window (no update inside; first update ≤ 47 min after resume).
- Snapshots: 114 position snapshots back to 2026-09-25 at zero cost (~296,046 Alchemy CU).

## Decision rule (§6, pre-registered)

| Condition | Value | Holds |
|---|---|---|
| A(i): d ≥ d_bad in ≥ 0.5% of closures for ≥ 2 tickers at H=1.05 or H=1.10 | H=1.05: []; H=1.10: [] | False |
| A(ii): ≥ 3 tokens with the $250k sale stalled at Sunday 19:55 ET **and** d ≥ d_liq(1.05) in ≥ 2% of closures | stalled: ['MSFT']; share d ≥ d_liq(1.05): AAPL 1.2%, AMZN 0.9%, GOOGL 0.6%, META 0.6%, MSFT 0.6%, NVDA 2.0%, TSLA 1.7%; qualifying: [] | False |
| B: pooled Pearson ≥ 0.7 with n ≥ 30 | corr = 0.6171, n = 59 closures, 408 pairs | False |

Order: INCONCLUSIVE (n < 30) → GO (A and B) → REFRAME (B, not A) → RETHINK (corr < 0.5) → DISCUSS (0.5 ≤ corr < 0.7). Result: **DISCUSS**.

## S1 — Historical closure gaps

Source: Yahoo daily OHLC via yfinance (`auto_adjust=False`: split-adjusted, not dividend-adjusted). Closures 2015-01-02 → 2026-11-30: 651 (WEEKEND 539, LONG 83, MIDWEEK 29); 4557 (ticker, closure) gaps. Split sanity passed (no |g| > 50%). `g` is a daily proxy (Fri 16:00 → Mon 09:30), wider than the real freeze.

| Ticker | n | σ | P1 | P5 | P95 | P99 | min | max | worst 5 |
|---|---|---|---|---|---|---|---|---|---|
| AAPL | 651 | 1.39% | -4.92% | -1.86% | 1.55% | 2.76% | -12.96% | 6.71% | 2020-03-13→2020-03-16 -12.96%; 2015-08-21→2015-08-24 -10.30%; 2024-08-02→2024-08-05 -9.45%; 2020-03-06→2020-03-09 -8.75%; 2025-04-04→2025-04-07 -5.93% |
| AMZN | 651 | 1.27% | -4.50% | -1.87% | 1.66% | 2.84% | -8.15% | 9.14% | 2024-08-02→2024-08-05 -8.15%; 2020-03-13→2020-03-16 -8.04%; 2020-03-06→2020-03-09 -6.69%; 2015-08-21→2015-08-24 -6.25%; 2025-04-04→2025-04-07 -5.26% |
| GOOGL | 651 | 1.21% | -3.88% | -1.71% | 1.60% | 2.58% | -10.27% | 7.16% | 2020-03-13→2020-03-16 -10.27%; 2020-03-06→2020-03-09 -7.01%; 2015-08-21→2015-08-24 -6.74%; 2024-08-02→2024-08-05 -6.70%; 2020-02-21→2020-02-24 -4.07% |
| META | 651 | 1.31% | -3.94% | -1.91% | 1.66% | 3.01% | -10.55% | 6.49% | 2020-03-13→2020-03-16 -10.55%; 2015-08-21→2015-08-24 -10.49%; 2024-08-02→2024-08-05 -7.54%; 2020-03-06→2020-03-09 -6.34%; 2018-03-16→2018-03-19 -4.37% |
| MSFT | 651 | 1.11% | -3.65% | -1.46% | 1.38% | 2.61% | -11.86% | 4.45% | 2020-03-13→2020-03-16 -11.86%; 2020-03-06→2020-03-09 -6.54%; 2015-08-21→2015-08-24 -6.08%; 2020-02-21→2020-02-24 -6.06%; 2024-08-02→2024-08-05 -4.73% |
| NVDA | 651 | 2.35% | -7.55% | -2.56% | 2.48% | 3.99% | -14.74% | 33.07% | 2019-01-25→2019-01-28 -14.74%; 2024-08-02→2024-08-05 -14.18%; 2025-01-24→2025-01-27 -12.49%; 2020-03-13→2020-03-16 -11.80%; 2020-03-06→2020-03-09 -9.83% |
| TSLA | 651 | 2.53% | -7.24% | -3.46% | 3.76% | 7.17% | -14.90% | 15.49% | 2020-09-04→2020-09-08 -14.90%; 2020-03-13→2020-03-16 -14.11%; 2020-03-06→2020-03-09 -13.94%; 2015-08-21→2015-08-24 -12.12%; 2024-08-02→2024-08-05 -10.81% |

Closures where ≥ 4 of 7 tickers had g ≤ −5%: **6** (2015-08-21_2015-08-24, 2020-02-21_2020-02-24, 2020-03-06_2020-03-09, 2020-03-13_2020-03-16, 2024-08-02_2024-08-05, 2025-04-04_2025-04-07).

![Chart 1](charts/01_gap_hist.png)

## S2 — Threshold exposure

c and b: on-chain (block 65965204, 2026-12-04T11:23:36+00:00). b = maxLiquidationBonus (on-chain BPS − 10000). The liquidator's net bonus is b × (1 − liquidationFee).

| Ticker | H | c | b | d_liq | d_bad | share d ≥ d_liq (n) | share d ≥ d_bad (n) | mean loss | bad debt |
|---|---|---|---|---|---|---|---|---|
| AAPL | 1.00 | 0.78 | 0.055 | 0.00% | 17.71% | 100.00% (651) | 0.00% (0) | 0.00% |
| AAPL | 1.05 | 0.78 | 0.055 | 4.76% | 21.63% | 1.23% (8) | 0.00% (0) | 0.00% |
| AAPL | 1.10 | 0.78 | 0.055 | 9.09% | 25.19% | 0.46% (3) | 0.00% (0) | 0.00% |
| AAPL | 1.25 | 0.78 | 0.055 | 20.00% | 34.17% | 0.00% (0) | 0.00% (0) | 0.00% |
| AMZN | 1.00 | 0.73 | 0.055 | 0.00% | 22.99% | 100.00% (651) | 0.00% (0) | 0.00% |
| AMZN | 1.05 | 0.73 | 0.055 | 4.76% | 26.65% | 0.92% (6) | 0.00% (0) | 0.00% |
| AMZN | 1.10 | 0.73 | 0.055 | 9.09% | 29.99% | 0.00% (0) | 0.00% (0) | 0.00% |
| AMZN | 1.25 | 0.73 | 0.055 | 20.00% | 38.39% | 0.00% (0) | 0.00% (0) | 0.00% |
| GOOGL | 1.00 | 0.76 | 0.055 | 0.00% | 19.82% | 100.00% (651) | 0.00% (0) | 0.00% |
| GOOGL | 1.05 | 0.76 | 0.055 | 4.76% | 23.64% | 0.61% (4) | 0.00% (0) | 0.00% |
| GOOGL | 1.10 | 0.76 | 0.055 | 9.09% | 27.11% | 0.15% (1) | 0.00% (0) | 0.00% |
| GOOGL | 1.25 | 0.76 | 0.055 | 20.00% | 35.86% | 0.00% (0) | 0.00% (0) | 0.00% |
| META | 1.00 | 0.65 | 0.055 | 0.00% | 31.43% | 100.00% (651) | 0.00% (0) | 0.00% |
| META | 1.05 | 0.65 | 0.055 | 4.76% | 34.69% | 0.61% (4) | 0.00% (0) | 0.00% |
| META | 1.10 | 0.65 | 0.055 | 9.09% | 37.66% | 0.31% (2) | 0.00% (0) | 0.00% |
| META | 1.25 | 0.65 | 0.055 | 20.00% | 45.14% | 0.00% (0) | 0.00% (0) | 0.00% |
| MSFT | 1.00 | 0.79 | 0.055 | 0.00% | 16.65% | 100.00% (651) | 0.00% (0) | 0.00% |
| MSFT | 1.05 | 0.79 | 0.055 | 4.76% | 20.62% | 0.61% (4) | 0.00% (0) | 0.00% |
| MSFT | 1.10 | 0.79 | 0.055 | 9.09% | 24.23% | 0.15% (1) | 0.00% (0) | 0.00% |
| MSFT | 1.25 | 0.79 | 0.055 | 20.00% | 33.32% | 0.00% (0) | 0.00% (0) | 0.00% |
| NVDA | 1.00 | 0.70 | 0.055 | 0.00% | 26.15% | 100.00% (651) | 0.00% (0) | 0.00% |
| NVDA | 1.05 | 0.70 | 0.055 | 4.76% | 29.67% | 2.00% (13) | 0.00% (0) | 0.00% |
| NVDA | 1.10 | 0.70 | 0.055 | 9.09% | 32.86% | 0.77% (5) | 0.00% (0) | 0.00% |
| NVDA | 1.25 | 0.70 | 0.055 | 20.00% | 40.92% | 0.00% (0) | 0.00% (0) | 0.00% |
| TSLA | 1.00 | 0.65 | 0.055 | 0.00% | 31.43% | 100.00% (651) | 0.00% (0) | 0.00% |
| TSLA | 1.05 | 0.65 | 0.055 | 4.76% | 34.69% | 1.69% (11) | 0.00% (0) | 0.00% |
| TSLA | 1.10 | 0.65 | 0.055 | 9.09% | 37.66% | 0.77% (5) | 0.00% (0) | 0.00% |
| TSLA | 1.25 | 0.65 | 0.055 | 20.00% | 45.14% | 0.00% (0) | 0.00% (0) | 0.00% |

At H = 1.00, d_liq = 0, so every closure (d ≥ 0) counts as "liquidation-triggering" as written; the row is reported literally.

Basket (equal value weight, 7 stocks, H = 1.05, c̄ = 0.723, b̄ = 0.055, d_bad = 27.37%): worst basket gap -11.37% on 2020-03-13_2020-03-16; worst loss 0.00%; closures with basket bad debt: 0 of 651.

## S3 — Exposure today and position census

Spokes on Base: 1; analysed: **Coinbase Stocks** `0x17905Db0e4A3514467539956c084180616AE7B8D` (hub `0xa4d5947Eb727A052bae69C593FfC84247EC9864E`, oracle `0xabaf048fd7675ea34a84332371ffd5d55e322a47`). Liquidation config: target HF 1.240, HF for max bonus 0.90, bonus factor 0.9.

Reserves at block 65965204 (2026-12-04T11:23:36+00:00), read on-chain:

| Reserve | id | CF | max bonus b | liq. fee | dyn. key | oracle $ | supplied $ | debt $ |
|---|---|---|---|---|---|---|---|---|
| AAPLc | 0 | 0.78 | 0.055 | 0.10 | 0 | 348.12 | 857,546 | 0 |
| AMZNc | 1 | 0.73 | 0.055 | 0.10 | 0 | 255.90 | 585,645 | 0 |
| GOOGLc | 2 | 0.76 | 0.055 | 0.10 | 0 | 287.30 | 6,463,676 | 0 |
| METAc | 3 | 0.65 | 0.055 | 0.10 | 0 | 621.59 | 3,845,798 | 0 |
| MSFTc | 4 | 0.79 | 0.055 | 0.10 | 0 | 457.40 | 363,623 | 0 |
| NVDAc | 5 | 0.70 | 0.055 | 0.10 | 0 | 144.00 | 5,075,726 | 0 |
| TSLAc | 6 | 0.65 | 0.055 | 0.10 | 0 | 416.23 | 1,183,087 | 0 |
| USDC | 7 | 0.00 | 0.000 | 0.00 | 0 | 1.00 | 10,068,656 | 8,764,692 |
| SPCXc | 8 | 0.55 | 0.065 | 0.10 | 0 | 135.19 | 1,703,820 | 0 |

User set (no log scans): activities 24,790 items from 2026-09-25T12:48:51Z to 2026-12-04T10:34:32Z. **|A| = 1,568, |H| = 698, |H \ A| = 1, |U| = 1,569.** Holder counts: GOOGLc_SUPPLIED 298, AMZNc_SUPPLIED 132, AAPLc_SUPPLIED 178, METAc_SUPPLIED 127, MSFTc_SUPPLIED 96, NVDAc_SUPPLIED 406, TSLAc_SUPPLIED 117, USDC_BORROWED 379.

Positions at b1 = 65965204 (2026-12-04T11:23:36+00:00); API read bracketed by b0 = 65953217 (2026-12-04T10:43:39+00:00). Positions (collateral or debt > 0): **586**; borrowing: **379**; total debt **$8,764,692** (USDC reserve debt 8,768,661 USDC).

| HF bucket (borrowing) | positions | debt $ |
|---|---|---|
| <1.05 | 2 | 1 |
| 1.05-1.10 | 8 | 24,326 |
| 1.10-1.25 | 43 | 942,940 |
| 1.25-1.50 | 91 | 3,630,387 |
| >1.50 | 235 | 4,167,039 |

API vs on-chain cross-check at b1 (relative to on-chain; 4 users that moved during the read excluded):

| metric | n | median | P95 | max | > 1% |
|---|---|---|---|---|---|
| hf | 376 | 1.56e-06 | 6.77e-03 | 6.77e-03 | 0 |
| debt_usd | 376 | 1.84e-06 | 1.55e-04 | 4.87e+01 | 2 |
| collateral_usd | 583 | 3.39e-07 | 6.77e-03 | 2.30e+01 | 6 |

Aggregate reconciliation (on-chain reserve total vs Σ on-chain user reads vs API):

| reserve | kind | on-chain reserve | Σ users | API | rel Σ users | rel API |
|---|---|---|---|---|---|---|
| AAPLc | supplied | 2,463.39 | 2,463.39 | 2,463.39 | 0.00e+00 | 0.00e+00 |
| AMZNc | supplied | 2,288.57 | 2,288.57 | 2,288.57 | 0.00e+00 | 0.00e+00 |
| GOOGLc | supplied | 22,498.13 | 22,498.13 | 22,497.84 | 0.00e+00 | 1.29e-05 |
| METAc | supplied | 6,186.98 | 6,186.98 | 6,186.98 | 0.00e+00 | 0.00e+00 |
| MSFTc | supplied | 794.98 | 794.98 | 794.98 | 0.00e+00 | 0.00e+00 |
| NVDAc | supplied | 35,248.73 | 35,247.73 | 35,247.79 | 2.84e-05 | 2.66e-05 |
| TSLAc | supplied | 2,842.39 | 2,842.39 | 2,842.39 | 0.00e+00 | 0.00e+00 |
| USDC | supplied | 10,073,215.78 | 10,073,215.78 | 10,073,195.27 | 1.65e-11 | 2.04e-06 |
| USDC | debt | 8,768,661.22 | 8,768,661.22 | 8,768,620.11 | 2.25e-11 | 4.69e-06 |
| SPCXc | supplied | 12,603.52 | 12,603.52 | 12,603.52 | 0.00e+00 | 0.00e+00 |

Liquidations since launch: **51**.

| session | count | debt repaid $ | hours | count / h | $ / h |
|---|---|---|---|---|---|
| closure | 1 | 21 | 505 | 0.0020 | 0.04 |
| post_resume | 1 | 693 | 33 | 0.0303 | 21.00 |
| post_open | 1 | 8 | 33 | 0.0303 | 0.23 |
| weekday | 48 | 13,537 | 1,108 | 0.0433 | 12.22 |

Dynamic config: every reserve is still on dynamic config key 0 (no governance update since listing, see `data/config_changes.csv`); 1901 user-position dynamic-config updates in activities.

## S4 — Exit depth at reopen

**sunday_1955_ET** — 2026-11-30T00:55:00+00:00, block 64048622 (2026-11-30T00:55:00+00:00). Best single venue per size; slippage vs the $100 quote.

| Token | b | $50k | $250k | $1000k |
|---|---|---|---|---|
| AAPLc | 0.055 | 0.09%  (aero_cl_ts10) | 1.91%  (aero_cl_ts10) | 70.41% **stalled** (aero_cl_ts10) |
| AMZNc | 0.055 | 0.11%  (aero_cl_ts10) | 0.89%  (aero_cl_ts10) | 21.55% **stalled** (aero_cl_ts10) |
| GOOGLc | 0.055 | 0.12%  (aero_cl_ts10) | 1.44%  (aero_cl_ts10) | 53.67% **stalled** (aero_cl_ts10) |
| METAc | 0.055 | 0.12%  (aero_cl_ts10) | 4.30%  (aero_cl_ts10) | 72.71% **stalled** (aero_cl_ts10) |
| MSFTc | 0.055 | 0.41%  (aero_cl_ts10) | 36.02% **stalled** (aero_cl_ts10) | 84.01% **stalled** (aero_cl_ts10) |
| NVDAc | 0.055 | 0.06%  (aero_cl_ts10) | 0.72%  (aero_cl_ts10) | 27.63% **stalled** (aero_cl_ts10) |
| TSLAc | 0.055 | 0.60%  (aero_cl_ts10) | 3.44%  (aero_cl_ts10) | 71.60% **stalled** (aero_cl_ts10) |

**wednesday_1200_ET** — 2026-11-25T17:00:00+00:00, block 62178122 (2026-11-25T17:00:00+00:00). Best single venue per size; slippage vs the $100 quote.

| Token | b | $50k | $250k | $1000k |
|---|---|---|---|---|
| AAPLc | 0.055 | 0.28%  (aero_cl_ts10) | 25.49% **stalled** (aero_cl_ts10) | 81.37% **stalled** (aero_cl_ts10) |
| AMZNc | 0.055 | 0.88%  (aero_cl_ts10) | 30.96% **stalled** (aero_cl_ts10) | 82.74% **stalled** (aero_cl_ts10) |
| GOOGLc | 0.055 | 0.37%  (aero_cl_ts10) | 14.35% **stalled** (aero_cl_ts10) | 78.59% **stalled** (aero_cl_ts10) |
| METAc | 0.055 | 0.89%  (aero_cl_ts10) | 45.27% **stalled** (aero_cl_ts10) | 86.32% **stalled** (aero_cl_ts10) |
| MSFTc | 0.055 | 0.21%  (aero_cl_ts10) | 46.82% **stalled** (aero_cl_ts10) | 86.71% **stalled** (aero_cl_ts10) |
| NVDAc | 0.055 | 0.24%  (aero_cl_ts10) | 3.05%  (aero_cl_ts10) | 66.07% **stalled** (aero_cl_ts10) |
| TSLAc | 0.055 | 0.38%  (aero_cl_ts10) | 30.87% **stalled** (aero_cl_ts10) | 82.72% **stalled** (aero_cl_ts10) |

Best single venue per size; no split routing across venues. Hooked Uniswap v4 pools cannot be discovered without logs. Every token had a direct USDC pool.

![Chart 3](charts/03_exit_depth.png)

## S5 — Signal quality (HIP-3)

Coins: TSLA → `xyz:TSLA`, NVDA → `xyz:NVDA`, META → `xyz:META`, AAPL → `xyz:AAPL`, MSFT → `xyz:MSFT`, GOOGL → `xyz:GOOGL`, AMZN → `xyz:AMZN` (dex `xyz`; listing from the earliest 4h candle). Resolution used per pair: {'1h': 210, '4h': 198}; worst reference-time error (min): {'HL_close': 60.0, 'HL_freeze': 60.0, 'HL_resume': 239.0, 'HL_open': 150.0}.

| scope | pairs | closures | Pearson | Spearman | α | β | R² | RMSE(g − r_hl) | RMSE(g − 0) | sign hit (|g| ≥ 2%) | |r_hl| ≥ 4.5% | corr(r_track, g) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AAPL | 58 | 58 | 0.159 | 0.081 | 0.0006 | 0.23 | 0.025 | 0.86% | 0.75% | 1.00 (2) | 0 | 0.817 |
| AMZN | 58 | 58 | 0.524 | 0.458 | 0.0013 | 0.85 | 0.275 | 1.20% | 1.42% | 0.89 (9) | 0 | 0.871 |
| GOOGL | 58 | 58 | 0.659 | 0.526 | 0.0004 | 1.12 | 0.434 | 1.19% | 1.59% | 0.78 (9) | 0 | 0.946 |
| META | 58 | 58 | 0.506 | 0.359 | 0.0039 | 0.80 | 0.256 | 1.26% | 1.42% | 0.80 (10) | 0 | 0.899 |
| MSFT | 58 | 58 | 0.558 | 0.316 | 0.0006 | 0.87 | 0.311 | 1.00% | 1.22% | 0.86 (7) | 0 | 0.929 |
| NVDA | 59 | 59 | 0.737 | 0.378 | 0.0025 | 2.24 | 0.543 | 3.64% | 4.62% | 0.62 (13) | 1 | 0.987 |
| TSLA | 59 | 59 | 0.622 | 0.490 | 0.0009 | 1.20 | 0.387 | 1.43% | 1.82% | 0.90 (10) | 0 | 0.887 |
| pooled | 408 | 59 | 0.617 | 0.405 | 0.0015 | 1.39 | 0.381 | 1.76% | 2.19% | 0.80 (60) | 1 | 0.953 |

![Chart 2](charts/02_signal_scatter.png)

## S6 — Oracle ground truth

Closures: 2026-11-20_2026-11-23, 2026-11-25_2026-11-27, 2026-11-27_2026-11-30; 1197 hourly samples (18:00 ET d_prev → 10:00 ET d_next) of `latestRoundData()` on each reserve's price source, cross-checked against `AaveOracle.getReservePrice`.

The sources are deviation-triggered, so "last update" is the last price change before the freeze, not the freeze start itself. The window test is: no update strictly inside the expected window, and the first update after the expected resume.

| consistent | updates inside | closure | token | last update before (UTC) | expected start | Δ min | observed end | expected end | Δ min | reopen jump | Aave = source |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ✅ | 0 | 2026-11-20_2026-11-23 | AAPLc | 2026-11-20T23:12 | 2026-11-21T01:00 | -108 | 2026-11-23T01:13 | 2026-11-23T01:00 | 14 | 1.24% | yes |
| ✅ | 0 | 2026-11-20_2026-11-23 | AMZNc | 2026-11-21T00:23 | 2026-11-21T01:00 | -36 | 2026-11-23T01:00 | 2026-11-23T01:00 | 0 | 1.28% | yes |
| ✅ | 0 | 2026-11-20_2026-11-23 | GOOGLc | 2026-11-20T21:42 | 2026-11-21T01:00 | -198 | 2026-11-23T01:02 | 2026-11-23T01:00 | 2 | 1.80% | yes |
| ✅ | 0 | 2026-11-20_2026-11-23 | METAc | 2026-11-20T21:15 | 2026-11-21T01:00 | -225 | 2026-11-23T01:14 | 2026-11-23T01:00 | 14 | 1.98% | yes |
| ✅ | 0 | 2026-11-20_2026-11-23 | MSFTc | 2026-11-21T00:11 | 2026-11-21T01:00 | -49 | 2026-11-23T01:42 | 2026-11-23T01:00 | 43 | 2.09% | yes |
| ✅ | 0 | 2026-11-20_2026-11-23 | NVDAc | 2026-11-20T23:42 | 2026-11-21T01:00 | -77 | 2026-11-23T01:02 | 2026-11-23T01:00 | 2 | 2.21% | yes |
| ✅ | 0 | 2026-11-20_2026-11-23 | TSLAc | 2026-11-20T22:43 | 2026-11-21T01:00 | -136 | 2026-11-23T01:23 | 2026-11-23T01:00 | 23 | 2.24% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | AAPLc | 2026-11-25T21:08 | 2026-11-26T01:00 | -231 | 2026-11-27T01:00 | 2026-11-27T01:00 | 0 | 0.43% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | AMZNc | 2026-11-26T00:23 | 2026-11-26T01:00 | -37 | 2026-11-27T01:30 | 2026-11-27T01:00 | 31 | 0.35% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | GOOGLc | 2026-11-25T23:42 | 2026-11-26T01:00 | -77 | 2026-11-27T01:28 | 2026-11-27T01:00 | 29 | 1.03% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | METAc | 2026-11-26T00:16 | 2026-11-26T01:00 | -44 | 2026-11-27T01:21 | 2026-11-27T01:00 | 21 | 0.77% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | MSFTc | 2026-11-25T18:45 | 2026-11-26T01:00 | -375 | 2026-11-27T01:31 | 2026-11-27T01:00 | 32 | 0.96% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | NVDAc | 2026-11-26T00:17 | 2026-11-26T01:00 | -42 | 2026-11-27T01:34 | 2026-11-27T01:00 | 35 | 0.89% | yes |
| ✅ | 0 | 2026-11-25_2026-11-27 | TSLAc | 2026-11-26T00:14 | 2026-11-26T01:00 | -45 | 2026-11-27T01:29 | 2026-11-27T01:00 | 29 | 1.21% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | AAPLc | 2026-11-27T15:17 | 2026-11-28T01:00 | -582 | 2026-11-30T01:00 | 2026-11-30T01:00 | 0 | 0.13% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | AMZNc | 2026-11-27T16:04 | 2026-11-28T01:00 | -536 | 2026-11-30T01:00 | 2026-11-30T01:00 | 1 | 1.07% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | GOOGLc | 2026-11-27T18:02 | 2026-11-28T01:00 | -417 | 2026-11-30T01:37 | 2026-11-30T01:00 | 38 | 0.79% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | METAc | 2026-11-27T17:03 | 2026-11-28T01:00 | -477 | 2026-11-30T01:00 | 2026-11-30T01:00 | 1 | 0.79% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | MSFTc | 2026-11-27T19:27 | 2026-11-28T01:00 | -332 | 2026-11-30T01:00 | 2026-11-30T01:00 | 1 | 0.28% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | NVDAc | 2026-11-27T18:35 | 2026-11-28T01:00 | -385 | 2026-11-30T01:47 | 2026-11-30T01:00 | 47 | 0.04% | yes |
| ✅ | 0 | 2026-11-27_2026-11-30 | TSLAc | 2026-11-27T18:41 | 2026-11-28T01:00 | -379 | 2026-11-30T01:40 | 2026-11-30T01:00 | 41 | 1.08% | yes |

![Chart 4](charts/04_oracle_freeze.png)

## S7 — Infrastructure checklist

| Check | Result |
|---|---|
| Archive eth_call > 30 days old | ✅ block 53457148 (2026-11-03T11:00:43+00:00, 31 days old) |
| Anvil fork vs archive read | ✅ fork at 62646122: answer 15153047041 vs 15153047041  |
| CRE CLI | CRE CLI version v1.42.0; logged in: True; whoami deploy access: Not enabled; supported-chains exit 0 |
| CRE chains | robinhood_testnet_46630: yes, base_sepolia: yes, arbitrum_sepolia: yes, ethereum_sepolia: yes |
| CRE deploy access | requested, pending (owner, 2026-12-04). `cre account access` checks *or requests* access, so it was not run (amendment 4). |
| Robinhood testnet | chain id 46630; dev wallet 0.0100 test ETH; 5 faucet transfers (minted from 0x0: True) |
| Log sources | cheapest full RPC scan: base.drpc.org (143541 requests, cap 101 blocks) |
| Pyth | skipped (D-005) |

Robinhood Chain testnet stock tokens:

| ticker | address | status | code bytes | name | dec | supply | dev balance | deployer |
|---|---|---|---|---|---|---|---|---|
| TSLA | `0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E` | verified-faucet | 283 | Tesla | 18 | 6,715,925 | 5.00 | `0x2DD5b0Ea7c29006bA9450B9a4f3ADc234409e5Da` |
| AMZN | `0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02` | verified-faucet | 283 | Amazon | 18 | 6,715,925 | 5.00 | `0x2DD5b0Ea7c29006bA9450B9a4f3ADc234409e5Da` |
| AMD | `0x71178BAc73cBeb415514eB542a8995b82669778d` | verified-faucet | 283 | AMD | 18 | 6,715,925 | 5.00 | `0x2DD5b0Ea7c29006bA9450B9a4f3ADc234409e5Da` |
| PLTR | `0x1FBE1a0e43594b3455993B5dE5Fd0A7A266298d0` | verified-faucet | 283 | Palantir Technologies | 18 | 6,715,925 | 5.00 | `0x2DD5b0Ea7c29006bA9450B9a4f3ADc234409e5Da` |
| NFLX | `0x3b8262A63d25f0477c4DDE23F83cfe22Cb768C93` | verified-faucet | 283 | Netflix | 18 | 6,715,925 | 5.00 | `0x2DD5b0Ea7c29006bA9450B9a4f3ADc234409e5Da` |

Block 160934417. F00 rejected addresses exist only in truncated form in CONTEXT.md (0x12f190a9…bF54, 0x322F0929…3b2d); not recorded.

Other lending-related names on the testnet explorer (unverified, input to O-02/O-03): Aave Stock USDC (token) `0xf15177fe843E02293f61fd92AD948B66434a6cCc`; Aave Stock NFLX (token) `0x27636Fc45EDfD13015d8Cc7859dF979f27894161`; Aave Stock AMD (token) `0xA01Ae455d3F044BaDD3342Cef53F042f53Acc2c4`; Aave Stock TSLA (token) `0x5f145b9A53ac6331d2d8680C62c86d3349495139`; Aave Stock PLTR (token) `0x43942893BC87F93fDE1D225620FB7178B6a44ab8`; Aave Stock AMZN (token) `0x5ddB2A6E6501F5FcEC6E32db961107ca9d0a9DB0`; Aave Stock WETH (token) `0xD6bBaB469C588D259C8620f9356804f39826d859`; Aave Stock Variable Debt USDC (token) `0x2025E08C99222835D3033E18411587eD8eFcFcD6`; Aave Stock Variable Debt NFLX (token) `0x983753e5507C68eabf89F45F770De85f86c8bb7f`; Aave Stock Variable Debt TSLA (token) `0x81d6C0abdea454D28CB44d5FC36178bD45960DfC`; Aave Stock Variable Debt AMD (token) `0xE4b6c4D6F18269ac793eF1c4728df92F616C8656`; Aave Stock Variable Debt PLTR (token) `0x16764B4764Ae57BBA5e24BdBA72A3a50DC9B4946`; Aave Stock Variable Debt AMZN (token) `0xB4E28687C757B134a649fa25E1F94919848913C7`; Aave Stock Variable Debt WETH (token) `0xBe131E000f9B73027d0072EA2dDe1D0532eaf447`; Aavegotchi (token) `0x825c00174673d74B20bF4a64401d61546fE832B5`; Edel TSLA (token) `0xdCa54Ba552dc8F7dD4296b8d2dF304d9918032Cd`; Edel PLTR (token) `0x48927DADd2a7928F90f9B147a2a1294a14526DE5`; Edel Variable Debt PLTR (token) `0x86A7c42a663181f43B80B96da249A4ce56906D97`; Edel AMZN (token) `0xDc21815a25Df02c1040dAD8E1B7d1fFe86bCdd12`; Edel Variable Debt AMZN (token) `0x48ee8852ab99DdA23Cd2Ff870bEc8c0151573DB2`.

Log sources (target: spoke `0x17905Db0e4A3514467539956c084180616AE7B8D`, deployed at block 51478830 = 2026-09-18T15:56:47+00:00; 14,497,626 blocks to head 65976456):

| source | max range from deploy | max range at head | exact cap | 10-block = Alchemy | requests deploy→head | error at limit |
|---|---|---|---|---|---|---|
| alchemy | 10 | 10 | yes | ✅ | 1,449,763 | HTTP 400: {"jsonrpc":"2.0","id":1,"error":{"code":-32600,"message":"Under the Free tier pl |
| mainnet.base.org | 0 | 0 | no | n/a | n/a | HTTP 429: {"jsonrpc":"2.0","id":1,"error":{"code":-32011,"message":"request limit reached" |
| base-rpc.publicnode.com | 0 | 50,001 | no | ✅ | n/a | {"code": -32701, "message": "exceed maximum block range: 50000"} |
| base.drpc.org | 101 | 101 | yes | ✅ | 143,541 | HTTP 400: {"id":1,"jsonrpc":"2.0","error":{"message":"ranges over 100 blocks are not suppo |
| base.llamarpc.com | 0 | 0 | no | n/a | n/a | HTTP 525: <!DOCTYPE html>
<!--[if lt IE 7]> <html class="no-js ie6 oldie" lang="en-US"> <! |
| 1rpc.io | 0 | 43 | no | ✅ | n/a | {"code": -32602, "message": "eth_getLogs is limited to 0 - 50 blocks range"} |

Non-RPC: Blockscout Base logs API: blocked — HTTP 403: <!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title><meta http-equiv="Content-Type" content. `alchemy_getAssetTransfers` for NVDAc from deployment: 200,000 transfers in 200 pages (cap 200), complete = False, blocks 51478830–51791927 (2% of deploy→head); estimated pages for full coverage ≈ 9,261. No Aave V4 subgraph in aave/protocol-subgraphs as of 2026-12-04 (Base lists V3 only). No Graph account created.

## S8 — Position snapshots (F08 replay record)

Points on disk: **114** position files ({'daily': 70, 'freeze': 11, 'pre_resume': 11, 'post_open': 11, 'post_resume': 11}); |U| = 1570; earliest activity 2026-09-25T12:48:51Z; launch used 2026-09-25.

| run | at (UTC) | points written | files written | CU estimate | CU used |
|---|---|---|---|---|---|
| 1 | 2026-12-04T11:33 | 114 | 232 | 264,708 | 296,046 |
| 2 | 2026-12-04T12:06 | 0 | 0 | 0 | 26 |
| 3 | 2026-12-04T12:07 | 0 | 0 | 0 | 26 |

Best HIP-3 resolution held per closure since launch:

| closure | best resolution |
|---|---|
| 2026-09-25_2026-09-28 | 1h (S5) |
| 2026-10-02_2026-10-05 | 1h (S5) |
| 2026-10-09_2026-10-12 | 1h (S5) |
| 2026-10-16_2026-10-19 | 1h (S5) |
| 2026-10-23_2026-10-26 | 1h (S5) |
| 2026-10-30_2026-11-02 | 1h (S5) |
| 2026-11-06_2026-11-09 | 1h (S5) |
| 2026-11-13_2026-11-16 | 1h (S5) |
| 2026-11-20_2026-11-23 | 5m |
| 2026-11-25_2026-11-27 | 5m |
| 2026-11-27_2026-11-30 | 5m |

Order-book captures: 0; Aave API daily views: 1.

## Data limitations

- `g` is the daily proxy Open(d_next)/Close(d_prev) − 1; it spans Fri 16:00 → Mon 09:30, wider than the oracle freeze.
- HIP-3 history starts at listing (Nov 2025): the signal test covers about one year of closures. Reference prices use the last completed 1h (else 4h) candle, so HL_resume is up to 59 min (1h) or 239 min (4h) before 19:59 ET.
- Exit depth uses the best single venue; split routing across venues would do better. Hooked Uniswap v4 pools cannot be found without logs.
- S2 thresholds assume perfect execution at the bonus; S4 tests execution separately.
- The census sees only users that appear in the Aave API activities or current holder lists.

## Deviations

- **Aave API schema differs from the spec's description** (introspection, 2026-12-04, `data/raw/aave/schema.json`): `activities.types` is required (not optional), so all 14 `ActivityType` values are passed; `reserveHolders` items carry `address` (not `user`) and require `orderBy`; `userSupplies`/`userBorrows` select by `userSpoke {spoke: SpokeId, user}` (a SpokeId, not an address+chainId). The query root type is `V4Query`. Applied as found.
- **`UserAccountData` field names and units** (Sourcify-verified SpokeInstance ABI = `aave/aave-v4@c1856d5`): the spec says `totalDebtValue` and `borrowedCount`; on-chain they are `totalDebtValueRay` (Value × 1e27) and `borrowCount`. "Value" is USD × 1e26 (checked against the API for a $1M-collateral position). Read with the on-chain names and units.
- **The spoke lists 8 collateral reserves, not 7**: SPCXc (reserve 8, CF 55 %, max bonus 6.5 %) is also listed. It is outside the F01 universe and excluded from the 7-ticker analyses, but its supply/debt is included in census totals so on-chain sums reconcile.
- **Price sources are "Coinbase <TICKER>" AggregatorV3 proxies** (`description()`, `version()=6`, `latestRoundData()` all work), not feeds labelled Chainlink; CONTEXT says "Chainlink 24/5 feeds". The USDC source ("Capped USDC/USD") supports only `latestAnswer()`. S6 reads `latestRoundData` and measures the freeze directly.
- **Liquidation fee**: every stock reserve has `liquidationFee` = 10 % of the bonus (on-chain 1000 BPS). The spec's `b` is used as `maxLiquidationBonus − 1` (5.5 %); the liquidator's net bonus is lower (≈ 4.95 %). Thresholds use `b` as written; the net figure is reported alongside.
- **Stooq fallback is unusable**: `stooq.com/q/d/l/` answers with a JavaScript proof-of-work page (2026-12-04). Not bypassed. Yahoo worked, so S1 used Yahoo only.
- **Blockscout Base API is behind a Cloudflare challenge** (HTTP 403 "Just a moment…", 2026-12-04). Not bypassed; recorded as failed in S7.
- **Denim switch** observed at block 53,556,127 (ts 2026-11-05 18:00:01 UTC); later blocks share timestamps (~5 per second). Matches the spec within 1 s.
- **The deepest c-token pools are on a factory not listed by Aerodrome** (2026-12-04): ranking c-token holders among recent transfer counterparties (`scripts/diag_dex_holders.py`) shows the largest NVDAc/USDC and GOOGLc/USDC pools belong to CLFactory `0x9CB22058…7a76` ("Aero", Sourcify-verified, deployed block 52,881,649). It is absent from the Aerodrome FactoryRegistry and the aerodrome-finance READMEs that the plan named as sources. S4 adds it (and its Sourcify-verified Metaquoter) as an on-chain-derived source. A first S4 pass without it showed every token stalled at $50k; that result is superseded. Uniswap v4 hooked pools (the PoolManager holds ~2.5k NVDAc) still cannot be found without logs.
- **S3 (detected at run time)**: |H \ A| = 1: reserve holders missing from activities (data-quality finding; U = A ∪ H covers them).

