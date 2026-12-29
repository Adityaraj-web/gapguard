# Decision log

Each entry has an ID, a date, the decision and the reason. A locked decision changes only through a new entry that supersedes it.

## Locked

### D-001 · 2026-12-04 · Measure on a Base mainnet fork, demo on a testnet, never deploy to mainnet
- The backtest and ground truth use archive RPC reads and Anvil forks of Base mainnet, because the real positions, oracle behaviour and DEX depth exist only there.
- The public demo runs on a testnet so anyone can verify it. Robinhood Chain testnet is preferred; the final choice depends on F01 step S7 (CRE supported chains).
- No mainnet deployment: the code is unaudited and would hold real funds, stock tokens have eligibility rules, and mainnet adds no learning value.

### D-002 · 2026-12-04 · Validation spike (F01) before architecture
- No architecture or protocol code until the F01 verdict exists.

### D-003 · 2026-12-04 · Pre-registered spike decision rule
- GO / REFRAME / RETHINK / DISCUSS / INCONCLUSIVE, defined in `docs/specs/F01.md` §6.
- Thresholds are fixed before seeing data. A change made after seeing results is logged as a deviation, with the reason.
- Whatever the verdict, the goal stays a functional app with a clear purpose. The verdict changes the headline and the emphasis, not whether we build. RETHINK or DISCUSS triggers a discussion before any code.

### D-004 · 2026-12-04 · Solo portfolio project, no hackathon deadline
- Scope is cut for quality and clarity, not time pressure.
- CRE stays in scope as a learning goal, but the system must not depend on DON deployment (Early Access).

### D-005 · 2026-12-04 · Zero cost
- Allowed: Alchemy free plan (archive included), Hyperliquid public API, yfinance or Stooq, the Aave V4 public API, CRE CLI simulation, testnet faucets.
- Pyth now needs an API key, and its free option is a trial. Pyth is therefore optional and must not become a hard dependency unless a free path is confirmed.

### D-006 · 2026-12-04 · Backtest headline is a labelled historical replay
- 2015–2026 closure gaps are applied to real on-chain positions and liquidity on a Base fork, with vs without Gapguard.
- Real weekends since 2026-09-25 are reported alongside.
- Reason: about 10 real weekends would almost certainly show zero bad debt either way, which proves nothing. The replay gives enough events to measure the tail honestly.

### D-007 · 2026-12-04 · Process
- Work one step at a time. Features are built one by one: spec, plan, tests-first build, review, explanation, merge with `--no-ff`, then delete the branch.
- The draft roadmap below is locked only after the discussion phase. Every spec after F01 is written after its decisions are locked.

### D-008 · 2026-12-05 · Discussion phases compressed into one decision sheet
- F01's verdict was DISCUSS (pooled corr 0.617, n = 59 closures). D-003 requires discussion before more code.
- The owner chose to settle phases (b) challenge, (c) architecture, (d) open decisions and (e) feature list in one decision sheet (Lesson 2 plus the sheet, 2026-12-05), and to study each feature in depth after the build. D-003 is met: every decision below is written down before any spec.

### D-009 · 2026-12-05 · Headline and framing (was O-10)
- Reframe. Since 2015, price gaps alone would not have produced bad debt on Aave's stock market at today's parameters (F01: worst gap −14.9%, cushion ≥ 21% at HF 1.05). The real risk is execution at the reopen: liquidations that all trigger on one oracle update, sold into thin pools, with a fixed bonus paid by borrowers.
- Gapguard is a weekend safety layer: a calibrated band while the oracle is frozen, a risk mode against borrowing on stale prices, and an opening cross that clears reopen liquidations at one price.
- F08 headline metrics: stuck and unresolved debt, cost to borrowers, lender loss, and weekend borrowing capacity removed, status quo vs Gapguard, on the labelled replay (D-006), with real weekends alongside. "Bad debt avoided" is not the headline. The replay is labelled as a model because 48 of 51 real liquidations were on weekdays.

### D-010 · 2026-12-05 · Demo testnet (was O-02)
- Robinhood Chain testnet (46630): CRE lists it, the faucet stock tokens are verified (F01 S7).
- Demo collateral: the faucet TSLA and AMZN tokens. USDC is our own `MockUSDC`, labelled as a test token. Prices come from `ReplayFeed`, an owner-driven AggregatorV3 mock, because there is no Coinbase price source on the testnet.
- If the CRE MockForwarder has no code on 46630 (F04 D1), stop and revisit this decision.

### D-011 · 2026-12-05 · Weekend sources (was O-04)
- Primary signal: HIP-3 (`xyz:<TICKER>`), completed candles only.
- Secondary: the deepest c-token/USDC pool price on Base. It can only widen the band, never narrow it, because its predictive value is not yet measured.
- Anchor: the frozen oracle price. History: Yahoo daily (Stooq is unusable). No Pyth (D-005). Nothing depends on Chainlink 24/7.

### D-012 · 2026-12-05 · Band model (was O-05)
- Centre `β_k·r` per checkpoint; width from split-conformal quantiles of pooled residuals standardised by each ticker's gap σ; 95% (normal) and 99% (stress). Leave-one-closure-out evaluation.
- Fallback band without the signal, from all 651 closures. Pre-registered shipping rules in F03 §M3.

### D-013 · 2026-12-05 · Lending integration (was O-03)
- A custom minimal market whose liquidation maths mirrors Aave V4 exactly, proven by a fork test against the live spoke (F05 L3). Multi-collateral, USDC-only debt.
- Reason: Aave V4 and Morpho liquidate atomically, so no outside contract can hold collateral for an auction; Morpho's oracle is immutable per market; Aave's configuration needs governance.
- Aave V4 and Morpho integration paths are written up in F11, not built.

### D-014 · 2026-12-05 · Repo structure and stack (was O-08)
- `research/spike/` stays as F01 left it, except new snapshot data.
- `py/`: uv project `gapguard` (CLI `gg`) that reuses the spike's modules through an editable path dependency on `research/spike`. No moved or copied modules. (Refines the sheet's "move" wording: a path dependency keeps F01 reproducible and avoids duplication.)
- `contracts/`: Foundry, OpenZeppelin 5.x. `cre/`: CRE TypeScript SDK with Bun. `web/`: Next.js static export, Tailwind, viem.

### D-015 · 2026-12-05 · CRE scope (was O-06)
- One TypeScript workflow, an hourly UTC cron plus an HTTP trigger, two handlers: band (FROZEN) and keeper (RESUMING: enlist and clear).
- Time comes from a committed closure schedule, so no time-zone logic runs in WASM.
- Runs through `cre workflow simulate`; `--broadcast` to Robinhood testnet via the MockForwarder. Receivers check the forwarder, chain selector and scheduled timestamp (replay protection).
- Targets: `demo` (testnet market, scenario signals) and `shadow` (live Base prices and HIP-3, written to a shadow registry on testnet).

