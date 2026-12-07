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

## Rejected
- R-001 · 2026-12-04 · A GitHub Actions scheduler and a `data` branch for snapshots. Snapshots come from the local, idempotent `uv run spike snapshot`, committed to `main` as `data(spike): …`.

## Roadmap (locked by D-018)
| Phase | Feature | Delivers | Status |
|---|---|---|---|
| 0. Foundation | F00 Repo setup | Repo, CLAUDE.md, docs, tooling, accounts | done |
| | F01 Validation spike | Weekend-gap data and the pre-registered verdict (DISCUSS) | merged (PR #1) |
| 1. Data and model | F02 Data pipeline | `py/` project, one versioned dataset, the closure schedule | merged (PR #2); fix `fix-pending-closure` merged (PR #4) |
| | F03 Gap band model | Conformal band, calibration report, params and vectors | merged (PR #3) |
| 2. On-chain core | F04 Band registry, oracle, replay feed | Schedule-driven phases, bands via CRE reports | in build |
| | F05 Market and risk mode | Aave-V4-mirror market, fork-proven maths, risk mode | spec |
| | F06 Opening cross | Uniform-price batch for reopen liquidations, CRE keeper | spec |
| 3. Automation | F07 CRE workflow | Band and keeper handlers, `demo` and `shadow` targets | spec |
| 4. Evaluation | F08 Replay backtest | Headline numbers, status quo vs Gapguard | spec |
| 5. Product | F09 Testnet deployment | Deployed contracts and a scripted demo weekend | spec |
| | F10 Dashboard | Static site on Vercel's free tier | spec |
| | F11 Launch docs | README, architecture, integrations, launch drafts | spec |

## Open
- None. New questions get a new O-number here and are settled before the spec that needs them.
