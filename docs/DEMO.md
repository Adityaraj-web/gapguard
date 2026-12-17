# Gapguard demo on Robinhood Chain testnet (F09)

**historical replay on testnet time; testnet values are not mainnet evidence**

F09 deploys F04–F07 to Robinhood Chain testnet (chain 46630) and replays three weekends on testnet time. Each run is
predicted first with the F08 code (`gg demo predict`) and the chain must match the prediction exactly in integer units
(E4); any difference stops the run. Plan: `docs/specs/F09-plan.md`; decisions: D-026.

Explorer: https://explorer.testnet.chain.robinhood.com (source: docs.robinhood.com/chain/connecting, Block Explorer
row, read 2026-12-15; Blockscout v10.2.6, about 10 blocks behind the head, `py/scripts/diag_f09_explorer.py`).

## What one demo weekend shows
One closure compressed into about 45 minutes (`py/src/gapguard/demo/wconfig.py`):

| Time from schedule | Step |
|---|---|
| +5 min (freeze) | CRE band at the freeze checkpoint. bid1 places a 10 USDC TSLA bid at the floor and withdraws it (allowed until `resumeAt`). tb tries to borrow between the risk-mode capacity and the frozen-price capacity: it reverts with `HealthFactorBelowOne(hf)` (shown by `eth_call`, and sent once as explorer evidence, Q10, with gas limit = (execution + live L1 gas) × 1.3). |
| +10, +15, +20 min | CRE bands at the mid, late and resume checkpoints. |
| +25 min (resume) | `ReplayFeed` pushes the scenario's resume prices. |
| +26 min | CRE keeper ENLIST: every position under HF 1, in lowercase-address order. Lots are checked against the prediction. |
| +27 min | Demand bids: F08 pool-arbitrage bids from the stated depth curve, re-centred at the resume price (E2). |
| +36 min | CRE CLEAR and settle; claims, surplus withdrawals, dust sweep. |
| +46 min | Fallback liquidation (bid2) of anything still under HF 1 after `crossEndsAt`. |

Then: observe → exact compare → invariants (F05 I1–I5, F06 X1–X5, read-only) → gas → `summary.md`.

## Scenarios (E3)
| Scenario | Why | What happens (from the predictor) |
|---|---|---|
| `2020-03-13` | the tail crash F08 counts among the floor-blocked crosses (D-025: 19 crosses in 7 closures) | TSLA reopens −362.03 bps and AMZN −5.76 bps of the anchor below the floor (AMZN resume − floor = −14565153 in 8-decimal units). Both crosses sell nothing (NO_DEMAND); 3 lots return; bid2 liquidates b1, b2, b4 by the normal path after `crossEndsAt`; bad debt 0. This is O-12, handled by option A: D-022 unchanged (D-026). |
| `2025-04-04` | the selected closure: **it shows the clearing path, it is not evidence** (F1) | Both crosses clear PRO_RATA (TSLA at 32732428360, AMZN at 23965778658), all supply sold; surplus 16.889011 and 13.061600 USDC to b1 and b4. |
| `2026-11-20` | a recent real weekend, real oracle reopen j (TSLA +2.2626 %, AMZN +1.2815 %) | Fallback band under shipped params; the signal path is not exercised (Q3). Nothing liquidatable; the frozen bid and the risk-mode block still run. |

**Selection rule (fixed before any run, `py/src/gapguard/demo/select.py`):** candidates are every closure with g for
TSLA and AMZN except 2020-03-13, 2024-08-02 and 2026-11-20, replayed with the demo book and F08 anchors. A closure
qualifies if it has at least one lot, every cross with lots fills and sells its whole supply, at least one borrower
gets surplus > 0, and nothing is under HF 1 after settlement. Rank: assets with a filled cross, then lots, then date
(latest first). 40 of 650 qualify; the full ranking is `py/demo/scenarios/selection.csv`. For evidence, read F08
(`py/results/f08/REPORT.md`, D-025), not this demo.

Scenario files (`py/demo/scenarios/*.json`) carry the label, anchors, resume prices, depth curve and sources with the
F08 manifest sha `1dc48c30…`. No file under `py/data`, `py/params` or `py/results/f08` is changed (E10).

