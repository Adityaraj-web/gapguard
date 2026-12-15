# F08 — Replay backtest: plan and pre-registration

| Field | Value |
|---|---|
| Spec | `docs/specs/F08.md` |
| Branch | `f08-replay-backtest` |
| Status | **Pre-registered.** Approved by the owner on 2026-12-15 with answers Q1–Q18 and amendments B1–B9 (all below). Committed before any `gg replay run` touches real positions. |
| Decisions | D-006, D-009, D-020, D-021, D-022, D-024; the plan answers go into D-025 |

Hard rule: everything in §1–§7 is fixed before the first run on real data. After the first real run (commit 5),
any change is a logged deviation with its reason (§10). Nothing is tuned to fit. If Gapguard is not better on a metric,
the executive summary says so. "Labelled historical replay" appears wherever a headline number appears (D-006).

## 0. Context
F01 showed that gaps alone would not have produced bad debt since 2015 at today's parameters. The remaining risk is
execution at the reopen: many liquidations triggered by one oracle update, sold into thin pools, with a fixed bonus
paid by borrowers (D-009). F08 replays the 653 historical closures against today's positions and today's measured
depth, and compares **status quo** (Aave V4: borrowing at the frozen price, a race of liquidators at the reopen) with
**Gapguard** (risk mode during the freeze, the opening cross at the reopen, the normal path afterwards). The 13 real
weekends since launch are reported alongside, separately.

Python only (`py/src/gapguard/replay/`). No network inside `gg replay`, no Anvil fork, no contract or CRE change.
Baseline test counts: py 478, spike 84 (unchanged by F08).

