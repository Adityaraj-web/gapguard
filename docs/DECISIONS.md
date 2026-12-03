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

## Draft roadmap (not locked)
| Phase | Feature | Delivers |
|---|---|---|
| 0. Foundation | F00 Repo setup | Repo, CLAUDE.md, docs, tooling, accounts |
| | F01 Validation spike | Weekend-gap data and the pre-registered verdict |
| Gate | Discussion (b) → (c) → (d) | Challenge, architecture, locked decisions, remaining specs |
| 1. Signals and model | F02 Weekend data pipeline | HIP-3, c-token DEX and oracle data, historical and live |
| | F03 Gap band model | Quantile model plus a calibration report |
| 2. On-chain core | F04 Band registry and weekend oracle adapter | Session-aware oracle with staleness guards |
| | F05 Risk mode | Borrow haircut and pause policy |
| | F06 Opening-cross auction | Uniform-price liquidation at reopen |
| 3. Automation | F07 CRE workflow | Computes and posts the band (simulate plus `--broadcast`) |
| 4. Evaluation | F08 Historical-replay backtest | Bad debt with vs without Gapguard |
| 5. Product | F09 Testnet deployment | Live demo market |
| | F10 Dashboard | Band, positions at risk, auction results |
| | F11 Launch docs | README with numbers, demo video, X thread |

## Open (decided in the discussion phase, after F01)
| ID | Question | Current lean |
|---|---|---|
| O-02 | Demo testnet | Robinhood Chain testnet if CRE supports it |
| O-03 | Lending integration: Morpho Blue market vs an Aave V4 risk-steward style integration vs a custom minimal market | Undecided. Key tension: in Morpho, one oracle price drives both borrowing and liquidation |
| O-04 | Weekend sources and weighting (HIP-3, c-token DEX price, Chainlink 24/7, Pyth) | Undecided; check whether the sources are actually independent |
| O-05 | Gap model and how calibration is reported | Undecided (start: quantile regression) |
| O-06 | CRE scope: what runs as a workflow, and which chain it writes to | Simulate, plus `--broadcast` to the testnet |
| O-07 | Reopen auction: Uniswap CCA vs a minimal custom batch auction | Undecided |
| O-08 | Repo structure and stack beyond `research/spike/` | Undecided |
| O-09 | Scope cuts | Undecided |