## Book (E6)
One position per address, 18-decimal faucet tokens. One faucet claim (5 TSLA, 5 AMZN) covers all three scenarios
because each run resets the book first (Q8).

| Wallet | Role |
|---|---|
| deployer (`gapguard-dev`, the existing dev wallet) | owns every contract, pushes ReplayFeed prices, holds the faucet tokens, funds the others, fee and dust recipient |
| lender | supplies 100,000 MockUSDC |
| b1, b2, b3 | TSLA 1.5 / 1.0 / 0.5 at HF 1.03 / 1.10 / 1.35 |
| b4, b5, b6 | AMZN 1.5 / 1.0 / 0.5 at HF 1.05 / 1.20 / 1.60 |
| tb | 0.5 TSLA, no debt; the risk-mode over-borrow attempt |
| bid1, bid2 | bidders; bid2 is the fallback liquidator |
| cre | the CRE writer; key only in `cre/.env` |

## Anvil dry runs (2026-12-15)
Clean Anvil fork of 46630 at 127.0.0.1, no key, no remote broadcast. Fork tip = the live 46630 `eth_gasPrice`
(10,000,000 wei, read-only), so the fork charges about the testnet price. Deploy: 26 transactions, 19,518,367 gas;
`gg demo verify`: 30/30. Outputs: `py/demo/runs/anvil/<scenario>/` (prediction, observed, compare, invariants, gas,
txs, window, summary).

| Scenario | Model ↔ chain | Invariants |
|---|---|---|
| 2020-03-13 | EXACT over 152 fields | 14/14 |
| 2025-04-04 | EXACT over 136 fields | 20/20 |
| 2026-11-20 | EXACT over 80 fields | 21/21 |

## Gas and funding (F4)
Robinhood Chain testnet is an Arbitrum Orbit chain: every transaction pays **L2 execution gas plus L1 (Sepolia) posting
gas**, and the L1 price per calldata byte moves (CONTEXT, F09 L1 bullet). It was 0 for most of 2026-12-15/16, then
non-zero for about 1.9 h (blocks 165,799,004–165,809,909), peaking at 85.69 gwei/byte. Anvil gas is execution only.

**Budget** (`gg demo budget --live`, read-only on 46630): per transaction of the dry runs (248: deploy, fund, three
scenarios with resets), its Anvil execution gas + the live L1 gas of the same calldata
(`py/demo/runs/anvil/calldata.json`; NodeInterface `gasEstimateL1Component` by `eth_call`), × the live gas price × 3,
summed per wallet. The deployer funds everyone, so it must hold the sum. Output: `py/demo/runs/testnet/budget.json`.
The offline `gg demo budget` (Anvil gas only) keeps writing `py/demo/runs/anvil/budget.json`.