## 1. Pinned inputs
| Input | Primary | Sensitivity |
|---|---|---|
| Dataset | main @ `d5383aa`; `py/data/manifest.json` sha256 `1dc48c30909f188488902b597385aacb906c3fe4d8859bc5a8898325ab484aa6`; 653 closures `2015-01-02_2015-01-05` → `2026-12-11_2026-12-14`. `gg replay` refuses if the hash differs. | Later closures only in a separate, labelled re-run, never mixed into the headline. |
| Positions | freeze snapshot `2026-12-12_freeze_69234122` (618 rows, closure 2026-12-11_14) | `2026-11-28_freeze_63186122`, `2026-12-05_freeze_66210122` |
| Depth at resume | `depth_summary.csv` curve `latest_pre_resume` (2026-12-11_14, block 70,096,622) | curves `median`, `worst_250k`; token-quantity-invariant scaling (B2) |
| Depth at post_open | latest `post_open` point in `depth.csv` (2026-12-11_14, block 70,359,122), in every replay run | — |
| Bands | F03 fallback band (`use_signal` false at every checkpoint), leave-one-closure-out (§2.6) | stale band / PAUSED (M5 only) |
| Liquidation config | target HF 1.24e18, HF for max bonus 0.90e18, bonus factor 9000: F05 D2 at Base block 65,944,386 (`contracts/test/market/utils/AaveParams.sol` L13–16, `liquidation.json` `config`) | — |
| Reserve config | CF, maxLiquidationBonus, liquidationFee from `research/spike/data/aave_reserves.csv` (block 65,965,204): AAPL 7800, AMZN 7300, GOOGL 7600, META 6500, MSFT 7900, NVDA 7000, TSLA 6500, SPCX 5500; maxBonus 10550 (SPCX 10650); fee 1000 | — |
| USDC price | the snapshot sidecar `oracle_prices.USDC` (0.99993439 → 99,993,439 at block 69,234,122) | 1e8 (the market's DEBT_PRICE): bound run (A3) |
| Real weekends | 13 closures `2026-09-25_2026-09-28` → `2026-12-11_2026-12-14`, each with its own freeze snapshot, its own `oracle_reopen.post_answer` per token, and its own `pre_resume` and `post_open` points in `depth.csv` (B7) | — |
| Joint drops | the 6 closures in `research/spike/data/results_s1.json` `joint_drop_closures`: 2015-08-21_24, 2020-02-21_24, 2020-03-06_09, 2020-03-13_16, 2024-08-02_05, 2025-04-04_07 (copied, not recomputed; A11) | — |

Fixed constants: κ = 0.005 (F01); m = 1; order = largest debt first; random-order seeds 0–199; tickBps 10, MAX_TICKS
512, maxLots 64, maxBids 256, minBidBudget 10 USDC (OpeningCross defaults, `OpeningCross.sol` L38–65, L94); cross window
= resume + 60 min (`closures_upcoming.json` `cross_ends_utc`).

**Config freshness (Q7).** The liquidation and reserve configs were read at 65.9M and the primary snapshot is at 69.2M.
Before commit 5 the owner runs, read-only:

    cd py && uv run python scripts/diag_aave_liquidation.py --block 69234122

and pastes the output. Any `DEVIATION` line is logged in §10 and handled as the owner decides. The ground-truth HF check
(§2.2) also catches a changed CF on any snapshot.

## 2. Model (pre-registered rules)

### 2.1 Units and prices
- Ledger maths in integers: c-token raw amounts (8 decimals), USDC units (6 decimals), prices 8 decimals, HF in WAD,
  values 1e26 = $1. Floats appear only in depth curves and in USD reporting.
- P_freeze = round(px · 1e8) from the snapshot sidecar (exact: the sidecar holds `getReservePrice / 1e8`).
- Replay: P_resume = round-half-even(P_freeze · (1 + g)) per token. A ticker with no g for the closure keeps P_freeze.
  Real weekends: P_resume = round(`post_answer` · 1e8), the oracle's first reopened answer (Q14).
- SPCX has no gap and no reopen data: P_SPCX stays at the frozen sidecar price in every world.

### 2.2 Snapshot → port inputs (A2) and the ground-truth HF check (B4)
- Per position and each of the 7 tokens: `MarketCollateral(amount = coll_<T>_raw, price, decimals 8, CF, maxBonus,
  fee)`. Debt = round(debt_usdc · 1e6) USDC units; debtPrice = the USDC sidecar price; debtDecimals 6.
- Assumptions, because the snapshot holds neither shares nor the premium: drawnIndex = RAY, premiumDebtRay = 0, hub
  totals (0, 0) (identity mode). Debt is `getUserTotalDebt` (drawn + premium, each rounded up to whole units). Every
  supplied token counts as enabled collateral (the snapshot has no `usingAsCollateral` flag).
- SPCX (A4) enters every HF as one fixed `CollateralValueIn(assets, P_SPCX, 8, 5500)` term. assets = round(
  coll_other_usd / px_SPCX · 1e8) (the snapshot stores only USD at 6 decimals; the check below bounds the error).
- **HF check, on every snapshot used** (B4: the 13 real-weekend freezes, which include the 3 sensitivity freezes and the
  primary): for every row with debt > 0, |HF_port / 1e18 − hf| ≤ 1e-8 + hf · 2 / debt_units + e_spcx, where
  e_spcx = 0.55 · (5e-7 + 5e-9 · px_SPCX) / debt_value_usd bounds the SPCX term (USD stored at 6 decimals, then
  back-solved to whole raw units); e_spcx = 0 when coll_other_usd = 0. Rows with debt 0 must
  have an empty `hf`. Also reported: max |avg_cf_port − avg_cf| (avg_cf_port = weighted / (1e4 · totalCollateralValue)).
  **Any failure: stop and report. No tuning.**
- Also checked for the real weekends: the snapshot price equals `oracle_reopen.pre_answer` for each token. A mismatch is
  logged, and the snapshot price stays P_freeze (Q14).

### 2.3 SPCX (A4)
- `coll_other_usd` is SPCX only. By construction, `research/spike/src/spike/snapshot.py` L257–273 sums the non-ticker,
  non-USDC reserves of `aave_reserves.csv`, which has 9 reserves (7 tickers, USDC, SPCXc). A test asserts the reserve
  list.
- SPCX counts in HF at its frozen price, is never seized, never forms a lot, and is unchanged by risk mode in the
  primary (Q10; sensitivity: SPCX PAUSED, CF 0, in M5).
- Debt left on a position with HF < 1 whose only remaining collateral is SPCX is reported on its own line,
  "unmodelled (SPCX)".
- Reported share at the primary snapshot: collateral $1.44M of $20.42M; 76 borrowers hold SPCX, with $1.15M of the
  $9.13M debt.

### 2.4 Reopen state (R1)
HF per position at P_resume via `aavemath.market_account_data`. Eligible = HF < 1e18.

### 2.5 Per-position liquidation sequence (A7, Q1, Q2; used by both worlds)
Given the position state, the 7 tokens with amount > 0 are ranked by value at P_resume, largest first (ties by
ticker). While HF < 1e18 and some 7-token collateral remains, the next call is the first collateral in that ranking
whose call **goes ahead**. It runs `market_liquidation(colls, idx, debt, usdcPx, 6, maxRepay = 2^256 − 1, cfg, extra =
SPCX)`. The state updates (collateral −= seized, debt −= repay) and the ranking is recomputed. Stopping at HF ≥ 1 is
Aave's precondition (F5); each call itself aims at the target HF 1.24. The sequence ends when no collateral goes ahead.
- "Goes ahead": always, when computing lots and L(state); in the status quo, the κ rule of §2.7.
- MustNotLeaveDust cannot occur (maxRepay = max).

### 2.6 Bands (A1, Q8, B6)
- For closure c: `F.sigma(gaps, {c})` and `F.fit_fallback(gaps, sig, {c})` via `evaluate.fallback_folds`.
- `band.compute` with `use_signal` false reads `cp.widen_w` for the band and `fallback.widen_w` for fallbackLo (Q8).
  Both are recomputed without c using `evaluate.widen`:
  - cp.widen_w(k) = `widen` on the checkpoint's shipped LOCO rows (`loco_fallback(F.pairs(signals, k), folds)`)
    minus c's rows;
  - fallback.widen_w = `widen` on the all-closure LOCO rows (`loco_fallback(gap_pairs(gaps), folds)`) minus c's rows.
  The report gives the number of closures whose w differs from the shipped value.
- `band.compute(params_c, P = P_freeze, ticker, checkpoint, mode)`, with mode normal (the on-chain band) and stress (M6
  only).
- D (DEX widening, D-011): None in the replay (no history). Real weekends: D = ⌊dex_price · 1e8⌋ from
  `dex_weekend.csv` at the closure's `freeze` checkpoint, with `params.dex_pad`, as F07 would have sent it (B6). The
  report counts how many real-weekend bands were widened and labels them.
- On chain the cross floor and the borrow price use the window's first band, so the replay uses the **freeze**-checkpoint
  normal band. M6 is reported at all four checkpoints.

### 2.7 Status quo (R2)
- Positions in order: debt descending, ties by position_key (primary). Random order: a permutation from
  `numpy.random.Generator(PCG64(SeedSequence([seed, closure_index])))`, the same for the resume race and the post_open
  retry (Q18).
- Per call the liquidator receives `toLiquidator = seized − protocolFee` (Aave V4: the fee goes to the treasury; checked
  against the vectors) and sells exactly that. v = toLiquidator · P_resume (USD notional);
  proceeds = ⌊(out(S_prev + v) − out(S_prev)) · 1e6⌋ USDC units. S_prev is the USD notional already sold in that token
  at this point in time.
- Goes ahead iff proceeds ≥ ⌈repay · (1 + κ)⌉. Then the call executes and S_prev += v. If no collateral of an eligible
  position goes ahead, the position is stuck at resume. After a position's last executed call it can still be at
  HF < 1; it is then stuck too, with the remaining sequence.
- post_open retry: the post_open curve, S_prev reset to 0 for every token, prices unchanged, the same order and the same
  κ.

### 2.8 Depth (Q5, B2)
- out(X): piecewise-linear through (0, 0) and the 8 grid points (10k … 2M USD). Beyond 2M it extends with the last
  segment's slope, floored at 0, so marginal prices are never negative.
- Primary (Q5, USD-invariant): the pool is re-centred at the reopened price with the same USD depth. Selling q tokens
  yields out(q · P_resume).
- Sensitivity B2 (token-quantity-invariant): selling q tokens yields out(q · P_ref) · P_resume / P_ref. P_ref is the
  curve's `ref_price` (the pool price at measurement; per token, from the curve's rows). It applies to both the resume
  and post_open curves in that run.
