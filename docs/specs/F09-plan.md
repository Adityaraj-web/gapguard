# F09 plan: testnet deployment and demo (branch `f09-testnet-deploy`)

Copied to `docs/specs/F09-plan.md` as the first build commit. Owner decisions E1–E11 are applied as written. The questions are in §9.

## 0. Context
F04–F08 run only in tests, simulations and the replay. F09 does three things:
- deploys the system to Robinhood Chain testnet (46630);
- runs three demo weekends on testnet time, each labelled "historical replay on testnet time";
- proves each demo against the F08 model, matched exactly in integer units (E4).

F09 changes no contract logic (E1, O-12 option A: D-022 unchanged). It adds scripts, a Python orchestrator, deployment records and docs.

What the code already gives (checked while planning):
- **Shipped band:** `params/band_params.json` gives the fallback band (`use_signal_false`) at every checkpoint (D-023 Q4). First-band cross floors, computed now with `band.compute` on the shipped params: **TSLA −10.488 %, AMZN −7.981 %** relative to the anchor (freeze checkpoint; mid is −10.350 / −7.912).
- **2020-03-13 is floor-blocked.** g is TSLA −14.11 % and AMZN −8.04 %. AMZN clears the floor by only 6 bps; the integer predictor decides this.
- **2026-11-20 gaps.** The real oracle reopen j is TSLA +2.26 % and AMZN +1.28 % (`oracle_reopen.csv`). Yahoo's g is +8.4 % / +5.4 %.
- **Bid timing.** `OpeningCross.bid` is open from freezeStart until clearAt. `withdraw` works only before resumeAt.
- **Enlist order.** The CRE keeper enlists users sorted by address within each asset (`keeper.ts` L164). The predictor must use the same order.
- **CRE inputs.** The band handler's only on-chain input is the ReplayFeed anchor. HIP-3 is never fetched under the shipped params, and `pool` is null on testnet. So the CRE workflow uses nothing from a scenario file (see Q2).
- **No keystore yet.** `~/.foundry/keystores` has only `confluence-deployer`, so **`gapguard-dev` does not exist**.
- **Auto-mode rules** block `forge script` and `cast send`, and the Anvil dry runs need both (Q11).

## 1. Files (new unless marked)
- `contracts/script/`
  - `Deploy.s.sol`, `Schedule.s.sol` (modes `live` and `demo`), `Seed.s.sol`, `Fund.s.sol`
  - `Demo.s.sol`: one function per runner step: anchor, resume push, frozen bid and withdraw, demand bids, claims, surplus withdrawals, sweepDust, fallback liquidation, reset
  - `lib/Guard.sol`: chain id must be 31337 or 46630
  - `config/{31337,46630}.json`: forwarder, selector, stock tokens and Base c-tokens, each with its source
  - `config/market.json`: generated from `research/spike/data/aave_reserves.csv` plus the liquidation config, with its source