### D-016 · 2026-12-05 · Opening cross (was O-07)
- A custom single-shot uniform-price batch per (closure, asset), inspired by Uniswap CCA, not CCA itself.
- Bids (tick, USDC budget) collected during the freeze and withdrawable until the resume. Floor `band.lo·(1 − maxBonus)`. Lots are the Aave-mirror seize amounts, so a borrower never loses more than Aave would take. Surplus goes back to borrowers. Unsold collateral returns to positions and the normal liquidation path reopens at `crossEndsAt`.
- Reason: CCA's graduation refunds and locked bids don't fit liquidations, and Aave has no escrow to auction from (Lesson 2).

### D-017 · 2026-12-05 · Scope cuts (was O-09)
- No interest accrual, reserve factor, flash loans, governance, upgradeability or permit. No Pyth. No mainnet transactions. No order-book work beyond what F01 captured.
- The dashboard is read-only plus one write action: a test bid on testnet.

### D-018 · 2026-12-05 · Roadmap locked
- F02–F11 as in the table below. Specs written together on 2026-12-05 and committed to `main` before F02's branch.

### D-019 · 2026-12-05 · Keys and broadcasting
- Only throwaway testnet-only wallets. Foundry uses an encrypted keystore; the CRE simulator's key lives in `cre/.env` (gitignored).
- Claude Code runs tests, Anvil and dry-run simulations only. The owner runs every testnet broadcast. Scripts refuse every chain except 31337 and 46630.

### D-020 · 2026-12-08 · Band target stays g (was O-11)
- The shipped band stays calibrated on the daily gap g. D-011 is unchanged: the DEX price only widens the band.
- Evidence (`py/results/f03/REPORT.md`, "Input to O-11", data manifest `dae3353b…`, 12 closures / 84 token-closures since launch): at `freeze` the g band covers 98.8% of the oracle reopen jump j with a mean borrow haircut of 3.32% (P95 5.32%). The j-calibrated LOCO band covers 91.7%, below the 93% bar, at a 1.79% haircut; its stress level is not estimable (min training n 77 < 199).
- Pre-registered switch rule: when j has ≥ 40 closures, rerun F03. Switch the normal level to j (and/or DEX centring at freeze) only if that band reaches ≥ 93% LOCO coverage and is ≥ 10% narrower than the g band on the same pairs. The 99% (stress) level stays on g until j has ≥ 200 closures.
- O-11 was named in `docs/specs/F03-plan.md` (amendment A3) and REPORT; it was never listed under Open here.

### D-021 · 2026-12-08 · F05 market and Aave V4 parity (plan answers, amendments, gate outcomes)
- **Plan answers** (`docs/specs/F05-plan.md` §8):
  - Q1: the replay fixture holds tx hashes, blocks, apiHF, reserve ids and apiDebt, and **no borrower addresses**. Tx
    hashes are public chain data, not the forbidden address list. Users are decoded at run time. A `to` that is not a
    contract (an EIP-7702 EOA, a liquidator) is stored as `toKind` + keccak(address). That EOA stays in the committed
    history (`9ca5ed0`, `e33b611`); it is public through the committed tx hashes. A history grep of `98e59e7..HEAD`
    finds 0 borrower addresses.
  - Q2: Tier B uses the real liquidated positions at their pre-tx state. Q3: the market values MockUSDC debt at a
    constant 1e8 (Aave: capped USDC/USD, 0.99979 at block 67,002,122 (snapshot JSON); noted for F08).
  - Q4: the lot holds the full seized amount (fee included) and stores `protocolFee`; F05 charges no fee in the cross
    path. Q5: liquidation and enlist use normal debt; borrow and withdraw checks count pending; settlement works in
    any phase; the lot is deleted on settle. Q6: `withdrawSurplus()`. Q7: the $1,000 dust rule mirrored exactly
    (testnet liquidations are full liquidations). Q8: the L1 probe is Python.
- **Amendment 3** (D2): for the 8 stock sources `latestAnswer() == latestRoundData().answer == getReservePrice` at
  block 65,944,386: PASS.
- **Amendment 4** (hard gate): parity exact, 0 wei, no tuning; any failure commits nothing and stops. It passed.
- **Source verification:** spoke impl, LiquidationLogic, AaveOracle and hub proxy by Sourcify; the **hub impl
  (`0xF912…`, not on Sourcify) verified by local recompile, not Sourcify**: solc 0.8.28 viaIR, runs 22,300, cancun,
  byte-identical runtime at three blocks (STRONG PASS).
- **Read-only fork runner (a D-019 deviation).** `contracts/script/fork_parity.sh` runs Foundry fork tests against
  Base mainnet (chain 8453) because the c-tokens (code `0xEF`) execute only on CLI forks with `--network base`. It is
  read-only: no `--broadcast`, keys, keystore, accounts or `cast send`; it refuses any chain id but 8453, never prints
  the RPC URL, and exits non-zero unless every expected test ran and passed.
- **Replay detector.** The state diff marks REVERT frames but not halts. A replayed earlier tx now fails if its top
  frame reverted or halted (`vm.lastCallGas()`: frame gas > 0 and none left). Refinements: a 21,000-gas transfer
  (no execution gas) is not a halt; after a contract creation `lastCallGas` is stale, so creates get the revert check
  only. Blind spots (accepted): a create that halts is not detected; a call that succeeds spending exactly all of a
  non-zero frame reads as a (false) mismatch, never a silent pass.
- **Exclusion outcome.** `0x469c7aa5` (an on-chain out-of-gas earlier tx read as success) was excluded at commit 3 and
  restored after the halt fix: (g) 0 mismatches over 366 earlier txs, (h) equal, parity 22/22. Exclusions counted
  against the minimum of 5; no widening, no substitutes.
- **c-tokens** have the one-byte code `0xEF` and run only under `--network base` on CLI forks; F08's Anvil fork must
  do the same. The committed fixture stores log hashes (keccak of topics and data), not logs.
- **Tier B** scales all of the user's collateral sources by one common price factor (a single source could not reach
  the crash HF on multi-collateral users). `vm.revertToState` does not undo `vm.mockCall`: mocks are cleared after each
  scenario and a test asserts none remains. The pre-registered dust scenarios: MustNotLeaveDust does not revert on
  `0xd9a8d2f5` (collateral-capped at real prices) and collateral dust is unreachable there; both stay L1-only.
