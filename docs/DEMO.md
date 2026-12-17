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
  and requires status 1 plus `ReportAccepted`. On testnet all 21 CRE writes of the three runs
  were found and are status 1 with `ReportAccepted`; the runner does not record which of the two paths found each
  hash, so CLI waiting remains unobserved.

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

## Testnet runs (owner, 2026-12-16/17)
**historical replay on testnet time; testnet values are not mainnet evidence**

Every transaction below was sent by the owner from the owner's terminal (D-019); Claude Code read the committed
receipts offline. Each run's full transaction list (every hash, linked) is in its `summary.md`. Fees: forge's
transactions from their broadcast receipts (all 294 at an effective price of 10,000,001 wei = 0.01 gwei base fee +
1 wei tip); the CRE and cast transactions, whose receipts the runner does not keep, as gasUsed × 0.01 gwei (CRE tip 0).

### Deploy and live schedule (commit `4d11181`)
26 transactions from the deployer, blocks 165,829,361–165,829,571, all status 1: 25 for Deploy (19,060,148 gas) and
one `Schedule live` call that pushed the next 8 closures to the shadow registry (458,219 gas). Fees
195,183,689,518,367 wei ≈ 0.000195 ETH. First and last: [0xb739c7aaf8…](https://explorer.testnet.chain.robinhood.com/tx/0xb739c7aaf8c01f58d53262fc1c5c283a7b84e7db223290b63c542d76dd4e1492),
[0xae2eea6901…](https://explorer.testnet.chain.robinhood.com/tx/0xae2eea6901866b13a7fec2bd16f01d545de91952004b7939c39e6e665315f909) (schedule live).
Addresses: `deployments/robinhood-testnet.json` and `docs/CONTEXT.md`; `gg demo verify --chain 46630` (code hashes,
wiring, forwarders, listings, the 7 shadow assets): all 30 checks PASS (owner's run; the output is not committed).
Transactions: `py/demo/runs/testnet/deploy/`.

### Fund (commit `36f2a8c`, `py/demo/runs/testnet/fund/`)
11 transfers from the deployer, blocks 165,830,884–165,830,919, all status 1: 729,747,900,000,000 wei sent (each
wallet's 3× budget at the L1 price of 0), fees 2,310,000,231,000 wei.

| wallet | wei sent | transaction |
|---|---|---|
| lender | 10,016,400,000,000 | [0xaa49ab2c3c…](https://explorer.testnet.chain.robinhood.com/tx/0xaa49ab2c3c07f971235aa54bbbc5eca4ef63ba3c308b212c12d537f050c2c086) |
| b1 | 46,601,130,000,000 | [0xf7d3a14f10…](https://explorer.testnet.chain.robinhood.com/tx/0xf7d3a14f108753ed11cf0cb5a57580dd9ec27fd037af0dee379c9aa650928749) |
| b2 | 42,596,970,000,000 | [0x9b9eff5d47…](https://explorer.testnet.chain.robinhood.com/tx/0x9b9eff5d47cccba9e7d86f705d7fd8d053ee27dda8d292c423093386b293274c) |
| b3 | 46,702,860,000,000 | [0x5b07e2b2ff…](https://explorer.testnet.chain.robinhood.com/tx/0x5b07e2b2ffd12d55c8e125cad6c80aaa91c5e0c2356bd13b5dbe71dacc187c47) |
| b4 | 43,426,920,000,000 | [0xb290baac05…](https://explorer.testnet.chain.robinhood.com/tx/0xb290baac056df1ff9aa037dac997dd10e31599d3780e763cc2db4fadd5f0bd46) |
| b5 | 46,702,860,000,000 | [0x639b5fda79…](https://explorer.testnet.chain.robinhood.com/tx/0x639b5fda798a8627a43a1cd319c6fbcc1cb298e4b3ca6db1cd265db9e8264ef6) |
| b6 | 46,126,860,000,000 | [0x17ed219666…](https://explorer.testnet.chain.robinhood.com/tx/0x17ed21966661045e7c211e8565e6f5254f3e541ee7d3aa7fb0d1dbc7146d9c08) |
| tb | 34,657,380,000,000 | [0x38931c38f5…](https://explorer.testnet.chain.robinhood.com/tx/0x38931c38f5938649ac0eb0fc665d36cbfc21adccb7495a5b4a0bac7ab42e7146) |
| bid1 | 82,235,370,000,000 | [0xaed15f1289…](https://explorer.testnet.chain.robinhood.com/tx/0xaed15f12896fa136ac73396c6a1d2801af6eb2719038ed4bc5aef39f02bb07cc) |
| bid2 | 50,012,940,000,000 | [0x688c0a4c81…](https://explorer.testnet.chain.robinhood.com/tx/0x688c0a4c8107ca70f11850b59f66c82d04310070e6bd31dd5da87bd3f8f04571) |
| cre | 280,668,210,000,000 | [0x44284c64d7…](https://explorer.testnet.chain.robinhood.com/tx/0x44284c64d7e392888beaccdac61bade337aa9a82774fe8b2bd84796abc2a1d87) |

**Top-up before the 2026-11-20 rerun (Deviation 6).** A second `gg demo fund` (11 transfers, blocks
166,049,700–166,049,740, all status 1, from `contracts/broadcast/Fund.s.sol/46630/run-1797514655505.json`; not in
`py/demo/runs/testnet/fund/`) sent 422,006,444,122,664 wei, including 280,779,790,000,000 to the CRE wallet
([0x86bfc46e02…](https://explorer.testnet.chain.robinhood.com/tx/0x86bfc46e02f239a10239c1afe149e33641db7fe3131096ff1e30390b2b3fa32e)); fees 2,310,000,231,000 wei.

### Run 2020-03-13 (commit `c23c873`): floor-blocked
Window 90000001 (freeze 1797497813, crossEndsAt 1797500213); 59 transactions, blocks 165,973,157–165,988,716, 58 status
1 and the expected status-0 over-borrow. **Model ↔ chain: EXACT over 152 fields. Invariants 14/14.** Both crosses
NO_DEMAND (3 lots returned: b1, b2 TSLA; b4 AMZN); after `crossEndsAt` bid2 liquidated b1, b2, b4 by the normal path;
bad debt 0. Fees 95,819,755,295,047 wei ≈ 0.000096 ETH (9,581,975 gas).
Summary: [`py/demo/runs/testnet/2020-03-13/summary.md`](../py/demo/runs/testnet/2020-03-13/summary.md).

| step | transactions | block |
|---|---|---|
| schedule demo window | [0xd4cf581e8f…](https://explorer.testnet.chain.robinhood.com/tx/0xd4cf581e8f7ad00b772d6bb6fc6b6c189d8101cd6598aa772b7a0c3f2488d0b6) | 165,974,255 |
| CRE band (freeze) | [0xa4987f89ec…](https://explorer.testnet.chain.robinhood.com/tx/0xa4987f89ec541f00b890ca322e2d966eaaa43d6472bc6618efe0cd5319d6ac36) | 165,975,921 |
| FROZEN bid at the floor (first of 4) | [0x05fc33c9cc…](https://explorer.testnet.chain.robinhood.com/tx/0x05fc33c9ccc8337b9629737c61774ba48fc8de0be4e387d599050282204862fe) | 165,976,022 |
| tb over-borrow, `HealthFactorBelowOne` | [0xbc44c22903…](https://explorer.testnet.chain.robinhood.com/tx/0xbc44c22903d7b68fc2c89452e9a1b67c92f5b271932853b44cab51a4293b87d6) (status 0, expected) | 165,976,091 |
| resume prices pushed | [0x9c1522af58…](https://explorer.testnet.chain.robinhood.com/tx/0x9c1522af58af94cdc98382b3ef466f99cb0299fabb91d39c60948c813177e443), [0x9d981d67b1…](https://explorer.testnet.chain.robinhood.com/tx/0x9d981d67b1a30115f5889e3bf7819b0549f9c47740ed4875107038cb2d0beb8d) | 165,982,400 |
| CRE ENLIST | [0x49b7257c73…](https://explorer.testnet.chain.robinhood.com/tx/0x49b7257c73dcc9d4c10b06728c48a049b6877cb0dc598103cc131e5d926958a0), [0xc76b322769…](https://explorer.testnet.chain.robinhood.com/tx/0xc76b3227695b41d2d3d55b4846830403eeb3aa933dedf9d84ad7afe303b0acee) | 165,982,621 |
| CRE CLEAR + settle | [0xa185c427c3…](https://explorer.testnet.chain.robinhood.com/tx/0xa185c427c344222f0e9bc51d490254837089abf9156e630c160dae554a33d852), [0x55fad0958d…](https://explorer.testnet.chain.robinhood.com/tx/0x55fad0958d54f3370ad912b6249d6a3bba60b16ee5205891b07324f8dca38075) | 165,985,716 |
| fallback liquidation by bid2 (approve, liquidate, return) | [0xd73ef03702…](https://explorer.testnet.chain.robinhood.com/tx/0xd73ef0370259f2af4695cc4fd79786b5ce917c2d4d496441b740809e9c760a7e), [0x05ff8c7a1a…](https://explorer.testnet.chain.robinhood.com/tx/0x05ff8c7a1a6df6067921e4a9d5c644795aad8ce02e668d6a6e7a22c9cb756e7d), [0x65891e9a3d…](https://explorer.testnet.chain.robinhood.com/tx/0x65891e9a3dc68261538d636ea4b11416265f4dfb8a197e59ef7e91e3ca5b3bc4), [0x603feb0ec2…](https://explorer.testnet.chain.robinhood.com/tx/0x603feb0ec284b6776065ba9282ddc7521abef53d05132514cc3e26388f112bb1), [0x9b537457a5…](https://explorer.testnet.chain.robinhood.com/tx/0x9b537457a5c6d7b86a431d741401e862b0bbe65befc3dcb437fd464bcde34a68), [0x50b3183827…](https://explorer.testnet.chain.robinhood.com/tx/0x50b31838275a9d1df8df85732e29b1c1c719fd59cad365480366d09b57c69492), [0x4a447f92ae…](https://explorer.testnet.chain.robinhood.com/tx/0x4a447f92aec8a55d7fd64a4bd39244a170156348550e8fb73c4ad846c30cf93c), [0x285f883d5e…](https://explorer.testnet.chain.robinhood.com/tx/0x285f883d5e32ed01fc4d082e98a0e150da9cff38a8abcc6c7b5716033f8f0bfb), [0xc1e5bf9a61…](https://explorer.testnet.chain.robinhood.com/tx/0xc1e5bf9a61d6fd1e52be14a6e05205f1aab765fde802f7f8014f399a36d3c2cf) | 165,988,545 |

### Run 2025-04-04 (commit `aa9f99c`): the clearing path
Chosen by the selection rule above to show the clearing path, **not as evidence** (F1; evidence is F08, D-025).
Window 90000002 (freeze 1797503471, crossEndsAt 1797505871); 82 transactions, blocks 165,999,224–166,010,404, 81
status 1 and the expected status-0 over-borrow. **Model ↔ chain: EXACT over 136 fields. Invariants 20/20.** Both
crosses PRO_RATA, all supply sold (TSLA at 32732428360, AMZN at 23965778658); surplus 16.889011 USDC to b1 and
13.061600 USDC to b4, withdrawn; bad debt 0. Fees 109,078,876,852,146 wei ≈ 0.000109 ETH (10,907,887 gas).
Summary: [`py/demo/runs/testnet/2025-04-04/summary.md`](../py/demo/runs/testnet/2025-04-04/summary.md).

| step | transactions | block |
|---|---|---|
| schedule demo window | [0x516231c621…](https://explorer.testnet.chain.robinhood.com/tx/0x516231c621ed2135889415ca8dc8a563e14dc6ac376800b25b3ea5083e1ebc10) | 166,000,189 |
| CRE band (freeze) | [0x277efc12a2…](https://explorer.testnet.chain.robinhood.com/tx/0x277efc12a265facfed4049bcefc1bfa7d273fad20a4759692cf199901d294dd8) | 166,001,278 |
| FROZEN bid at the floor (first of 4) | [0x74e60f65dc…](https://explorer.testnet.chain.robinhood.com/tx/0x74e60f65dc2990219a3835bab332cc871ea3fb97833766f6e11e2349abb7c988) | 166,001,377 |
| tb over-borrow, `HealthFactorBelowOne` | [0xfe6b18f3f0…](https://explorer.testnet.chain.robinhood.com/tx/0xfe6b18f3f0e6bafdcbf3a58021751ba10a4369a3859a131c7a2af777b67364cf) (status 0, expected) | 166,001,423 |
| resume prices pushed | [0xaebc9cf0c6…](https://explorer.testnet.chain.robinhood.com/tx/0xaebc9cf0c610f0040e5873c412080665665c83de538b75b14d9d446e016267e1), [0xe075ea500f…](https://explorer.testnet.chain.robinhood.com/tx/0xe075ea500f27e3b16517f23483a11308f14e397f977b3086acf4d74b4b012d98) | 166,006,740 |
| CRE ENLIST | [0x00f6e95bc6…](https://explorer.testnet.chain.robinhood.com/tx/0x00f6e95bc65453281c649cfdeeb99dda5738ef4976174b9725c57252d43799fb), [0x91afa10d46…](https://explorer.testnet.chain.robinhood.com/tx/0x91afa10d4638dd18a0c2032287ab537eb5658cea25f2f00a68fc9a5243133290) | 166,007,015 |
| demand bids (first per asset) | [0xa02fe92147…](https://explorer.testnet.chain.robinhood.com/tx/0xa02fe92147e7ad9227eecf1b9a64a2ddadfcf7e8309c3525e69cdbe1356f3b66) | 166,007,277 |
| CRE CLEAR + settle | [0x73246fe336…](https://explorer.testnet.chain.robinhood.com/tx/0x73246fe3362452268c185c4212b5bd436c2268794c913c4d2d9a44256c81ca0d), [0x325a1f2081…](https://explorer.testnet.chain.robinhood.com/tx/0x325a1f20818c23d5854fdfa436f6e350e36d85c3734f86264203123bc120cb05) | 166,009,880 |
| claims | [0xfa81836242…](https://explorer.testnet.chain.robinhood.com/tx/0xfa8183624228b97196b8bd7ca84eef696a1083e409fece2ff742896baec83c58), [0xbe832b9383…](https://explorer.testnet.chain.robinhood.com/tx/0xbe832b93833c31d0bce23a8e426d9c8933bd0d285d33a0b877226d522ef4e56c) | 166,010,020 |
| withdraw surplus | [0x608247e77c…](https://explorer.testnet.chain.robinhood.com/tx/0x608247e77c51fe92067a3681ab24b2ef9bcd9d64724732579a7ddc7aee2f2112), [0x98e7f970cc…](https://explorer.testnet.chain.robinhood.com/tx/0x98e7f970cc0963e3a060bf02f2094c0e81e7773b22e092c78df3bdffad217a85) | 166,010,211 |

### Run 2026-11-20 (commit `a2800c4`): real reopen, window 90000004
The first attempt stopped at its first CRE write and abandoned window 90000003 (Deviation 6, 57 transactions,
48,097,474,809,747 wei). The rerun waited out nothing (90000003 had ended), reset the half-seeded book and scheduled
window 90000004 (freeze 1797515442, crossEndsAt 1797517842); 72 transactions, blocks 166,050,643–166,059,926, 71 status
1 and the expected status-0 over-borrow. **Model ↔ chain: EXACT over 80 fields. Invariants 21/21.** Nothing
liquidatable at the real reopen (TSLA +2.2626 %, AMZN +1.2815 %): no lots, no ENLIST transaction, one CLEAR; the
FROZEN bid and the risk-mode block ran. Fees 73,803,315,882,620 wei ≈ 0.000074 ETH (7,380,331 gas).
Summary: [`py/demo/runs/testnet/2026-11-20/summary.md`](../py/demo/runs/testnet/2026-11-20/summary.md).

| step | transactions | block |
|---|---|---|
| schedule demo window | [0x867b7f4794…](https://explorer.testnet.chain.robinhood.com/tx/0x867b7f4794551c0f2358fb467dab69ed9462bd95b3afc02743aa705a63be071d) | 166,051,582 |
| CRE band (freeze) | [0xb493cfc0d9…](https://explorer.testnet.chain.robinhood.com/tx/0xb493cfc0d9e0959e56c70250b283b62638f80564c524422f0545c0d0f2428fb4) | 166,052,656 |
| FROZEN bid at the floor (first of 4) | [0xd33791ffe4…](https://explorer.testnet.chain.robinhood.com/tx/0xd33791ffe40a5be9f361e0d99357eff80b1173cc6f8a4d8aed72c35025a2487d) | 166,052,738 |
| tb over-borrow, `HealthFactorBelowOne` | [0x7fc777c25c…](https://explorer.testnet.chain.robinhood.com/tx/0x7fc777c25ca5e7dcc75cf8c9746407a2c5e4bc9f772af9abb1d69a30bc9244f0) (status 0, expected) | 166,052,777 |
| resume prices pushed | [0x2a595948ec…](https://explorer.testnet.chain.robinhood.com/tx/0x2a595948eca3fc28bcdd03358ebf210e72ce5d86ad71c49a0b843d72fcf6c361), [0x130c871431…](https://explorer.testnet.chain.robinhood.com/tx/0x130c8714311a084e5e0c095b5f2891ced07ced57f28e7ae17c5b37d55d985c31) | 166,057,452 |
| CRE CLEAR + settle | [0xbfbe287709…](https://explorer.testnet.chain.robinhood.com/tx/0xbfbe287709c76e327781ca0086a2eef51bc25fa19b72c7f56e09d9fff1957a46) | 166,059,799 |

### Totals spent on testnet
| what | transactions | fees (wei) |
|---|---|---|
| deploy + live schedule | 26 | 195,183,689,518,367 |
| fund + top-up | 22 | 4,620,000,462,000 |
| run 2020-03-13 | 59 | 95,819,755,295,047 |
| run 2025-04-04 | 82 | 109,078,876,852,146 |
| abandoned 2026-11-20 attempt (window 90000003) | 57 | 48,097,474,809,747 |
| run 2026-11-20 | 72 | 73,803,315,882,620 |
| **total** | **318** | **526,603,112,819,927 ≈ 0.000527 ETH** |

The transfers to the 11 wallets (0.00115 ETH in all) are moved, not spent; what is left stays in those wallets.
L1 posting gas did not show in any run. Per step, testnet gasUsed equals the Anvil dry run's to within 12 gas for every
forge and cast step, except where the starting state differs (2026-11-20's reset +124,766 and seed +15,822, after the
half-seeded stop). CRE writes differ by −1,274 to +7,300 gas per transaction (the CRE CLI's forwarder call against the
dry run's delivery), far below the 2,734,491 L1 gas a band write carried at 47.70 gwei/byte. This is consistent with
an L1 price of 0 throughout; the L1 price itself was not read per transaction (see `docs/CONTEXT.md`).