- `contracts/test/script/DeployScript.t.sol`: in-memory test of Deploy → Schedule demo → Seed, wiring checked against the written JSON, guard and idempotence. `contracts/foundry.toml` gets `fs_permissions` for `./script/config` (read) and `../deployments` (read-write).
- `py/src/gapguard/demo/`
  - `scenario` (load and validate, with the label)
  - `book` (seed plan, integer HF targets)
  - `bids` (F08 pool-arbitrage bids for 18-decimal tokens)
  - `predict` (uses aavemath and ref_cross through `replay/cross.py`)
  - `select` (the E3 rule)
  - `chain` (JSON-RPC reads, guards, events)
  - `runner` (step timeline, dry run and testnet)
  - `observe` (on-chain results into the prediction's shape) and `compare` (exact diff, stops on a mismatch)
  - `invariants` (I1–I5 and X1–X5 as read-only checks)
  - `gas` (per step and per wallet, the 3× budget, preflight)
  - `summary`, `verify`
  - The CLI gets a `gg demo` group: `params | select | predict | budget | fund | deploy | schedule | run | verify | reset`.
- `py/demo/scenarios/{2020-03-13,<selected>,2026-11-20}.json` and `selection.csv`. Each scenario file stands alone: label, anchors, resume prices, the stated depth curve, and sources with the manifest sha.
- `py/demo/runs/anvil/<scenario>/`: `prediction.json`, `observed.json`, `compare.json`, `gas.json` and `summary.md`, committed.
- `py/scripts/diag_f09_*.py`: read-only diagnostics, see §2.
- `deployments/robinhood-testnet.json` (owner, after the deploy) and `deployments/wallets.robinhood-testnet.json` (public addresses only). `deployments/anvil*.json` is gitignored.
- `cre/gapguard-workflow/config/demo.json` (modified: addresses, keeper and schedule list) and `config/shadow.json` (modified: shadow registry and bandReceiver). No change to CRE code.
- Docs: `docs/DEMO.md`, D-026 in `docs/DECISIONS.md`, `CLAUDE.md`, `docs/CONTEXT.md`, `contracts/README.md`, `cre/README.md` (runbook link).
- Untouched (E10): `py/data`, `py/params`, `py/results/f08`, `contracts/src`.

## 2. Diagnostics first (read-only; stop and record a deviation if a fact contradicts CONTEXT)
- **D1 `diag_f09_faucet_tokens.py`.** On 46630, read code, decimals (18), symbol and totalSupply of the TSLA and AMZN faucet tokens. On the local fork, find the balance slot, then try transfer, approve and transferFrom to fresh addresses. Any allowlist or compliance revert: stop.
- **D2 `diag_f09_forwarder.py`.** Confirm the MockKeystoneForwarder `report(...)` signature on the fork, and whether a report built from the simulator's hex reaches our receivers through it. Record the metadata (workflow owner and name) the simulator emits, for Q13.
- **D3 `diag_f09_gas.py`.** Read eth_gasPrice and ArbGasInfo `getPricesInWei` / L1 estimate, and run `eth_estimateGas` for a plain transfer to measure the L1 surcharge in L2 gas. E6 says the owner reads it; Claude Code may run it read-only.
- **D4.** Find the explorer base URL for 46630 from docs.robinhood.com and record it with its source.

## 3. Wallets and the book (E6)
One position per address. Every wallet is a throwaway, testnet-only keystore account (Q9).

| # | Keystore | Role |
|---|---|---|
| 1 | `gapguard-dev` | Deployer and owner of every contract. ReplayFeed pusher. Holds the faucet tokens and funds the other wallets with ETH and tokens. Fee recipient for market fees and cross dust. MockUSDC minter. |
| 2 | `gapguard-lender` | Supplies 100,000 MockUSDC. |
| 3–8 | `gapguard-b1` … `b6` | One borrower position each (table below). |
| 9 | `gapguard-tb` | Test borrower: 0.5 TSLA, no debt. Makes the risk-mode over-borrow attempt. |
| 10 | `gapguard-bid1` | Places the FROZEN bid and withdraws it. Places the TSLA demand bids and claims. |
| 11 | `gapguard-bid2` | Places the AMZN demand bids and claims. Is the fallback liquidator after crossEndsAt (Q16). |
| 12 | `gapguard-cre` | CRE writer. Raw key only in `cre/.env`; pays the forwarder transactions. |

Positions per scenario. Collateral is in token units (18 decimals). Debt is set from the target HF at the anchor, as exact integers computed with `aavemath.market_account_data` (CF 65 % / 73 %, USDC at 1e8):

| Wallet | Asset | Amount | HF |
|---|---|---|---|
| b1 | TSLA | 1.5 | 1.03 |
| b2 | TSLA | 1.0 | 1.10 |
| b3 | TSLA | 0.5 | 1.35 |
| b4 | AMZN | 1.5 | 1.05 |
| b5 | AMZN | 1.0 | 1.20 |
| b6 | AMZN | 0.5 | 1.60 |

- Every position holds a single collateral type, so lots never interact across assets (F07 note).
- **Totals per scenario:** TSLA 3.5 (with tb), AMZN 3.0. That is **1 faucet claim (5 TSLA, 5 AMZN)** for the whole demo with the reset step (Q8), or 3 claims without it. Positions are never scaled up and tokens are never invented. If the deployer holds less, `gg demo seed` stops.
- **ETH per wallet:** the Anvil gas per wallet × the testnet gas price × 3, plus the measured L1 surcharge. The deployer funds the other wallets (`Fund.s.sol`). Before every testnet step, `gg demo` checks each sender's balance against that step's estimate (Anvil gas × live gas price × L1 factor) and stops with a clear message if any wallet is short.

## 4. Deploy, schedule, seed
- **Deploy (`Deploy.s.sol run(string network)`):**
  - Guard: 31337 or 46630; network `robinhood-testnet` requires 46630.
  - Deploys MockUSDC, ReplayFeed ×2, BandRegistry, GapguardOracle, GapguardMarket, OpeningCross, CrossKeeper, and the shadow BandRegistry (7 Base c-tokens from `py/config/addresses.json`).
  - Wires: oracle → registry and feeds; market → oracle and venue; keeper → cross; registries and keeper → MockForwarder and selector 2032988798112970440. Listing parameters come from `config/market.json`.
  - Writes `deployments/<network>.json`: addresses, constructor args, initCodeHash and runtime codehash.
  - Idempotent: skips a contract whose address has code with the recorded codehash and whose initCodeHash is unchanged.
  - `gg demo deploy` adds the git commit, deploy block and transaction hashes from `contracts/broadcast`.
- **Schedule:**
  - `live` pushes the next 8 closures from `closures_upcoming.json` to the shadow registry only (Q7).
  - `demo` pushes one window to the demo registry: closureId `90000000 + n`, freeze T+5 min, checkpoints freeze/mid/late/resume at T+5/10/15/20, resume T+25, clearAt T+35 (settleBuffer 600), crossEndsAt T+45. Times must come after the last window.
  - It also writes the same closure into the workflow config's `schedule` list (the CRE checks `currentWindow` equals it).
- **Seed:** lender supply; positions from the seed plan; tb collateral.
  - Pre-check after seeding: on-chain `positionOf` and HF equal the plan **exactly**, else stop.
- **Reset:** borrowers repay, withdraw collateral and surplus; bidders and the liquidator return tokens to the deployer. Needed only between scenarios (Q8).

## 5. Scenarios (E3, E5)
- **Shared rules:**
  - Every file and summary carries "historical replay on testnet time; testnet values are not mainnet evidence".
  - Resume price `P_r = anchor · (1 + g)` with F08's integer rounding (`inputs.resume_prices`).
  - Demand: F08's pool-arbitrage bids (`depth.build_bids`, m = 1) from the stated curve, F08's `latest_pre_resume` for TSLAc / AMZNc (manifest `1dc48c30…`), re-centred at `P_r` for 18-decimal tokens (`Pool(curve, c = P_r/1e26, s = 1)`). Bids never exceed what that pool would pay (E2).
- **2020-03-13 (fallback band).**
  - Anchors are F08's primary snapshot prices (block 69,234,122, Q4).
  - Expected: b1, b2 and b4 become liquidatable; all 3 lots are floor-blocked, so no bid can reach the floor (`NO_DEMAND`) and the lots are returned.
  - After crossEndsAt, bid2 runs the fallback liquidation.
  - The summary must show: the over-borrow blocked, the cross selling nothing, the positions resolved, no bad debt, invariants holding, and "floor-blocked, as in F08 (D-025: 19 crosses in 7 closures); handled by O-12 option A, D-022 unchanged".
- **Selected closure (rule fixed before any run, computed by `gg demo select` with the same predictor as the dry run).**
  - Candidates: every closure in `py/data/gaps.csv` with g for both TSLA and AMZN, except 2020-03-13, 2024-08-02 and 2026-11-20. Uses the §3 book and F08 anchors.
  - It qualifies only if all of these hold:
    - (a) at least one lot;
    - (b) every cross with lots fills (mode ∈ FILLING) and sells its whole supply;
    - (c) at least one borrower gets surplus > 0;
    - (d) no position has HF < 1 after settlement.
  - Rank: assets with a filled cross (descending), then number of lots (descending), then closure date (latest first). Take the first.
  - The full ranking goes to `selection.csv`. If no closure qualifies: stop and report.
- **2026-11-20:**
  - Anchors and `P_r` are the real oracle pre-freeze answer and first reopen answer from `oracle_reopen.csv` (j +2.26 % / +1.28 %, Q3).
  - Expected: nothing liquidatable; the FROZEN bid and withdraw and the risk-mode block are still shown.

## 6. Runner timeline (`gg demo run --scenario <id> [--dry-run]`)
**Order:** predict → (reset) → anchor push → seed → seed pre-check → schedule demo.

| Time | Step |
|---|---|
| T+5, 10, 15, 20 | CRE band at each checkpoint (dry run: `run.sh local at <t>` delivered through the forked MockForwarder; testnet: `run.sh demo now --broadcast`). |
| After the first band | bid1 places a 10 USDC TSLA bid at the floor tick and withdraws it. tb tries `borrow(x)`, with x between the risk-mode capacity and the frozen-price capacity; it reverts with `HealthFactorBelowOne(hf)`. The revert is shown by eth_call and sent with a fixed gas limit for explorer evidence (Q10). |
| T+25 | `ReplayFeed.push(P_r)` for each asset. |
| T+26 | CRE keeper ENLIST. Check: on-chain lots equal the predicted lots, else stop. |
| T+27 to T+34 | Demand bids from the prediction (bid1 TSLA, bid2 AMZN). |
| T+35 | CRE CLEAR and settle. Then claims, `withdrawSurplus`, `sweepDust`. |
| T+45 | Fallback liquidation of any position with HF < 1 (bid2, maxRepay = max). |

- **Then:** summary, invariants, compare.
- **Dry run:**
  - Uses an Anvil fork of 46630 at 127.0.0.1 (`local-fixture.sh start`), anvil's unlocked dev accounts and time warps. No key and no external broadcast.
  - Guards: dry run requires 127.0.0.1 and an anvil client; testnet requires `--chain 46630`, a non-local RPC, chain id 46630 and a client that is not anvil.
- **Model ↔ chain (E4):** the prediction and the observation are compared field by field. Fields: the band (lo/hi/fallbackLo per checkpoint), floor, tickSize, reserve, mode, clearing price, sold, raised, per-bid fill/spent/refund, per-lot repay/seized/sold/proceeds/returned/surplus, fallback liquidation repay/seized/fee, bad debt. Any difference: the runner stops, writes `compare.json`, and I report it.

## 7. Tests first (baselines: forge 290, bun 230, py 830, spike 84)
- **forge:** `DeployScript.t.sol` covers wiring against the JSON for every setter, the chain guard (vm.chainId 1 / 8453 revert), idempotent rerun, the demo window range and order, and seed amounts.
- **py (offline, fixtures):**
  - scenario validation and labels;
  - seed plan HF exactness;
  - 18-decimal bids agree with F08 `build_bids` on scaled inputs;
  - predictor equals the F08 engine pieces (lots, clearing, settlement) on fixtures;
  - selection rule on a synthetic gap table;
  - compare finds every field;
  - guards (chain id, localhost, client);
  - gas budget and preflight stop;
  - a no-secret scan of committed demo files.
- **bun:** `demo.json` and `shadow.json` still pass config validation, with a test for the schedule list.
- All F05/F06 vectors stay byte-identical; `bun run sync --check` passes.

## 8. Commits (never pushed)
1. `docs(f09): plan`
2. `diag(f09)`: D1–D4
3. `test+feat(f09)`: params and configs
4. `test+feat(f09)`: Deploy, Schedule, Seed, Fund, Demo scripts
5. `test+feat(f09)`: demo book, bids, predict, select, plus the scenario files
6. `test+feat(f09)`: runner, observe, compare, invariants, gas
7. `data(f09)`: three Anvil dry runs
8. `docs(f09)`: DEMO.md, D-026, CLAUDE.md, CONTEXT, READMEs

**CHECKPOINT after step 7:** I stop and report the dry-run summaries, the model ↔ chain results, gas per step and per wallet, test counts, and the owner's ordered testnet command list. No testnet step until the owner replies. `/tmp/pr-f09.md` is written after the owner confirms.

**Owner testnet command list (draft, finalised at the checkpoint):**
1. Create the keystores: `cast wallet new ~/.foundry/keystores gapguard-<role>` for the 11 roles. Create the CRE wallet with `cast wallet new` and put its key in `cre/.env` only.
2. Claim the faucet (5 TSLA, 5 AMZN, test ETH) to `gapguard-dev`.
3. Read the gas price: `uv run python scripts/diag_f09_gas.py`.
4. `uv run gg demo budget --chain 46630`.
5. `uv run gg demo fund --chain 46630 --broadcast`.
6. `uv run gg demo deploy --chain 46630 --broadcast`.
7. `uv run gg demo verify --chain 46630`, then commit the deployments JSON and configs.
8. If E8 is kept: `git push` the branch (owner only).
9. `uv run gg demo run --scenario <id> --chain 46630`, three times, with reset in between.
10. Commit the transcripts into DEMO.md.
11. Later (E9): shadow `--broadcast`.

**Verification:** `forge test`, `uv run pytest`, `bun test` / `bun run typecheck` / `sync --check`, spike `uv run pytest`. Three `gg demo run --dry-run` runs with exact compare. `gg demo verify` against the Anvil deployment.

## 9. Questions (my recommendation first)
1. **O-12 is not written anywhere in the repo.** Recommendation: D-026 records it as "O-12 (floor-blocked crosses, D-025 outcome): option A, D-022 unchanged; the demo shows the floor-blocked path honestly". Please confirm the wording, or give the original text.
2. **The scenario fetch (E8) has no consumer.** Under the shipped params the CRE band uses only the on-chain ReplayFeed anchor; HIP-3 and the DEX are unused. Recommendation: no CRE code change; `gg demo` alone reads the scenario file. The push step stays in the runbook only so the DEMO.md source links resolve at a commit. The alternative, adding a scenario URL source to the workflow, is CRE logic that would never be used.
3. **2026-11-20 does not show a "signal path".** The shipped params return fallback/`use_signal_false` (D-023 Q4). Recommendation: keep the scenario, label it "fallback band under shipped params; signal path not exercised", and use the real oracle reopen (j +2.26 % / +1.28 %), not Yahoo g (+8.4 % / +5.4 %).
4. **Anchors for the historical scenarios:** F08 primary snapshot prices (block 69,234,122), as in F08.
5. **Demo depth curve:** F08's `latest_pre_resume` curves, m = 1, usd scaling.
6. **Selection rule** as in §5. OK?
7. **Live windows go only to the shadow registry** (the spec says both). Live windows in the demo registry would block later demo windows (append-only order) and could overlap a demo.
8. **Reuse the 6 borrower wallets** with a reset step between scenarios: 1 faucet claim instead of 3.
9. **Keys.** Twelve throwaway wallets: 11 keystores sharing one password file outside the repo (`ETH_PASSWORD` points to it, chmod 600, deleted after the demo), and a separate CRE wallet whose raw key lives only in `cre/.env`.
10. **Over-borrow evidence:** eth_call plus one reverted transaction with a fixed gas limit, so the explorer shows it.
11. **Auto mode blocks `forge script` and `cast send`.** The Anvil dry runs need both, against 127.0.0.1:8545 only. Please confirm I may run them (or add an allow rule scoped to the local RPC); otherwise I stop at the dry runs.
12. **Dry-run delivery** goes through the forked MockKeystoneForwarder `report()` (realistic gas for the CRE wallet). If D2 fails, fall back to F07's impersonated `onReport` plus a recorded overhead.
13. **Receiver identity on testnet.** The MockForwarder checks no signatures, so anyone can submit reports to our receivers. Recommendation: set `setWorkflowIdentity` if D2 shows stable simulator metadata; otherwise document it as a testnet-only limitation.
14. **`demo.json`** is committed with addresses; its `schedule` list is rewritten per run and committed with each transcript.
15. **Commit the dry-run outputs** (`py/demo/runs/anvil/`, small JSON and MD), not raw logs.
16. **Fallback liquidator = bid2.** No 13th wallet.
17. **The runner does claims, `withdrawSurplus` and `sweepDust`.** "Every lot settled" and X1–X3 need them.
18. **Gas preflight on testnet** uses live `eth_estimateGas` (it includes Arbitrum's L1 surcharge, which Anvil gas lacks) × gas price, with the 3× funding margin.

## 10. Owner answers and amendments (2026-12-15, before any build step)
- **Q1:** D-026 wording for O-12 is the owner's text: "O-12 (from D-025): the D-022 floor (first freeze band lo·(1 − maxBonus)) blocks the cross in tail crashes (F08: 19 crosses in 7 closures, incl. 2020-03-13, 2024-08-02, 2025-01-24); no pool-backed bid reaches it, lots wait for the normal path. F09 handles it by option A: D-022 unchanged, no contract change; the demo shows the floor-blocked path honestly. Candidate directions for later (undecided): floor from the stress band or fallbackLo, or rely on the reserve alone. Any change needs its own decision and a labelled re-run; the F08 headline is never rewritten." O-12 is also listed under Open in `docs/DECISIONS.md`.
- **Q2:** yes. No CRE code change; `gg demo` alone reads the scenario file; the push step stays only so DEMO.md source links resolve.
- **Q3:** yes. Keep 2026-11-20 with the real oracle reopen (j), labelled "fallback band under shipped params; signal path not exercised".
- **Q4, Q5:** yes. **Q6:** yes, with F1.
- **Q7:** yes, logged as a spec deviation.
- **Q8:** yes. **Q9:** yes. The password file sits outside the repo (chmod 600); the owner decides when to delete it.
- **Q10:** yes.
- **Q11:** Claude Code may run `forge script`, `cast send` and `gg demo run --dry-run` only against Anvil at 127.0.0.1. The owner approves each command. No permission rules are added or edited. Never 46630, never `--broadcast` to a remote RPC.
- **Q12:** yes. **Q13:** set `setWorkflowIdentity` if D2 shows stable metadata. Otherwise DEMO.md and D-026 record "testnet-only: MockForwarder checks no signatures, anyone can submit reports".
- **Q14–Q18:** yes.
- **F1:** the selected scenario is chosen to show the clearing path, not as evidence. DEMO.md and its summary say so, give the rule and `selection.csv`, and point to F08 (D-025) as the evidence.
- **F2:** no expected outcome is hard-coded. Every "expected" line comes from the predictor's output for that scenario. For 2020-03-13, the AMZN floor margin (about 6 bps) is printed with the integer values.
- **F3:** D4 explorer: https://explorer.testnet.chain.robinhood.com (docs.robinhood.com/chain/connecting); verify it and record it with its source.
- **F4:** the deployer holds 0.02 ETH. At the checkpoint, report the per-wallet budget from live `eth_estimateGas` at the live gas price (L1 surcharge included) with the 3× margin, and whether 0.02 ETH covers it.
- **F5:** keep the no-secret scan in the tests. Gitignore the password-file path pattern and `cre/.env`. Check `git status` for untracked secrets before every commit.