- Path independence (CONTEXT, F02 P6): consecutive sells at one point in time cost out(S_prev + v) − out(S_prev).

### 2.9 Gapguard (R3, A5, A6, B1)
- **Freeze.** Risk mode does not change positions already open, so the reopen state equals R1. Its effect is M5 (§2.10).
- **Lots.** For each eligible position, the §2.5 sequence executed in full (no κ: enlist passes maxRepay = max).
  The keeper's `enlistMany` order is approximated by position_key order (a proxy for its address sort); per token at
  most 64 lots (`MAX_LOTS_CAP`). A lot over the cap is not enlisted: that position waits for the normal path at
  post_open (Q4). A lot holds the full seized amount, fee included, and records `protocolFee` (D-022 option A). The
  difference from the F07 keeper, which enlists in bundle asset order, is a limitation for F09 (Q3).
  - Enlist runs per (user, asset) on the live state, so a later lot of the same position is computed after the earlier
    ones (pending debt is excluded from the liquidation HF, F05 Q5). This is the §2.5 sequence.
- **Cross per token.**
  - floor = ⌈lo · (20,000 − maxBonus) / 10,000⌉; Δ = ⌊P_freeze · 10 / 10,000⌋; k = 10^(8 + 8 − 6).
  - reserve = max(floor, ⌈P_resume · 10,000 / maxBonus⌉) (D-022).
  - Clearing, fills and lot shares: `scripts/ref_cross.py` (`clear`, `lot_shares`), loaded by path from
    `gapguard.replay.cross` (Q13), proven on 47/47 `cross.json` vectors.
  - Lot shares go in enlist order.