- **Gas:** Anvil replay gas is not Base gas (27 of 997 earlier txs differ); compare state and logs, never gas.
- **Market deviations:** bad debt waits while a lot is open (a lot may return collateral); `setCrossVenue` may replace
  the venue only while no lot is open (`VenueHasOpenLots`, invariant I5); Aave's liquidation config constants for the
  tests live in `contracts/test/market/utils/AaveParams.sol` (from D2), the per-asset parameters come from the CSV.

### D-022 · 2026-12-10 · F06 opening cross (plan answers, amendment to D-016)
- **Plan answers** (`docs/specs/F06-plan.md` §7–§8):
  - Q1: the floor comes from the window's **first** band, via an additive `BandRegistry.firstBandFor(asset,
    closureId)` stored once per window. Whoever opens the cross can't pick the floor.
  - Q2: the clearing price may sit between ticks (CCA-style): `p* = ⌈A·k/S⌉` when the budgets above the margin already
    cover the supply, also at the reserve. The spec's tick-only rule could sell more than the supply.
  - Q3: band staleness at clearing is ignored. No band in the window means no cross; liquidation then waits for
    `crossEndsAt`.
  - Q5: rounding dust goes to the cross's `feeRecipient` through `sweepDust`, only after every bid is claimed and every
    lot is settled. Never to the market, which would break F05 invariant I1.
  - Q6: `bid(asset, maxPrice, budget)`; post-window functions take `(asset, closureId)`.
  - Q7: a cross nobody clears before `crossEndsAt` expires: full refunds, full lot return, then the normal path.
  - Q8: `minBidBudget` defaults to 10 USDC. MockUSDC's open mint means it is no anti-spam on testnet; production needs
    a real cost or no cap.
  - Q9: an independent `fractions.Fraction` reference in `py/scripts/ref_cross.py`.
  - Q11: the Lesson 2 test uses `tickBps = 25`.
- **Fee (F05 Q4): option A, no protocol fee in the cross.** The full `seized` amount, fee portion included, is sold for
  the borrower. `lot.protocolFee` stays recorded for F08. D-017's text doesn't list fees; F06 spec §2 does ("fees on
  the cross"), and this follows the spec.
- **Amendment to D-016: clearing reserve.** `reserve = max(floor, ⌈P·10_000/maxBonus⌉)`, with `floor =
  ⌈band.lo·(20_000 − maxBonus)/10_000⌉` (maxBonus in BPS above 10,000) and P the oracle's liquidation price read inside
  `clear()`. The clearing walk stops at the reserve. Placement still uses the band floor and its ticks. Guarantee:
  **the cross never sells below Aave's max-bonus price at the reopened oracle price.** Unsold collateral returns, and
  the normal path applies after `crossEndsAt`.
- **Reopen gate (amendment A1).** Enlisting needs the asset's feed to have reopened: feed `updatedAt ≥ resumeAt`.
  `clear()` reads P only under the same condition. If lots exist but the feed doesn't count as reopened at clear (e.g. a
  backdated ReplayFeed round), clear sells nothing and returns every lot (MODE_NOT_REOPENED).

### D-023 · 2026-12-10 · F07 CRE workflow (plan answers, deviations, gate outcomes)
- **Plan answers** (`docs/specs/F07-plan.md` §7–§8):
  - Q1: the band maths is a **float64 port of `band.py`**, operation for operation, with bigint only at the edges
    (prices ≤ 2^53). **Supersedes spec W4** (integer-exact). HARD GATE passed with no tuning: T-B1 85/85 and T-B2 28/28
    under `bun test`, and T-B4 `selftest 85/85 28/28` inside WASM via `cre workflow simulate`.
  - Q2: shadow writes only kind-1 reports to a shadow BandRegistry on 46630, only with the owner's `--broadcast`. In F07
    its receiver stays unset: shadow logs the report hex and never calls `writeReport`. `run.sh` refuses shadow
    `--broadcast` while the receiver is unset, and any write chain other than 46630. F09 deploys the shadow registry.
  - Q3: HIP-3 is fetched only when the selected checkpoint has `use_signal=true` (never under the shipped params). A
    missing signal follows F03's `no_signal` fallback. The demo scenario file moves to F09.
  - Q4: `mode = 1` only if `params.checkpoints[k].use_signal` and `reason ∈ {no_signal, stale}`, else 0; `stress_width`
    dropped. Under the shipped params `compute` returns `fallback/use_signal_false` at every checkpoint, so every
    shipped band is mode 0 (tested on all 36 shipped vectors).
  - Q5: crons at :05 and :52. **Wording correction:** the :52 slot lies in `[clearAt, crossEndsAt)` iff
    `settleBuffer ≥ 480 s` (the amendment said "≤ 480"); :05 stays before `clearAt` iff `settleBuffer < 3300 s`. With
    `settleBuffer = 600` a test checks the slot for all 58 bundled windows.
  - Q6: the HTTP payload carries an explicit `at`. Q7: option A, Multicall3 (G8: code on 46630). Q9: a failed DEX read
    omits the asset. Q10: checkpoint 255 is never sent. Q11: `cre/scripts/local-fixture.sh`, 127.0.0.1 only, Anvil's
    unlocked dev accounts (no key in the repo or the command line). Q12: the owner installed Bun 1.4.5.
- **Q8 deviation: every read uses `latest`** (config `readBlock`), not finalized for band reads. Finality lag on
  2026-12-10: 46630 1,331–1,373 s (G9), Base 1,033 s. A finalized `currentWindow()` read fails for ~22 min after a
  freeze, and a finalized Base read misses rounds from the last ~17 min before it. Safety stays on chain (every
  receiver re-checks) and in the band handler's `updatedAt < freezeStart` check.
- **C-8:** F06's planned `WrongClosure` check on kind 3 was not implemented; CrossKeeper acts on `(asset, closureId)`
  as sent. The workflow takes `closureId` from the bundle and asserts that `BandRegistry.currentWindow()` equals it
  (else nothing is sent). No contract change. **C-9:** stale "reserved for F06" lines fixed (comments only).
- **Gas** (`contracts/test/cross/KeeperReportGas.t.sol`, cold, `onReport` only): ENLIST n = 1/8/16/20/24/32 →
  945,559 / 3,278,767 / 5,945,874 / 7,279,675 / 8,613,609 / 11,281,974; BAND 2/7/16 → 555,209 / 1,719,806 /
  3,821,002; CLEAR worst case (256 bids, 64 lots) 9,454,874 at a 9.7M cap with 8 lots left, follow-up 1,558,569.
  `nEnlist = 20` (largest n ≤ 8M = 10M CRE cap − 20%); gasLimit BAND 5,000,000, ENLIST 10,000,000, CLEAR 10,000,000
  (an exception to ×1.25: CrossKeeper stops settling at `settleGasReserve` 300k).
- **Other build decisions:** CLEAR's replay pre-check skips at `at ≤ lastScheduledAt(3)` (its payload repeats, so an
  equal `at` would revert `ReplayedReport`); ENLIST skips at `at < last`. At most 10 writes per run. Keeper config:
  `maxBorrowers × (2 + assets) ≤ 128` (≤ 7 user reads + 2 of the 15-call budget). HIP-3 uses 5-minute candles only.
- **CRE facts (verified 2026-12-10, CLI v1.42.0, SDK 1.25.0):** in simulate a cron `scheduledExecutionTime` is the
  **next** slot, so broadcasts use the HTTP trigger with `at` = now (`run.sh … now`); a dry-run `writeReport` returns
  SUCCESS without executing the receiver (acceptance is proven by the Foundry fixtures and local delivery); with no
  `CRE_ETH_PRIVATE_KEY` the simulator uses a default key for dry-run writes; ChainRead's 5 kb limit is not enforced on
  `callContract` in simulate. Key format per the CRE getting-started docs: 64 hex characters without `0x`.
- **Pinned dependencies:** `@chainlink/cre-sdk` 1.25.0, `viem` 2.58.10, `typescript` 5.9.3 (`bun.lock`).

### D-024 · 2026-12-13 · S8 snapshot closure source (deviation from D-014)
- **Change:** `research/spike/src/spike/snapshot.py` (S8) no longer builds closures from the Yahoo price calendar.
  It reads the committed `py/data/closures.csv` ∪ `py/schedule/closures_upcoming.json` (`load_closures`). The two
  files must agree on type/freeze/resume/open for a shared id, and the type must equal `timeutil.closure_type`.
  `check_coverage` requires every Saturday from launch (2026-09-25) to the head time to lie inside a closure, and
  fails when the head is past the last scheduled freeze ("extend schedule_end … rerun `uv run gg data build`").
  Boundaries are unchanged (`timeutil.boundaries`) and equal closures.csv: freeze = freeze_utc, pre_resume =
  resume_utc − 5 min, post_resume = resume_utc + 1 h, post_open = open_utc + 1 h (tested for every post-launch closure).
- **Reason:** S8 called `gaps.fetch_prices()` with `refresh=False`, and the CLI `--refresh` flag never reached it.
  The cache ended 2026-12-03, so 2026-12-04_07 and 2026-12-11_14 got only daily points (commit f27ce47). A price
  calendar can also never contain the current closure before its d_next has traded. PR #4 fixed the same problem on
  the py side only.
- **Why this option:** refetching the Yahoo tail inside S8 would still miss the current closure, would add yfinance
  to the weekly routine, and would rewrite F01's raw price cache. Copying py's holiday logic into the spike would
  duplicate code. The committed py calendar is already the repo's source of truth (P2, F04–F07).
- **Coupling:** the spike now reads two py files (not an import). They must stay committed, and the schedule must be
  extended before 2027-12-31.
- **Not changed:** `oracle.py` (S6) and `census.py` (S3 `liquidations_by_session`) also use the cached calendar.
  They are F01 one-shot steps run only by `spike all`, and are left as F01 shipped them. A rerun with a stale cache
  would make S6 pick older closures and make S3 label weekend liquidations after the cache end as "weekday".
  `spike s1 --refresh` (steps.py) does refresh.

### D-025 · 2026-12-15 · F08 replay backtest (plan answers, checkpoint answers, outcome)
- **Plan:** `docs/specs/F08-plan.md`, pre-registered and committed (ea02009) before any real position was replayed;
  owner answers Q1–Q18 and amendments B1–B9; spec amendments A1–A11 logged in its §10.
- **B8 checkpoint answers (2026-12-15, before the real run, commit 55ef428):**
  - D1: the HF ground-truth check failed on 62 positions in 10 of 13 snapshots, all because a supplied token is not
    enabled as collateral (the snapshot has no flag). For each failure the not-enabled token set is inferred as the
    unique subset whose removal reproduces both `hf` and `avg_cf`, and is excluded from HF and seizure; no unique
    match stops the run. 62/62 unique (72 token rows, `py/results/f08/collateral_off.csv`). Deviation from plan §2.2.
    Follow-up (not F08): the spike snapshot should store the on-chain collateral-enabled flag (a D-014 deviation like D-024).
  - D2: M5 in the headline is the mean per weekend over the 653 closures with min–max and P5–P95; no sum.
  - D3: the owner ran `diag_aave_liquidation.py` at blocks 63,186,122 / 66,210,122 / 69,234,122: liquidation config
    (1.24e18, 0.9e18, 9000) and every reserve's CF / maxBonus / fee equal the port's inputs; oracle prices equal the
    snapshot sidecars; AMENDMENT 3 PASS. Limitations: the port assumes drawnIndex = RAY (on-chain 1.0063 RAY at
    69,234,122; totals unaffected) and premium = 0 (SPCX has risk premium 1000); the HF check confirms total debt.
  - D4: floor-blocked crosses are counted on their own line and named in "not better on" when they make Gapguard worse.
- **Outcome (labelled historical replay, primary run `c037b1e82e18`, git 2cb96cb, manifest `1dc48c30909f1884…`):**
  liquidatable debt at resume $157,049 summed over 653 closures. Stuck at resume: status quo
  $0, Gapguard $101,215 (all but $32 from 19
  floor-blocked crosses in 7 closures: the gap fell through the freeze band's floor, so no pool bid reached it;
  D-022). Unresolved after the open and bad debt: $0 in both worlds. Borrower cost $8,036
  vs $5,278. M5 $448,206 per weekend.
  **Gapguard is not better on M2a.** Real weekends since launch: 13, 2 with eligible positions, $693 liquidatable,
  nothing stuck in either world.
- **Post-run changes (reporting only, no rule change):** `fix(f08)` keeps the per-closure cross count in the run
  CSV (a rerun left every other column and every summary value identical; run ids unchanged); presentation edits to
  REPORT.md listed there.
- **Read with:** the replay is a model (48 of 51 real liquidations through F01 were on weekdays); today's positions
  are small relative to measured pool depth, so the status-quo race never stalls on liquidity in this replay.

### D-026 · 2026-12-16 · F09 testnet deployment and demo (plan answers, O-12, deviations)
- **Plan:** `docs/specs/F09-plan.md`; owner decisions E1–E11, answers Q1–Q18, amendments F1–F5; checkpoint after the
  Anvil dry runs (2026-12-15/16). Runbook and results: `docs/DEMO.md`.
- **O-12 (from D-025):** the D-022 floor (first freeze band lo·(1 − maxBonus)) blocks the cross in tail crashes (F08:
  19 crosses in 7 closures, incl. 2020-03-13, 2024-08-02, 2025-01-24); no pool-backed bid reaches it, lots wait for
  the normal path. F09 handles it by option A: D-022 unchanged, no contract change; the demo shows the floor-blocked
  path honestly. Candidate directions for later (undecided): floor from the stress band or fallbackLo, or rely on the
  reserve alone. Any change needs its own decision and a labelled re-run; the F08 headline is never rewritten.
- **Demo (E2–E5):** three scenarios, each predicted by the F08 code and matched exactly on chain in integer units:
  2020-03-13 (floor-blocked: TSLA −362.03 bps, AMZN −5.76 bps of the anchor below the floor; lots returned, fallback
  liquidation, bad debt 0), 2025-04-04 (selected by the stated rule in `py/demo/scenarios/selection.csv`; shows the
  clearing path, not evidence) and 2026-11-20 (real oracle reopen; fallback band under shipped params, signal path not
  exercised). Honest bidders only: F08 pool-arbitrage bids from the stated depth curve. Every output carries "historical
  replay on testnet time; testnet values are not mainnet evidence".
- **Anvil dry runs:** EXACT over 152 / 136 / 80 fields, invariants 14/14, 20/20, 21/21; budget per transaction = (Anvil
  execution gas + live L1 posting gas) × live gas price × 3: 0.00142 ETH when the L1 price is 0, 0.0175 ETH at block
  165,803,303, 0.0303 ETH at the 2026-12-16 spike peak (85.69 gwei/byte); the deployer holds 0.03 ETH. The 32M
  per-transaction cap is L2 execution only (CONTEXT).
- **Keys and broadcasting (E7, D-019):** 11 Foundry keystores (the existing dev wallet imported as `gapguard-dev`, 10
  new), one password file outside the repo (chmod 600); the CRE key only in `cre/.env`; every testnet command runs in
  the owner's terminal. `gg demo` refuses every chain but 31337/46630 (dry runs only at 127.0.0.1 against Anvil).
- **Testnet-only limitation (Q13):** the MockKeystoneForwarder checks no signatures; `report()` and `route()` are
  open to anyone and the metadata identity can be forged through `route()` (F09 D2), so anyone can submit reports to
  our receivers on testnet. `setWorkflowIdentity` is not set (it would add no protection here).
- **Deviations from `docs/specs/F09.md`:** (1) live windows go to the shadow registry only (Q7); (2) the CRE workflow
  reads nothing from the scenario files (Q2); (3) 2026-11-20 shows the fallback band only (Q3); (4) the creation gas of
  GapguardMarket and OpeningCross is derived (Anvil gas × the highest live/Anvil ratio) because their constructors call
  dependencies that do not exist before deploy; (5) the CRE CLI's wait-for-mining is suggested by its binary but not
  observed; the runner polls receipts itself (DEMO.md).
- **Outcome (2026-12-17, owner's testnet runs; transcript in `docs/DEMO.md`, Testnet runs):** deployed at blocks
  165,829,361–165,829,571 (`deployments/robinhood-testnet.json`, `gg demo verify` 30/30 PASS); all three scenarios ran
  on Robinhood Chain testnet and matched the F08 predictor exactly: 2020-03-13 EXACT over 152 fields, invariants 14/14
  (window 90000001); 2025-04-04 EXACT over 136, 20/20 (90000002); 2026-11-20 EXACT over 80, 21/21 (90000004). Total
  fees 0.000527 ETH over 318 transactions. Testnet deviation (6): the first 2026-11-20 attempt stopped at its first CRE
  write because the node checks gas limit × maxFeePerGas upfront (CRE: 10M × 2 × base fee = 2e14 wei); window 90000003
  was abandoned after 57 transactions (0.000048 ETH); preflight, budget and fund now check that floor for every sender
  (commit `320160b`). Follow-ups: O-13 to O-16.

### D-027 · 2026-12-19 · F10 dashboard (plan answers, amendments, deviations, design, acceptance outcome)
- **Plan:** `docs/specs/F10-plan.md`, approved 2026-12-17 with the owner's answers Q1–Q8 and amendments (§13); design
  brief `docs/specs/F10-design.md` (2026-12-18/19). Delivers `web/`, a static Next.js export (no backend, no env vars,
  no secrets) for Vercel's free tier. Tests at the end: web 239 unit + 32 post-build (`test:out`); forge 301, bun 235,
  py 938, spike 84 unchanged.
- **Answers:**
  - Q1 branch `f10-dashboard`.
  - Q2 acceptance option A (an outside bid during the freeze, withdrawn before resumeAt).
  - Q3 a "Mint 100 <symbol> (test token)" button; approve only the exact bid amount.
  - Q4 wallets found through EIP-6963 first, `window.ethereum` only if none is announced, never chosen silently; the
    owner's wallet is a new testnet-only Rabby account; the chain id is read live before every send.
  - Q5 scenario 2025-04-04.
  - Q6 a small architecture SVG (`ArchitectureFigure`, `web/public/architecture.svg` for F11).
  - Q7 an offline env-leak check, `py/scripts/diag_f10_env_leak.py`, that prints only PASS/FAIL and counts.
  - Q8 no RPC but the public one without asking the owner.
- **Amendments A1–A10** (owner, 2026-12-17; A3–A8 were given at plan approval and added to F10-plan §13 with their
  labels on 2026-12-19, with where each was applied):
  - A1 rehearse option A on Anvil first, after an id/count audit (result below).
  - A2 health factors rounded down to 4 decimals; "liquidatable" from the raw value (`hf < 1e18`).
  - A3 token labels read on chain, nothing hardcoded.
    - Applied: MockUSDC `symbol()`/`decimals()` (`web/src/lib/reads.ts`).
    - **Gaps, not changed in F10:**
      - MockUSDC `name()` is not read.
      - The pages fall back to "gtUSDC" when the symbol read fails.
      - TSLA/AMZN labels come from the deployments file, not the faucet tokens' `symbol()`.
  - A4 run folders handled with git.
    - Applied: F10-plan §7 steps 5 and 8 `mv`; A1 step 4 `git checkout --` restores F09's Anvil files; the rehearsal
      moved to `py/demo/runs/f10/` (`d5a800d`).
    - **Gap:** `git status` before and after is not an explicit runbook step.
  - A5 recovery runbook for a missed withdraw or a stopped run.
    - Applied: a one-line rule for a missed withdraw (F10-plan §7). The 90000005 recovery is recorded after the fact
      (DEMO.md, "Fund and budget before the rerun").
    - **Gap:** no step-by-step runbook was written in advance (O-17).
  - A6 the idle state reads well.
    - Applied: the last window's bands, clearing, fills and surplus, labelled "last window N … ended …", on
      `/weekend`, `/cross` and the bid form (`lib/schedule.ts`, `lib/gapstrip.ts`, `ae44f2a`).
  - A7 browser wallet funded from the faucet first, `cast send` from `gapguard-dev` only as an alternative.
    - Applied: F10-plan §7 step 3.
  - A8 diagnostic (a) ramps gently and stops at the first 429; no RPC URL but the public one in committed files or
    logs.
    - Applied: `py/scripts/diag_f10_public_rpc.py` (no `.env` read, gitignored output).
    - The source scan allows only the public RPC; `test:out` scans `out/` for provider hosts.
  - Checkpoint 1: exact pins (TypeScript 5.9.3, viem 2.58.10, Next 16.5.3, React 19.3.1, Tailwind 4.3.5, vitest
    5.1.2, `package-lock.json` committed); every `cast call --block N` within ≈ 20 min of N (the public RPC is not an
    archive node, CONTEXT); polling never overlaps and a failed refresh keeps the last good values, labelled with their
    own block, plus a visible "refresh failed" note.
  - A9 the out/ 32-byte hex allowlist is reviewed by the owner before it is committed (approved, 38 entries).
  - A10 the bid form refuses every write from the 12 project addresses in `deployments/wallets.robinhood-testnet.json`,
    case-insensitive, naming the role.
- **Deviations from `docs/specs/F10.md`:**
  1. `scripts/prebuild.ts` is `scripts/sync.ts`, run by hand, not by the build: Vercel cannot run forge or read
     outside `web/`. The generated files are committed and checked with `npm run sync -- --check`.
  2. `/` shows M1, M2a, M2b, M3, M4 and M5 (as a scorecard and a table), not "M2, M3, M4, M5".
  3. `cross.test.ts` covers all 47 F06 vectors, a superset of the worked example.
  4. The form makes supporting writes (mint, exact approve, withdraw) beside the one bid, all on 46630 only. This
     clarifies D-017.
  5. The position set comes from `GapguardMarket.borrowers()`, not events (diagnostic (c) agreed with the wallets
     file).
  6. No `tailwind.config`: Tailwind v4 is configured in CSS.
  7. No demo-video placeholder on `/`, and "2015–2026" is copied from REPORT (owner, F10-plan §15).
  8. Spec §5 amended by the design decision below.
- **Design (owner decision 2026-12-18, rollout reviewed 2026-12-19). Amends spec §5:** "one type family" becomes one
  superfamily, Adobe Source: Serif 4 for headlines and figures, Sans 3 for body and tables, Code Pro for hashes and
  addresses only. The fonts are self-hosted (subset, OFL), keep true small caps and tabular figures, and come in six
  size tokens. The rest of §5 is unchanged (AA contrast, reduced motion, 375 px, units, charts with title, units and
  source). The site is set as a markets research note: a masthead with the weekend gap strip as its rule (on
  `/weekend`, the real window in UTC), sources as footnotes per section with verification details collapsed, ruled
  tables, a warm paper / deep ink palette with one accent for the freeze, status quo vs Gapguard as solid vs hatched
  with labels. `/` carries no client code of its own (plain links, no prefetch of the live pages' viem and wallet
  code). The old chrome (LegacyShell) is removed on every page.
- **Option A rehearsal (A1, Anvil fork of 46630, 2026-12-18; `py/demo/runs/f10/anvil-rehearsal-2025-04-04/`):** the
  audit found one id dependency, bid1's `withdraw(id)` taken from `nextBidId()` in forge's simulation
  (`Demo.s.sol:42-47`), so the outside bid must land after bid1's withdraw. Under that rule the outside bid (run-time
  key, the site's `lib/bid.ts`, floor + 1 tick, 10 gtUSDC) was placed and withdrawn one block later; compare EXACT over
  136 fields, invariants 18/18. The rehearsal was first written under `py/demo/runs/anvil/`, which broke
  `gg demo budget`, and moved (commit `d5a800d`).
- **Env-leak check (Q7), run by the owner on 2026-12-18 (`cre/.env` is off limits to Claude Code):** FAIL with 1
  match, root `.env` `DEV_WALLET_ADDRESS` (the deployer's public address) in one JS chunk, from the wallets data the site
  bundles for the A10 guard and role labels. Public by design: the script allows exactly that KEY name from the root
  `.env`, with the reason written in it; any other match, including the same name from `cre/.env`, still fails.
  `RH_TESTNET_RPC_URL`, `BASE_RPC_URL` and `CRE_ETH_PRIVATE_KEY` are absent from `web/out`. To be re-run by the owner
  on the final build.
- **Owner's real-wallet checks (Rabby account gg-testbid `0x50478AF244c066d9A1774c81A6EC30998B03b555`, not one of the
  12, 2026-12-17; F10-plan §14):** EIP-6963 discovery and connect on 46630 with the idle-state disabled reason; wallet on
  Ethereum (chain 1): every write refused, and the site's "Switch to Robinhood testnet" button switched back through
  Rabby; deployer account: A10 refusal naming the role; one real mint
  `0x63ac63a970276798c374510c0854330efe153ad50dfee2413ae265035ce3fba8` (block 166,139,756, 100.00 gtUSDC).
- **Acceptance outcome (owner's runs 2026-12-18; transcript in `docs/DEMO.md`, "F10 acceptance window"):**
  - Window 90000006 (scenario 2025-04-04, no outside bid; commit `feed1ef`): compare EXACT over 136 fields, invariants
    28/28 ok (28 rather than F09's 20 because six windows are on chain; the per-cross lines as predicted).
  - The owner's `cast call` checks at block 166,470,237 match `/weekend` (TSLA band), `/market` (b2 health factor
    1.0281) and `/cross` (TSLA lot 0).
  - The site's write path on 46630 (criterion 4), from gg-testbid: bid #7, TSLA, floor + 1 tick, 10.00 gtUSDC,
    `0xf1a70e7eb0701e7f7426c8e9fdfa9de1f6ab30221d76c913523051ad8d8edcb7` (block 166,374,486), withdrawn before resumeAt
    in `0x8dd6377f1c16e954a6524378c7d3a530312852e8799c8af0f86df1a6239d9595` (block 166,375,420); the wrong-chain and
    A10 refusals from the checks above.
  - **Deviation:** that bid was placed in window 90000005, late (after the mid band, not right after "bid1 ·
    withdrawn"), and the window was abandoned. **No testnet EXACT result exists with an outside bid in the book**; that
    evidence is the Anvil rehearsal only.
  - **CRE outage:** window 90000005 stopped at the late band (T+15): the CRE CLI's credential check got HTTP 520 from
    `api.cre.chain.link`, then timed out for about 15 minutes (CONTEXT). The runner cannot resume a window after a CRE
    failure (O-17), so the owner funded the wallets again (10 transfers), checked `budget --live` (L1 gas 0) and ran
    window 90000006.
  - **Bug found in the owner's screenshots, fixed (`ae44f2a`):** after the clear, `/cross` showed "If it cleared now"
    and "1 active" although the bids had been claimed (`claim()` leaves tick totals and `activeBids` unchanged). The
    page now shows the chain's result and each claimed bid's amounts.
  - **Lighthouse on `/` (local, headless Playwright Chromium, commit `d684aed`):** desktop 100 / 100 / 100 / 100;
    mobile behind a gzip server, performance 75 / 82 / 91 over three runs (spread follows total blocking time), the
    other three categories 100. Criterion 3 is met on the desktop preset; the owner adds PageSpeed Insights on the
    Vercel preview.
- **PageSpeed Insights (owner's run, 2026-12-19):** mobile, 100 in all four categories.
- **Follow-up:** O-17.

### D-028 · 2026-12-23 · F10b cross simulator and window timeline, before F11 (amends D-018)
- **Decision (owner):** build F10b between F10 and F11. D-018's locked roadmap gains this one row; F11's spec is
  unchanged and follows it. Spec: `docs/specs/F10b.md`.
- **Why:** the live pages show something only while the owner runs a demo window. At any other time a visitor can read
  the results but cannot try the mechanism. F11's README, video and thread will link to these pages.
- **What:** two static pages in `web/`.
  - `/simulator`: the opening cross of 2020-03-13 (floor-blocked) or 2025-04-04 (clearing), with the visitor's own
    bids, cleared in the browser by `web/src/lib/cross.ts`.
  - `/timeline`: testnet window 90000006 step by step, all 86 transactions linked, built from the committed run files.
- **Limits:** D-017 holds. The two pages write nothing and read no chain. No backend, env var, dependency or cost. No
  change to the contracts, the CRE workflow, the py model or F08's results; the headline stays run `c037b1e82e18`.
- **What the simulation is compared with:** the testnet result of the same cross. Before any visitor bid the two must
  be equal in every integer. F08's row for the same closure is context only, because F08 used real Aave positions.
- **Fixed before the build:** eight worked examples (spec §7), computed on 2026-12-23 with `py/scripts/ref_cross.py`.
- **O-12 stays open.** The simulator shows the floor-blocked cross as it is. A visitor can fill it only by paying more
  than the reopened price, and the page says so. It is not evidence for any O-12 option.
- **Pinned inputs:** no source may be a file the weekly data run changes; a test checks this.
- **Amends A9 (D-027):** the secret scan also accepts a transaction hash that stands in the committed `txs.json` of
  the runs these pages show, by exact match.
- **Timing:** time box 2 days, merged before the Tue 29 Dec weekly run. If the timeline is late, the simulator ships
  alone (spec §10).
- **Outcome (built 2026-12-23; plan `docs/specs/F10b-plan.md`, answers Q1–Q7 and amendments H1–H21 in §13):**
  - Both pages shipped, timeline and stepper included. The default simulation equals `observed.json` in 90 fields over
    the four crosses, plus 48 over window 90000006; W1–W8 exact. `/timeline` links the 86 transactions once each, in
    chain order, with their status and phase.
  - Chain evidence (`tx_times.json`, read-only diagnostic): every clear, reopened price, reserve and constant, and the
    refused borrow's amount, equals the committed value.
- **Deviations from the spec:**
  1. The masthead reached viem through `config/chain.ts`; the chain id and links moved to `config/links.ts`.
  2. Every bare integer of the run files is read as text, not only those above 2^53.
  3. The reopened prices and the refused borrow's amount are not in `observed.json`: both are read from the chain (H1).
  4. The diagnostic ran in build step 1, not step 3: only the `Cleared` log says which clear is which asset.
  5. `windowStrip` gained an optional label and step marks; the mode wording moved to `lib/crossview.ts`.
  6. **Criterion 6 (Lighthouse ≥ 90):** judged on desktop, and on mobile against `/`'s own "before"; the owner runs
     PageSpeed Insights on the preview (H7). *Result: live site, owner's run, all 100, confirmed 29 Dec 2026.*
  7. The stepper opens at step 0 and is hidden without JavaScript; the list is then the page (H15).
- **Also changed:** two `/cross` faults that predate F10b (the loading placeholder on phones, the bid outcome row),
  CSS only (H14).

### D-029 · 2026-12-29 · F11 launch documents (plan answers, scope change, corrections)
- **Plan:** `docs/specs/F11-plan.md`, approved 2026-12-29 with answers Q1–Q9 and amendments K1–K9; README accepted the
  same day with amendments L1–L9.
- **F11 closes with:** `README.md`, `docs/ARCHITECTURE.md`, `docs/INTEGRATIONS.md`, `docs/LIMITATIONS.md`, `LICENSE` and
  `NOTICE.md`, plus `gg docs check` and `docs/numbers.json`.
- **Scope change (owner):** the demo-video script and the X thread are postponed (O-19). The unreviewed drafts stay in
  F11-plan §11 and §12; `docs/launch/` does not exist. Acceptance criterion 4 (owner review of both) moves with them.
- **License:** MIT, except eight files derived from Aave V4 (Business Source License), listed in `NOTICE.md`. Their wrong
  headers are O-18.
- **Feed correction (L6).** Earlier entries said that the c-token price sources are not feeds labelled Chainlink, and that
  their update rule is only observed. Both are superseded (sources read 2026-12-29, CONTEXT): they are Chainlink data
  feeds, and the rule is published. During market hours they update on a 0.5% price move or at least every 24 hours; off-hours
  they stop. No bound on the price's age is given for the time off-hours. Old text stays where it is dated: F01's
  `REPORT.md` and `deviations.md`, `contracts/README.md` (F04 Deviations 7), F11's spec and plan.
- **Correction to D-009:** "cushion ≥ 21% at HF 1.05" was rounded up. F01's table gives 20.62% (MSFT) at HF 1.05, and
  16.65% (MSFT) at HF 1.00. No closure reached either line. The README uses the HF 1.00 row.
- **On D-009's "the real risk is execution at the reopen":** F08 does not show it. With today's positions, nothing got
  stuck in the status quo. The documents call it the reason for the design, not a finding.
- **How results are told (K1, K2):** the dollar figures are totals over all 653 closures, and the better and the worse
  result always stand together.
- **Number check:** every number in the documents has one entry in `docs/numbers.json` that names its file and field.
  Files that the weekly run changes can be cited only at a named commit. The two launch files may be absent and are checked
  as soon as they exist (L8).
- **Fresh clone (L1):** `forge build` must run first; without `contracts/out`, 4 py tests and 1 bun test fail. The README's
  commands were run as written on a clean clone of the branch, with an empty home folder and no `.env`: all exit 0. One
  py test is skipped there, because it reads the spike's gitignored download cache.
- **Deviations from `docs/specs/F11.md`:** (1) no video script or thread; (2) the architecture figure is the site's
  `architecture.svg`, not Mermaid; (3) the check is stricter than criterion 1: an explicit map instead of a search, and it
  also covers the three other documents; (4) the F11 row reads "built", because F11 cannot be merged on its own branch.

## Rejected
- R-001 · 2026-12-04 · A GitHub Actions scheduler and a `data` branch for snapshots. Snapshots come from the local, idempotent `uv run spike snapshot`, committed to `main` as `data(spike): …`.

## Roadmap (locked by D-018, amended by D-028)
| Phase | Feature | Delivers | Status |
|---|---|---|---|
| 0. Foundation | F00 Repo setup | Repo, CLAUDE.md, docs, tooling, accounts | done |
| | F01 Validation spike | Weekend-gap data and the pre-registered verdict (DISCUSS) | merged (PR #1) |
| 1. Data and model | F02 Data pipeline | `py/` project, one versioned dataset, the closure schedule | merged (PR #2); fix `fix-pending-closure` merged (PR #4) |
| | F03 Gap band model | Conformal band, calibration report, params and vectors | merged (PR #3) |
| 2. On-chain core | F04 Band registry, oracle, replay feed | Schedule-driven phases, bands via CRE reports | merged (PR #5) |
| | F05 Market and risk mode | Aave-V4-mirror market, fork-proven maths, risk mode | merged (PR #6) |
| | F06 Opening cross | Uniform-price batch for reopen liquidations, CRE keeper | merged (PR #7) |
| 3. Automation | F07 CRE workflow | Band and keeper handlers, `demo` and `shadow` targets | merged (PR #8); fix `fix-snapshot-calendar` merged (PR #9) |
| 4. Evaluation | F08 Replay backtest | Headline numbers, status quo vs Gapguard | merged (PR #10) |
| 5. Product | F09 Testnet deployment | Deployed contracts and a scripted demo weekend | merged (PR #11) |
| | F10 Dashboard | Static site on Vercel's free tier | merged (PR #12); fix `fix-test-latest-closure` merged (PR #13) |
| | F10b Simulator and timeline | Clear a real closure's cross with your own bids; step through window 90000006 | merged (PR #14) |
| | F11 Launch docs | README, architecture, integrations, limitations, license; video script and thread postponed (O-19) | built (D-029), awaiting review |

## Open
- O-12 · 2026-12-16 · Floor-blocked opening crosses in tail crashes (from D-025, handled for now by D-026 option A:
  D-022 unchanged). Candidate directions, undecided: a floor from the stress band or `fallbackLo`, or relying on the
  clearing reserve alone. Any change needs its own decision and a labelled F08 re-run; the F08 headline is never
  rewritten.
- O-13 · 2026-12-17 · CRE writes during L1 spikes (from D-026). On an Arbitrum Orbit chain the gas limit must cover
  L1 posting gas as well as execution. At the 2026-12-16 L1 peak (85.69 gwei/byte), ENLIST with 16–20 users
  (≈ 10.2M–12.3M) and the worst-case CLEAR (≈ 13.3M) exceed CRE's 10M limit (`cre/README.md`), so production batch
  sizing (`nEnlist` = 20 today) must account for live L1 gas on Orbit chains, not execution gas alone.
- O-14 · 2026-12-17 · `cre/README.md`'s per-broadcast check "the explorer receipt's `gasUsed` < 8,000,000" reads a
  receipt `gasUsed` that on Arbitrum includes L1 posting gas, so it mixes the L2 cap's headroom with the L1 price at
  that moment. Undecided: split it into execution gas vs `gasUsedForL1`, or keep it as a total against the CRE limit.
- O-15 · 2026-12-17 · `gg demo verify` labels the 7 shadow c-token checks `shadow.isAsset(0xb20000)`: the address is
  cut to 8 characters, and every Base c-token starts `0xb2000000…`, so the 7 lines look identical (all PASS on
  testnet). Fix: label with the whole address or the token symbol, with a test.
- O-16 · 2026-12-17 · The CRE CLI is pinned at v1.42.0 (every F07/F09 result and the upfront-fee source read are at
  that version); v1.43.0 exists. Update in a separate step with a check: `selftest 85/85 28/28`, the dry runs, and a
  re-read of the gas-limit and fee rules (`WriteReport`, go-ethereum `bind`) at the new version's pinned modules.
- O-17 · 2026-12-18 · The demo runner cannot resume a window after a CRE failure (from D-027). In F10's acceptance
  window, a CRE API outage at the late band abandoned window 90000005. After a reset, a fresh window needed a new
  fund round. Options, undecided: resume an existing window from the chain's state (the bands and steps already
  landed); retry CRE calls with backoff up to the next checkpoint's deadline; or accept abandoning and document the
  cost. Any change needs its own tests against the Anvil dry run.
- O-18 · 2026-12-29 · Wrong license headers on files derived from Aave V4 (from F11). `LiquidationMath.sol`,
  `LiquidationPath.sol`, `AaveLiquidationParity.fork.t.sol` and `AaveV4.sol` say `SPDX: MIT`, but contain material from
  Aave V4 (Business Source License); `aavemath.py` and `position.ts` carry no license note. F11 leaves the files as they
  are: `gg demo verify` compares bytecode, and a changed comment changes the metadata hash in it. `NOTICE.md` states the
  correct license until then. The fix gets its own branch soon after F11.
- F-001 · 2026-12-29 · The spike snapshot should store the on-chain collateral-enabled flag (the follow-up noted under
  D-025). Without it, F08 had to infer the disabled token for 62 positions.
- O-19 · 2026-12-29 · Demo-video script and X thread, postponed by the owner (from F11, D-029). Drafts: F11-plan §11 and
  §12, not reviewed. They must follow the README's final wording and K1, K3, K7, and the owner reviews both before use
  (F11's acceptance criterion 4). `gg docs check` covers them once they exist in `docs/launch/`.
- New questions get a new O-number here and are settled before the spec that needs them.