| Priced at block | L1 price | Σ gas (exec + L1) | Need (× 3) | Real cost (× 1) |
|---|---|---|---|---|
| 165,819,243 (latest, 2026-12-16) | 0 | 47,394,456 | **0.00142 ETH** | 0.00047 ETH |
| 165,803,303 (owner's run) | 47.70 gwei/byte | 583,364,850 | **0.01750 ETH** | 0.00583 ETH |
| 165,799,750 (spike peak) | 85.69 gwei/byte | 1,010,224,246 | **0.03031 ETH** | 0.01010 ETH |

Gas price 0.01 gwei, `eth_maxPriorityFeePerGas` 0 throughout. The deployer holds 0.03 ETH (owner, 2026-12-16): enough
at any price seen except the 3× margin at the peak (short 0.0003 ETH). Calldata on testnet differs from the dry run
only in addresses and values, not in size.

**Preflight** (before every testnet send, E6/Q18): every sender must pass the node's upfront check,
balance ≥ gas limit × maxFeePerGas (+ value), per transaction. maxFeePerGas = 2 × the latest base fee + tip
(`eth_maxPriorityFeePerGas`, 0 on 46630), read live, for every sender of ours: forge and cast by alloy's default
estimator, the CRE CLI by go-ethereum's bind (v1.17.4 `base.go` `createDynamicTx`, `basefeeWiggleMultiplier = 2`).
The gas limit is where they differ:
- **forge**: its estimate × 1.3. Need = the sender's largest step, Σ (execution + live L1 gas) × 1.3 × maxFee.
- **cast** (over-borrow): the limit we pass, (execution + live L1) × 1.3. Need = that limit × maxFee.
- **CRE**: the CRE simulator (`chainlink` `core/capabilities/fakes/evm_chain.go` `WriteReport`, at the commit CRE
  CLI v1.42.0 pins) passes only the workflow config's `gasLimit` for the report's kind, **10,000,000**, read from the
  `config/demo.json` the runner wrote. Need = the largest point of the run's remaining CRE writes, each needing
  10M × maxFee on top of what the earlier ones spent (exec + live L1 gas × gas price): about 10M × maxFee + the run's
  other writes. At 0.01 gwei: **2.11e14 wei** before 2026-11-20 (2.36e14 for 2020-03-13, 2.33e14 for 2025-04-04).
  The runner checks it at the start of every run, before the reset, and again before each CRE step.

Otherwise the run stops before anything is sent. Until 2026-12-17 the preflight asked every sender for its largest
step × gas price × 2.6, which is forge's rule; for the CRE wallet that was 2.57e13 wei, 8× too little (deviation 6).

`budget --live` reports these needs (`preflight_need_wei_per_wallet`, `cre_floor_wei_per_run`, `max_fee_wei`) and the
fund targets (`fund_target_wei_per_wallet`): the 3× budget, at least the preflight need; for the CRE wallet the 3×
budget + one write's upfront (10M × maxFee = 2e14 wei at 0.01 gwei), i.e. its floor plus margin. `gg demo fund` tops up
to those targets.

**Per-transaction cap:** 32,000,000 gas limits L2 execution only (CONTEXT). The largest execution is 4,885,513
(OpeningCross). Its gas limit with L1 is far above 32M while the L1 price is up (eth_estimateGas 121,393,624 at the
peak), and that is allowed.

**Practical rule:** run `gg demo budget --live` right before each testnet session. If the L1 price is up, waiting for
it to return to 0 costs about 12× less.

**Gas limits we set ourselves** (all others are estimated by forge, cast or the RPC, which include L1):
| Where | Before | Now |
|---|---|---|
| Over-borrow evidence (`cast send --gas-limit`, testnet; `eth_sendTransaction`, dry) | 400,000 fixed | (execution + live L1 gas) × 1.3. Execution = the largest committed Anvil run (135,615): it reverts, so it cannot be estimated. L1 = NodeInterface, read just before the send. Dry run: L1 = 0 (the fork has no NodeInterface). |
| CRE band report (`config/demo.json`, `config/shadow.json`) | 5,000,000 | 10,000,000, the CRE per-transaction maximum. At the peak, demo band 5,498,118 and shadow band (7 assets) ≈ 7,628,390. The CRE wallet must hold 10M × maxFee (2e14 wei at 0.01 gwei) for each write, however little it uses (preflight). |
| CRE ENLIST / CLEAR | 10,000,000 | unchanged. Demo-sized reports are ≤ 5M at the peak. ENLIST with ≥ 16 users (≈ 10.2M; 20 users ≈ 12.3M) and worst-case CLEAR (≈ 13.3M) **can exceed 10M at the peak** (`cre/README.md`). |
| Dry-run CRE delivery (`Exec.deliver`) | 12,000,000 | unchanged: Anvil only, no L1. |

## Owner runbook (testnet)
**Every command below runs in the owner's own terminal, not through Claude Code (D-019).** Claude Code never holds a
key, never broadcasts, and never runs these.

Run `gg demo budget --live` before each testnet session; if the L1 price per byte is not 0, prefer waiting until it
returns to 0 (spikes lasted about 2 h in the 24 h sample).

From the repo root unless noted. `set -a && . ./.env && set +a` first in each new shell (it sets
`RH_TESTNET_RPC_URL`; never print it).

1. **Import the dev wallet** (it already holds test ETH, 0.03 ETH on 2026-12-16, and the faucet tokens):
   `cast wallet import gapguard-dev --interactive` with the existing dev wallet's key, then
   `cast wallet address --account gapguard-dev` must print `0x450ca57667615ea704d0dC1e0A297C43d79F60be`.
2. **Create the other 10 keystores**, with the same password as `gapguard-dev`:
   `cast wallet new ~/.foundry/keystores gapguard-<role>` for lender, b1, b2, b3, b4, b5, b6, tb, bid1, bid2.
3. **Password file** outside the repo: write the keystore password to it, `chmod 600 <file>`,
   then export `ETH_PASSWORD` set to that file's path. The owner decides when to delete it (Q9).
4. **CRE wallet:** `cast wallet new` (no keystore); put its key (64 hex characters without `0x`) as
   `CRE_ETH_PRIVATE_KEY` in `cre/.env` only, with `RH_TESTNET_RPC_URL`. Never commit it.
5. **CRE login:** `~/.cre/bin/cre whoami` must show the logged-in account; if not, `~/.cre/bin/cre login`. Do this
   before the first CRE broadcast (step 11).
6. `cd py && uv run gg demo wallets --cre-address <CRE address> --expect-deployer 0x450ca57667615ea704d0dC1e0A297C43d79F60be`
   writes `deployments/wallets.robinhood-testnet.json` (public addresses only).
7. `uv run gg demo budget --live` (read-only): check `ok: true`. It reads every wallet's balance at the gas price's
   block (`have_wei_per_wallet`); `deployer_needs_wei` = the top-ups Fund will send + the deployer's own budget.
7a. **Once, before the first testnet deploy:** the Anvil dry runs (fork of 46630, chain id 46630) wrote their forge
   files into the folders the testnet uses. Every sender in them is a dry-run wallet and every cached RPC is
   `http://127.0.0.1:8545`. `gg demo` on `--chain 46630` refuses to start while they are there. Move them aside
   (dry runs now write to `contracts/broadcast-dry/` and `contracts/cache-dry/`, both gitignored); from the repo root:
   ```
   for s in Demo Deploy Fund Schedule Seed; do
     mkdir -p contracts/broadcast-dry/$s.s.sol contracts/cache-dry/$s.s.sol
     mv contracts/broadcast/$s.s.sol/46630 contracts/broadcast-dry/$s.s.sol/
     mv contracts/cache/$s.s.sol/46630 contracts/cache-dry/$s.s.sol/
   done
   ```
8. `uv run gg demo deploy --chain 46630` (it first checks `eth_chainId` = 46630 at `RH_TESTNET_RPC_URL`; every forge and
   cast call gets `--rpc-url` and `--chain 46630` explicitly): deploys and wires everything, pushes the next 8 live closures to the shadow
   registry only (Q7), writes `deployments/robinhood-testnet.json` and points `config/shadow.json` at the shadow
   registry (E9).
9. `uv run gg demo fund --chain 46630`: tops every wallet up to its fund target from the deployer (the 3× budget; the
   CRE wallet also one write's upfront, 10M × maxFee). Run it again whenever `budget --live` shows a top-up.
10. `uv run gg demo verify --chain 46630`: every line PASS. Then `git status` (no secret files), and commit
    `deployments/` and `cre/gapguard-workflow/config/shadow.json`.
11. `uv run gg demo run --chain 46630 --scenario 2020-03-13`, then `--scenario 2025-04-04`, then
    `--scenario 2026-11-20`. Each takes about 50 minutes of wall time, resets the book first, drives the CRE with
    `cre/scripts/run.sh demo now --broadcast`, and writes `py/demo/runs/testnet/<scenario>/`. A model ↔ chain
    difference or a short wallet stops the run. Commit each run directory and `config/demo.json` after it.
    **After a stop**, fix the cause and rerun the same command: the run waits until the last scheduled window's
    `crossEndsAt` if it is still current, resets the book from whatever state the stop left, and schedules a new
    window after it (the stopped one stays unused in the registry).
12. Later (E9): shadow `--broadcast` runs during a real freeze (`cre/README.md`).

## Testnet-only limitations
- **Anyone can submit reports (Q13).** The MockKeystoneForwarder checks no signatures: `report()` and `route()` are
  open to any sender, and the workflow identity in the metadata can be forged through `route()` (F09 D2). On testnet
  anyone can therefore write bands or keeper reports to our receivers. `setWorkflowIdentity` would add no protection
  here, so it is not set. A production deployment uses the KeystoneForwarder with DON signatures.
- **Receipt status proves nothing for CRE writes.** The forwarder swallows receiver reverts, so the runner requires
  `ReportAccepted` for the exact report bytes (keccak) in the forwarder transaction's receipt, dry and testnet.
- **CRE CLI and mining (verified how far, 2026-12-16).** The CRE CLI v1.42.0 binary links go-ethereum's
  `bind.WaitMined` and its write reply carries `TX_STATUS_REVERTED` (`strings ~/.cre/bin/cre`; SDK
  `client_pb.d.ts` TxStatus). That suggests `--broadcast` waits for mining; it was **not** observed, because Claude
  Code never broadcasts. The runner does not rely on it: it takes the hash from the workflow's write log (`tx 0x…`),
  or else finds the receiver's `ReportAccepted` for that report in 10-block `eth_getLogs` windows, polls the receipt,
  and requires status 1 plus `ReportAccepted`. The first testnet run will show which path is used; record it here.

## How the runner keeps the chain honest
- Every transaction is accounted by hash (forge's broadcast file, our own sends, the CRE forwarder transaction); each
  receipt is polled until it exists and must be status 1, except the over-borrow evidence, which must be status 0 with
  `HealthFactorBelowOne` confirmed by `eth_call` at the block before.
- Guards (E7): dry runs only at `http://127.0.0.1` against an Anvil client; testnet only with `--chain 46630`, a
  non-local RPC, chain id 46630 and a client that is not Anvil; every other chain is refused. The RPC URL is never
  printed or written. A secret scan runs in the tests over the committable F09 files.

## Deviations (from `docs/specs/F09.md`; recorded in D-026)
1. Live windows go to the shadow registry only, not to the demo registry (Q7): the demo registry's windows are
   append-only and live windows would block later demo windows.
2. The CRE workflow reads nothing from the scenario files (Q2): under the shipped params the band uses only the
   on-chain ReplayFeed anchor. Only `gg demo` reads them.
3. 2026-11-20 shows the fallback band; the signal path is not exercised under the shipped params (Q3, D-023 Q4).
4. `GapguardMarket` and `OpeningCross` creation gas is derived, not estimated live (see Gas).
5. Dry-run harness fixes found by the dry runs, all before any testnet step: the fork tip is the live gas price
   (Anvil's default 1 gwei tip was 100× testnet), sends poll for receipts, `bytes32` arguments accept `0x` strings.
   Testnet-path fixes before any testnet step: hash accounting, CRE receipt and `ReportAccepted` check, the over-borrow
   transaction actually sent, the E6 preflight wired in, `shadow.json` wiring, the `gapguard-dev` keystore name.
6. **Testnet stop: run 2026-11-20, window 90000003 abandoned (2026-12-17).** The first CRE band write was refused by
   the node before it was mined: "insufficient funds for gas * price + value: address `<cre>` have 199888420000000
   want 200000000000000". Reset, both anchors, seed and schedule-demo had gone through (57 transactions, blocks
   166,013,744–166,014,529, all status 1, fees 48,097,474,809,747 wei ≈ 0.000048 ETH, from forge's broadcast
   receipts); no band, ENLIST or CLEAR was sent, so window 90000003 (freeze 1797506834, crossEndsAt 1797509234) has no
   band and no cross and stays unused.
   - Cause: the CRE simulator sets gasLimit = the config's 10,000,000 and maxFeePerGas = 2 × base fee, so the node
     wants 10M × 2 × 0.01 gwei = 2e14 wei upfront per write. The preflight, budget and fund used estimated gas × price
     × 2.6 (2.57e13 wei for the CRE wallet). The CRE wallet's 3× budget (2.81e14) covered one run's floor, but runs
     2020-03-13 and 2025-04-04 had spent it down to 1.9989e14.
   - Fix: the preflight checks gas limit × live maxFee per sender (CRE: the written config's gasLimit plus the run's
     remaining writes, also at the start of each run, before the reset); `budget --live` and `fund` carry the CRE
     floor and top the CRE wallet up to its 3× budget + one write's upfront (target 4.81e14 wei at 0.01 gwei). A rerun
     waits out a still-current window, resets from the half-seeded state (`Demo.reset`: no lots were opened) and
     schedules a new window after 90000003.
   - Cost: the 0.000048 ETH above, plus about the same again when the rerun repeats reset, anchors, seed and
     schedule. Nothing else changed on chain.

## Testnet runs
Not yet run. The owner adds each run's summary link and explorer transactions here after step 11.