- **Demand (A6, B1).** Pool-arbitrage bidders. With ρ = p / P_resume, Q(p) = sup{q ≥ 0 : out(q · P_resume) ≥ ρ ·
  q · P_resume} (exact, segment by segment; B2 uses its own proceeds function). R(p) = out(min(Q(p), S) · P_resume)
  (USDC), where S is the cross's supply; R is non-increasing in p. On each tick i ∈ [minTick, 511] (price
  p_i = floor + iΔ): R_i = ⌊m · R(p_i) · 1e6⌋ USDC units (tick 511 also takes all demand priced above it, the
  priceToTick clamp), b_i = R_i − R_{i+1} with R_512 = 0.
  - No bids below max(floor, reserve): those ticks can never fill.
  - Merging (B1): walking from the top tick down, a budget under 10 USDC is carried down and added to the next lower
    kept tick. A remainder still under 10 USDC at minTick is added to the lowest kept tick above it (the only upward
    move; counted). If the whole cross has under 10 USDC, it has no bids. If more than 256 ticks remain, the kept
    ticks are grouped from the top in consecutive groups of g = ⌈n / 256⌉, and each group's budget goes to the group's
    lowest tick. The total budget at or above the reserve is preserved; counts of merges and of ticks below the
    reserve are reported.
  - Then the cross's demand k·A(p)/p ≤ m·Q(p) at every p. At m = 1, raised ≤ out(sold · P_resume) for concave out.
  - The buyers resell into the pool (S_prev += sold · P_resume). That depth is not reused: the fallback runs on the
    fresh post_open curve.
- **Settlement.** Mirrors `GapguardMarket.settleFromCross` (L263–291):
  - paid = min(proceeds, repay); unpaid goes back to normal debt; the excess is the borrower's surplus;
  - unsold collateral returns to the position;
  - then the market's bad-debt check `_recordBadDebt` (F05, `GapguardMarket.sol` L414–426): debt > 0, no pending, no
    collateral in the market → bad debt (B5). SPCX counts as collateral here (it is still on the position).
- **Normal path.** Positions with HF < 1 after settlement, from unsold collateral, lot-cap overflow or unpaid debt, go
  to the post_open retry exactly as in §2.7.

### 2.10 Risk mode and M5 (R4, A10)
- Ported exactly from `GapguardOracle.quote` (L84–108) and `GapguardMarket.riskHealthFactor` / `_riskCf` (L327–339,
  L430–434). FROZEN with a fresh band: borrowPrice = min(P, lo). The risk level is STRESS iff band mode = 1, or
  (hi − lo) · 10,000 > maxWidthBps (2000) · anchor; then CF × stressCfMultiplierBps (8000) / 10,000, floored.
  Otherwise NORMAL. Stale band: borrowPrice = min(P, lo, fallbackLo) and PAUSED (CF 0).
- Band mode = 0 for every shipped fallback band (D-023 Q4).
- Defining forge tests, mirrored case by case in Python:
  - `GapguardOracle.t.sol`: `test_frozenMinOfPriceAndLo`, `test_staleUsesFallbackLoWhenBelowLo`,
    `test_staleUsesLoWhenFallbackLoAbove`, `test_staleStillCappedByPrice`, `test_riskStressMode`,
    `test_riskWidthThreshold`, `test_pausedBeatsStress`;
  - `market/GapguardMarket.risk.t.sol`: `test_frozen_freshBand_borrowAtMinPriceLo`,
    `test_frozen_bandAgeMaxPlusOne_paused_assetCountsZero`, `test_stress_modeFlag_multiplier80`,
    `test_stress_widthOverMax_multiplier`, `test_paused_otherAssetStillCounts`.
- Capacity per position (all 618 rows, non-borrowers included) = max(0, ⌊(Σ value · CF) / (10,000 · usdcPx ·
  1e18)⌋ − debt) USDC units, i.e. the borrow that brings HF to 1.
  - Status quo: every collateral at P_freeze, full CF.
  - Gapguard: the 7 tokens at borrowPrice with the risk CF; SPCX unchanged (Q10).
- Primary: fresh band. Sensitivities: stale/PAUSED, and SPCX PAUSED.
- Borrow-cap headroom (21M cap − current debt, `aave_reserves.csv`, stale since 65.97M) is shown next to M5 as context.

## 3. Metrics (per closure × world, then aggregated)
L(state) = Σ, over positions with HF < 1, of the repay of the §2.5 sequence executed in full from that state, in USD
(USDC units × usdcPx). This is the Aave-mirror debt still due (Q11).

- **M1** liquidatable debt at resume = L(reopen state), the same in both worlds (asserted). The total debt of HF < 1
  positions and the eligible count are reported alongside.
- **M2a** stuck at resume = L(state after the resume step). The resume step is the status quo race, or the Gapguard
  cross settled together with lot-cap overflow.
- **M2b** unresolved = L(state after post_open), both worlds.
- **M3** borrower cost (USD) = Σ over executed liquidations of (collateral removed · P_resume − debt repaid − surplus).
  - Status quo: seized · P − repay. It includes the protocol fee, which is also shown alone ("fee Aave would collect").
  - Gapguard cross: sold · P − proceeds. Normal-path calls are costed as in the status quo.
  - A8, on the identical lot quantities, three numbers per cross: Gapguard's cost; the actual-bonus cost (Σ over its
    lots of seized · P − repay); the max-bonus cost Σ seized · P · (1 − 10,000 / maxBonus). The cross guarantee is
    relative to the max-bonus price.
- **M4** bad debt = debt left on positions with no 7-token collateral and no SPCX after post_open (Gapguard: also after
  the settle-time `_recordBadDebt`).
  - Kept apart from M2b (debt still collateralised but not liquidated) and from "unmodelled (SPCX)" (A9).
  - Bad debt the cross creates (a lot cleared below its repay, collateral exhausted) counts for Gapguard (Q17).
- **M5** capacity removed = cap_SQ − cap_GG at the freeze (§2.10).
  - It is nearly flat across closures: positions are fixed and only the LOCO σ, q and w change. The report says so.
  - Secondary, not headline (Q12): capacity at risk = Σ max(0, cap_SQ − max(0, cap at P_resume, full CF)), i.e.
    status-quo capacity that would be underwater at the reopen.
- **M6** coverage = share of (token, closure) with lo ≤ P_resume ≤ hi, at the normal and stress levels, for each of the
  four checkpoints.
- **Cross diagnostics:**
  - mode counts; reserve-binding share (`cross.reserve_binds`);
  - lot-cap and bid-cap hits; merges and ticks below the reserve (B1);
  - sold / supply;
  - closures where m = 1 raised > out(sold · P_resume) (expected 0; reported, never adjusted).
- **Aggregates (Q16):** sums over closures and the worst closure (headline); mean and P99 per closure (tables, spec §5);
  closures with M2a > 0; the worst 10 closures for M2a, M2b, M3, M4; the joint-drop table; the real-weekend table
  (separate).

## 4. Sensitivity grid (one at a time around the primary)
| Run | Changes |
|---|---|
| primary | latest positions, latest_pre_resume, size order, m = 1, fresh band, USD-invariant depth, usdcPx sidecar |
| pos-63186122, pos-66210122 | positions snapshot |
| depth-median, depth-worst_250k | resume curve |
| depth-qty | B2 token-quantity-invariant scaling |
| m-2, m-4 | demand factor (labelled as an assumption) |
| order-random ×200 | seeds 0–199. The status quo only; the cross does not depend on order. Reported as mean, P5, P95 across seeds. |
| stale-band, spcx-paused | M5 only |
| usdc-1e8 | debt priced at 1e8: count of eligibility flips and max \|ΔM1\| (the A3 bound) |
| real weekends ×13 | own snapshot, own P_resume, own depth points, D from `dex_weekend.csv` |

Runtime budget: < 15 min offline on 2 cores and 7.4 GB.
- Estimate: LOCO folds and w once (~1 min); per run, integer HF for 618 × 653 (only closures with eligible positions do
  more work) plus Fraction clears; ~30 s per run; ~3 min for the 200 seeds.
- Total about 6–8 min, measured on a synthetic full-size fixture before the real run (B8). Over budget: report; nothing
  is cut silently.

## 5. Headline template (filled exactly as computed)
> Labelled historical replay: applying the 653 weekend and holiday gaps of 2015–2026 to today's Aave V4 positions (Base
> block 69,234,122) and today's measured pool depth, **[A]** of liquidatable debt would have been stuck at the reopen
> under the status quo, against **[B]** with Gapguard's opening cross (pool-arbitrage demand only, m = 1), and **[C]** vs
> **[D]** unresolved after the open, summed over all closures (worst closure **[E]** vs **[F]**). This is a model: 48 of
> 51 real liquidations through F01 were on weekdays. Borrowers would have paid **[G]** vs **[H]** in liquidation cost,
> lenders would have lost **[I]** vs **[J]**, and risk mode removes **[K]** of weekend borrowing capacity on frozen
> prices. Gapguard is not better on: **[list, or "none"]**.

Every number cites its run id. The real weekends get their own line: "On the [13] real weekends since launch: [x]
eligible positions, [stuck SQ] vs [stuck GG], …". A metric counts as "not better" if the Gapguard sum is larger
(M2a, M2b, M3, M4) or M5 ≤ 0.

## 6. Code layout
`py/src/gapguard/replay/`:
- `aavemath.py` — integer LiquidationMath port (done).
- `cross.py` — the ref_cross loader plus contract rules (done).
- `depth.py` — curves, out, Q, R, bids with B1 merging.
- `bands.py` — LOCO params_c, band per checkpoint, borrowPrice, risk CF.
- `inputs.py` — snapshot → ints, configs, gaps, depth, real weekends, manifest pin, HF check.
- `engine.py` — per closure: R1, both worlds, post_open, metrics.
- `run.py` — grid, run ids (sha256 of the canonical config JSON + manifest sha, first 12 hex), `results/f08/runs/<id>.csv`,
  `summary.json`.
- `report.py` — REPORT.md, charts 1–4, `headline.json` (run ids, git commit, manifest sha).

CLI:
- `gg replay run [--positions latest|all3] [--depth latest|median|worst|qty] [--order size|random] [--m 1,2,4]`. No
  flags runs the full pre-registered grid.
- `gg replay report`.
- `gg replay check`: the HF check on every used snapshot plus the B7 assertions.

Reused: `model.band.compute`, `model.evaluate.{fallback_folds, loco_fallback, widen, gap_pairs}`,
`model.fit.{pairs, CHECKPOINTS}`, `model.dataset.load`, `data.positions`, `util.write_if_changed`,
`spike.snapshot.git_commit`.

## 7. Tests (offline)
- **Ports:** 155/155 liquidation vectors (every field, reverts and deficit); toLiquidator = seized − fee; 47/47 cross
  vectors via the wrapper; the reserve-binding rule; top-tick clamp; min tick.
- **Depth:** interpolation through the grid; path independence; extrapolation never gives a negative marginal; B2
  scaling.
- **Demand:**
  - k·A(p)/p ≤ m·Q(p) at every tick;
  - at m = 1, raised ≤ out(sold·P) + n_bids units, on random concave curves;
  - the same check on all real curves (3 resume curves + post_open × 7 tokens), as the pre-run check;
  - B1 merging keeps the total budget at or above the reserve, puts no bid below the reserve, and respects the 256 and
    10 USDC limits.
- **Bands:**
  - LOCO exclusion: perturbing c's g leaves c's band unchanged and changes another closure's band;
  - w is recomputed without c;
  - D widening matches `band.compute`.
- **Risk mode:** the forge cases of §2.10.
- **SPCX:** the rule; the reserve-list assertion.
- **HF check:** the function on a synthetic snapshot (pass, and fail when one field moves).
- **Hand-built closure:** 3 positions, 1 token, with known M1–M5 in both worlds.
- **Status quo:** κ, stuck, post_open reset, and the seeded order.
- **Gapguard:** lot cap; settlement (paid, unpaid, surplus, returned); bad debt.
- **Determinism:** two runs byte-identical.
- **Pins:** manifest-pin refusal; B7 assertions on fixtures.
- No unit test reads real positions.

## 8. Steps and commits (`f08-replay-backtest`, Co-Authored-By trailer, never push)
1. `test(f08): failing port tests` (done, 2cf13db).
2. `feat(f08): integer LiquidationMath port and cross wrapper pass all vectors` (done, 0456ebc).
3. `docs(f08): pre-registration (F08-plan.md)`: this file.
4. `test + feat(f08): replay engine on synthetic fixtures`, including `gg replay check` and the synthetic full-size
   timing fixture.
5. **CHECKPOINT (B8): STOP.** Run `gg replay check` (HF on all 13 snapshots, avg_cf agreement, sidecar vs `pre_answer`,
   B7) and the synthetic timing. Report the HF max diff per snapshot, avg_cf agreement, mismatches, runtime and test
   count to the owner, together with the Q7 command. Continue only after the owner replies.
6. `data(f08): the pre-registered real run and results` (`gg replay run`, `gg replay report` inputs).
7. `docs: REPORT, D-025, CLAUDE.md, CONTEXT.md`. CLAUDE.md gets the B9 routine: after the four `gg model` commands,
   `cd cre/gapguard-workflow && bun run sync --check`. If out of sync: `forge build` in `contracts/`, `bun run sync`,
   `bun test`, then commit as `chore(cre)`.

PR text in `/tmp/pr-f08.md` after the owner confirms the build.

## 9. Owner answers (2026-12-15)
- Q1: stop at HF ≥ 1.
- Q2: yes, try the next collateral.
- Q3: same largest-first order in both worlds; keeper order logged as an F09 limitation.
- Q4: caps modelled, with B1.
- Q5: USD-invariant primary, plus B2.
- Q6: yes, with B1.
- Q7: the owner runs the read-only diag before commit 5.
- Q8: recompute exactly what `band.compute` reads; report changed closures.
- Q9: B6.
- Q10–Q15: as recommended.
- Q16: sums plus the worst closure in the headline; mean and P99 in the tables.
- Q17: yes.
- Q18: yes.
- B1–B9 as written in the sections above.

## 10. Deviations
From the spec (logged before the run):
| # | Spec | Now | Reason |
|---|---|---|---|
| A1 | signal band after HIP-3 listing | fallback band at every checkpoint, LOCO, w recomputed without c | F03 rule 1 failed everywhere; D-020 |
| — | 651 closures | 653 | data through 2026-12-11_14 (pinned manifest) |
| A2 | "a Python port" | integer port, 155/155 exact, plus the HF check on every snapshot | real data is ground truth |
| A3 | (unspecified) | USDC at the sidecar price in both worlds; 1e8 as a bound run | Aave values USDC with the capped feed; F05 Q3 |
| A4 | (unspecified) | SPCX rule §2.3 | SPCX is in the snapshot only as USD |
| A5 | floor `lo·(1 − maxBonus)` | D-022 floor, reserve, between-tick price, no fee in the cross | D-022 |
| A6 | demand at average price | exact budgets from R(p), B1 merging | exact-in budgets need a construction |
| A7 | (partly specified) | §2.5 sequence, toLiquidator sold, S_prev reset at post_open | Q1–Q3 |
| A8 | M3 single number | adds the actual-bonus and max-bonus benchmarks | D-022 guarantee |
| A9 | M4 | bad debt kept apart from unresolved and SPCX | honesty |
| A10 | "STRESS and PAUSED rules" | exact port, cited tests; stale variant | F05 |
| A11 | joint drops recomputed | the F01 list | stability |
| B1–B9 | — | as above | owner amendments |
| — | spec §6 "nearest depth point" | each real weekend's own points; no fallback | B7 |
| — | spec F06 "worked example" | 47/47 vectors (superset) | F06 |
| D1 | §2.2 "every supplied token is enabled collateral" | not-enabled collateral inferred per HF-check failure: the unique subset of held tokens whose removal reproduces both the snapshot's `hf` and `avg_cf` (avg_cf to 1e-12); excluded from HF and seizure; no unique match stops the run. 62 rows over 10 snapshots (primary 9), all unique; every snapshot passes after D1. Rows in `py/results/f08/collateral_off.csv` | B8 checkpoint: 62/62 failures were disabled collateral; the snapshot has no `usingAsCollateral` flag |
| D2 | §5 [K] (sum) | M5 in the headline = mean per weekend over the 653 closures, with min–max and P5–P95, labelled "per weekend"; no sum | owner, B8 checkpoint |
| D3 | Q7 | config check passed at 63,186,122 / 66,210,122 / 69,234,122 (owner ran `diag_aave_liquidation.py`): liquidation config (1.24e18, 0.9e18, 9000) and every reserve's CF / maxBonus / fee equal the port's inputs; oracle prices equal the sidecars; AMENDMENT 3 PASS. Limitations: drawnIndex = RAY assumed (on-chain 1.0063 RAY at 69,234,122; totals unaffected), premium = 0 (SPCX has risk premium 1000); the HF check confirms total debt | owner, B8 checkpoint |
| D4 | — | floor-blocked crosses (lots enlisted, freeze-band floor > P_resume) counted on their own line; if Gapguard − status quo summed over those closures is > 0 on a metric, that metric is named in the "not better on" line | owner, B8 checkpoint |
| — | — | freezes before SPCXc was listed (2026-09-26 … 10-31): SPCX price 0, refused if any row holds SPCX | sidecar has `SPCXc: null`, `coll_other_usd` all 0 |

Not changed by D1 (diagnostic only, reported as a limitation): positions without debt cannot be HF-checked; 15 of them in the primary snapshot show the same avg_cf mismatch and are kept as supplied (M5 capacity overstated for those).

Follow-up (not F08): the spike snapshot should store the on-chain collateral-enabled flag (a future D-014 deviation like D-024).

After the first real run (no rule, parameter or metric definition changed):
- `fix(f08)` 70a8872: the integer cross count was dropped from the run CSV together with the traced per-cross list,
  so summary.json had no cross diagnostics. Reporting only: a rerun left every other CSV column and every
  summary.json value identical, run ids unchanged (compared against the owner's copy and a regenerated pre-fix run).
- Presentation-only report edits (2cb96cb), listed in REPORT.md: "—" for missing values, the M5 table per weekend
  without a sum (D2), a traced breakdown of the no-demand crosses.
