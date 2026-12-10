# F07 — CRE workflow: plan (approved 2026-12-10 with the owner answers in §8)

> Approved by the owner on 2026-12-10. §8 records the answers and amendments; where §8 and §1–§7 differ, §8 wins.

## Context
The equity oracles freeze from Friday 20:00 to Sunday 20:00 ET. F04 (BandRegistry, GapguardOracle), F05 (market) and F06 (OpeningCross, CrossKeeper) are merged, but nothing feeds them yet. F07 adds the off-chain side. It is one CRE TypeScript workflow:
- **Band handler (FROZEN):** sends the F03 band as a kind-1 report.
- **Keeper handler (RESUMING):** sends ENLIST (kind 2) and CLEAR (kind 3) reports.

It runs only through `cre workflow simulate`, because there is no DON (D-004). Claude Code runs dry runs only. The owner runs every `--broadcast` (D-019).

---

## 1. Scope (spec `docs/specs/F07.md`) and conflicts found

**In scope**
- `cre/` (made with `cre init`, TS + Bun) with one workflow, `gapguard-workflow`.
- Handlers: band and keeper.
- A pure `bandmath` port with `bun test`.
- Two targets: `demo` and `shadow`.
- A sync script for params, schedule and ABIs.
- Golden fixtures.
- `cre/README.md` (with the owner runbook) and the CLAUDE.md edits.

**Out of scope:** DON deploy, paid APIs, secrets in config, and any broadcast by Claude Code.

**Facts verified today (2026-12-10)**

| Item | Value | Source |
|---|---|---|
| CRE CLI | **v1.42.0**, latest per `~/.cre/update.json` | `cre version` |
| Bun | **not installed**. The spec needs ≥ 1.2.21 (gate G0) | `which bun` |
| `@chainlink/cre-sdk` | latest **1.25.0**, published today. `engines.bun >= 1.2.21`. Deps: viem ^2.54.2, zod 3.25.76, cre-sdk-javy-plugin 1.7.1 | `npm view` |
| Login | `cre workflow simulate` **requires `cre login`**: free account, tenant `org_1oygH4fKwg2wIkCK`, Deploy Access "Not enabled". Login already works. No payment involved | docs `simulating-workflows.mdx`; `cre whoami` |
| Simulator key | `CRE_ETH_PRIVATE_KEY` in the project `.env`. Required "if the workflow performs onchain writes", possibly even for dry runs (checked in G2) | docs `simulating-workflows.mdx` |
| Simulate flags | `--trigger-index`, `--non-interactive`, `--http-payload`, `-T/--target`, `-e/--env`, `--broadcast`, `--limits` (default = production limits). There is **no flag to set the cron time** | `cre workflow simulate --help` |

`cre workflow limits export` gives these production limits. Simulation enforces them by default, and they drive the design:

| Limit | Value |
|---|---|
| `ChainWrite.EVM.TransactionGasLimit` | **10,000,000** (tighter than the testnet's 32M per-tx cap in CONTEXT) |
| `ChainWrite.TargetsLimit` | **10** writes per run |
| `ChainRead.CallLimit` | **15** reads per run |
| `ChainRead.PayloadSizeLimit` | 5 kb |
| `HTTPAction.CallLimit` | **15** calls per run |
| `HTTPAction.ResponseSizeLimit` | 250 kb |
| `ExecutionTimeout` | 5 min |
| `WASMConfigSizeLimit` | 1 mb |
| Report size | 50 kb |
| `CRONTrigger.FastestScheduleInterval` | 30 s |

**SDK APIs used**

| API | Cited doc |
|---|---|
| `CronCapability().trigger({schedule})`; `CronPayload.scheduledExecutionTime {seconds, nanos}` | `cron-trigger-ts.mdx` |
| HTTP trigger, with payload set by `--http-payload` | `simulating-workflows.mdx` |
| `EVMClient.callContract(runtime, {call: encodeCallMsg(...), blockNumber: LAST_FINALIZED_BLOCK_NUMBER})` | `evm-client-ts.mdx`, `onchain-read-ts.mdx` |
| `runtime.report({encodedPayload, encoderName:"evm", signingAlgo:"ecdsa", hashingAlgo:"keccak256"})`, then `evmClient.writeReport(runtime, {receiver, report, gasConfig:{gasLimit}})` | `evm-client-ts.mdx` |
| `HTTPClient.sendRequest(runtime, fn, ConsensusAggregationByFields({...identical}))` | `consensus-ts.mdx` |
| `project.yaml` RPC URLs with `${VAR}` interpolation | `project-configuration-ts.mdx` |

In G1 I re-read each of these in the installed `node_modules/@chainlink/cre-sdk` README and `.d.ts` files and record file and line. If the installed types differ from the docs, the types win and I record the difference.

**Conflicts (decided in §7, not by me)**

| # | Conflict | Detail |
|---|---|---|
| C-1 | Integer-exact vs F03's float maths | The prompt and spec W4 ask for an integer-exact / `bigint` + 1e18 port. But F03 `band.compute` is **IEEE-754 float64** multiply and add with `floor`/`ceil` (`py/src/gapguard/model/band.py:36-110`), and the vectors store float `lo_ret`/`hi_ret`. A fixed-point port cannot reproduce `floor(P*(1+lo_ret))` at the rounding edges without tuning, and tuning is forbidden. → Q1 |
| C-2 | Does `shadow` write? | Prompt: shadow is read-only and never writes. Spec §1.3, D-015 and F09 §4: shadow writes to a shadow BandRegistry on testnet. → Q2 |
| C-3 | HIP-3 and the scenario file are unused | Shipped params have `use_signal=false` at all 4 checkpoints (D-020). So the HIP-3 signal (shadow) and the scenario file (demo) never change a shipped band. Prompt: "HIP-3 down → no report". F03 `compute`: a missing signal gives the calibrated fallback band. → Q3 |
| C-4 | Mode rule has no parameter | Spec W2 sets STRESS by `stress_width`, but no such key exists in `band_params.json`. The oracle already applies `maxWidthBps = 2000`. → Q4 |
| C-5 | Hourly :05 cron misses CLEAR | `clearAt = crossEndsAt − 600` = 01:50Z, and RESUMING is 01:00–02:00Z. A cron at minute 5 enlists at 01:05Z but **never reaches clearAt**, so on a real weekend every cross would expire. It also never selects the `resume` checkpoint (00:59Z). That one has the same w as `late`, so the numbers are identical. → Q5 |
| C-6 | HTTP trigger has no scheduled time | The prompt says time comes from the trigger's scheduled time, but an HTTP trigger has none. → Q6 |
| C-7 | Read budget too small for the keeper | 15 reads per run cannot cover `borrowers()` plus per-user HF. That needs Multicall3 on 46630 (unverified). → Q7 |
| C-8 | Kind-3 `closureId` not checked on-chain | `CrossKeeper` does not check kind-3 `closureId` against the current window. The `WrongClosure` check in F06-plan:271 was not implemented, and `clear(asset)` always acts on the current window. No contract change: the workflow takes `closureId` from the current on-chain window and asserts it equals the bundled schedule. |
| C-9 | Stale docs | `contracts/README.md:133` and `ReportReceiver.sol:12` still say kinds 2/3 are "reserved for F06". F04-plan:149 says a 128-byte minimum; the code says 160. This is docs only; I fix the README line in the docs commit. |
| C-10 | Test baseline count | The prompt says "274". A function grep finds about 299, 13 of them fork tests. G4 records the real `forge test` count on this branch and uses that as the baseline. |

---

## 2. Gates before building (in order; any failure stops and is reported)

| Gate | Command (from repo root unless noted) | Pass condition |
|---|---|---|
| G0 Bun | Owner (or me on approval) runs `curl -fsSL https://bun.sh/install \| bash`, then `bun --version` | ≥ 1.2.21; version recorded |
| G1 versions and API | `cre version`; `bun --version`; in a scratch project, `bun add @chainlink/cre-sdk@1.25.0`, then read its README and `dist/*.d.ts` | CLI v1.42.0; every API in §1 found and cited with file:line; differences recorded |
| G2 hello world | In the scratchpad (not the repo): `cre init -p hello -w hw -t <TS cron template from cre init's list>`, then `cre workflow simulate hw --non-interactive --trigger-index 0 -T <target>` (no `--broadcast`) | Prints a simulation result. Records: whether login is needed (yes, per docs); whether `CRE_ETH_PRIVATE_KEY` must be set for a dry run that only reads; and **what `scheduledExecutionTime` is in simulate** (expected: the wall clock at fire time) |
| G3 dry-run write | Same scratch workflow plus one `writeReport` to a dummy receiver on `robinhood-testnet`, without `--broadcast` | Dry run passes. Records what the simulator prints: forwarder address = MockForwarder `0x0b93…3885` (C4), the report bytes, and whether it eth_calls the receiver. Also records how `encodedPayload` maps to the `report` argument of `onReport`. |
| G4 forge baseline | `cd contracts && forge build && forge test` | 0 failures; pass count recorded (C-10). `test/vectors/{liquidation,cross}.json` unchanged |
| G5 py baseline | `cd py && uv run pytest` | 0 failures; count recorded |
| G6 C2: Base read in simulate | Scratch workflow: `callContract` of `latestRoundData` on the TSLAc Coinbase source, chain `ethereum-mainnet-base-1`, RPC `${BASE_RPC_URL}` | Yes or no, with the exact error. If no: the shadow fallback is a JSON-RPC `eth_call` via `HTTPClient` to a keyless Base RPC. CONTEXT says `mainnet.base.org`, `base.drpc.org` and `1rpc.io/base` serve `eth_call`. `publicnode` refuses archive calls without a token but is fine at the head, so the spec's choice holds; I re-check it here. |
| G7 C3: HIP-3 bytes | Scratch: `candleSnapshot` for `xyz:TSLA` 5m over a fixed past range via `HTTPClient`, compared with `curl` | Same parsed close for the completed candle. Run only if Q3 keeps HIP-3 fetching. |
| G8 Multicall3 on 46630 | Read-only `eth_getCode 0xcA11bde05977b3631167028862bE2a173976CA11` on 46630 (py diag script, `.env` RPC, URL never printed) | Code present → Q7 option A; absent → Q7 fallback |
| G9 finality lag on 46630 | Read-only: `eth_getBlockByNumber("finalized")` vs `"latest"` timestamps, 3 samples | Lag recorded. If > 5 min, Q8 applies (enlist after the reopen would wait that long). |
| G10 local target | `anvil --fork-url $RH_TESTNET_RPC_URL --port 8545` (chain id stays 46630; the MockForwarder bytecode is on the fork). Then a hello `simulate` with `project.yaml` RPC `http://127.0.0.1:8545` for `robinhood-testnet` | The simulator accepts a localhost RPC for a known chain. This is what lets me dry-run the handlers against deployed F04–F06 contracts without touching the testnet (§3.8). |

Owner prerequisite before G2: create `cre/.env` with `CRE_ETH_PRIVATE_KEY` (a throwaway testnet key), `RH_TESTNET_RPC_URL` and `BASE_RPC_URL`. I never open, print or commit it; only the CLI reads it, through `-e cre/.env` or the project default.

---

## 3. Workflow design

### 3.1 Triggers and dispatch (`main.ts`)

| Index | Trigger | Purpose |
|---|---|---|
| 0 | Cron `0 5 * * * *` (6-field with seconds; confirmed in G1) | `at = scheduledExecutionTime.seconds` |
| 1 | Cron `0 52 * * * *` | Only if Q5 = A: the CLEAR slot. Same dispatcher. |
| 2 (or 1) | HTTP | Payload `{"at": <unix s>, "mode": "run" \| "selftest"}` (Q6) |

- `dispatch(at)`:
  1. Phase from the **bundled schedule** (D-015).
  2. Cross-check against the chain: `BandRegistry.currentWindow()` at the read block. It must be `found`, and `(closureId, freezeStart, resumeAt, crossEndsAt)` must equal the bundled entry; otherwise fail closed.
  3. OPEN → log and return. FROZEN → band. RESUMING → keeper.
- No `Date`, `Math.random`, `fetch` or `node:*` in workflow source; a lint test enforces this (T-L1). All ISO→unix conversion happens at sync time, not in WASM.

### 3.2 Schedule (`lib/schedule.ts`, `generated/schedule.json`)
- Sync converts `py/schedule/closures_upcoming.json` (58 closures) exactly as `contracts/test/utils/Schedule.sol` does:
  - `closureId` = yyyymmdd of `d_prev` (uint64);
  - `freezeStart` = `freeze_utc`, `resumeAt` = `resume_utc`, `crossEndsAt` = `cross_ends_utc`, as unix seconds;
  - plus the kept checkpoints `{freeze, mid?, late, resume}` as unix seconds;
  - plus the source sha256.
- `phaseAt(at)`: OPEN outside `[freezeStart, crossEndsAt)`, FROZEN if `at < resumeAt`, else RESUMING. Same as `BandRegistry.phaseAt`.
- `selectCheckpoint(at)`: port of `band.select_checkpoint`, the last kept checkpoint ≤ at within `[freeze, resume)`. Index: freeze 0, mid 1, late 2, resume 3, matching `Types.sol:153`.
- `clearAt = crossEndsAt − settleBuffer`, where `settleBuffer` is **read on-chain** from OpeningCross (owner-set, 600 by default). It is never hardcoded.
- `demo` uses a **synthetic schedule** in `config/demo.json`. The committed version is a placeholder. F09's `gg demo schedule` (or my local Anvil fixture) rewrites it to match the windows it pushes on-chain. The runtime cross-check catches any mismatch.

### 3.3 Band handler (FROZEN)
For each asset in config (demo: TSLA, AMZN faucet tokens; shadow: the 7 c-tokens; ≤ 16):

1. **Anchor `P`**:
   - demo: `GapguardOracle.feedOf(asset)` → ReplayFeed `latestRoundData()`;
   - shadow: the Coinbase source from `py/config/addresses.json` and `research/spike/config/addresses.json`.
   - Required: `answer > 0`, `decimals() == 8`, `updatedAt < freezeStart` (the feed really is frozen), and `P ≤ 2^53`. If any fails, that asset is omitted (logged).
2. **Checkpoint** `k = selectCheckpoint(at)`. If null, there is no band.
3. **Signal `r`**: fetched only if `params.checkpoints[k].use_signal` (Q3). With the shipped params it never is.
   - When used: HIP-3 `candleSnapshot` 5m, last **completed** candle at or before `at`, and `HL_close` at d_prev 16:00 ET (bundled as unix by sync). `r = HL_k/HL_close − 1`, the same as `signals.py:48-49`.
   - Aggregation: `identical` on the integer close strings, so `r` is computed after consensus.
4. **DEX `D`** (shadow only, widen only, D-011):
   - Pool: the Aero CL ts10 pool per token from `py/config/addresses.json`, e.g. TSLAc `0x7a33…f920` (the best venue since 2026-10-23, CONTEXT).
   - Read `slot0().sqrtPriceX96` (USDC is token0 with 6 decimals; the c-token has 8).
   - Integer price with 8 decimals: `D = floor(2^192 · 10^8 · 10^(8−6) / sqrtP²)`. The exact formula is checked in build against `py/scripts/diag_pool_slot0.py` at a fixed block as a golden test (T-D1).
   - Read error → that asset is omitted (Q9).
5. **`bandmath.compute(params, {P, ticker, checkpoint: k, mode: "normal", r, signal_age_min, D})`**: a line-for-line port of `band.py:36-110` (Q1).
6. **`BandUpdate`**:
   - `{asset, closureId, anchor: P, lo, hi, fallbackLo, mode: (reason ∈ {no_signal, stale}) ? 1 : 0, checkpoint: idx(k), signalUsed: kind == "signal"}` (Q4).
   - Checkpoint 255 is never sent by F07 (Q10).

One kind-1 report per run carries all surviving assets. If none survive, there is no report.

**Bytes.** BandRegistry decodes `abi.decode(payload, (BandUpdate[]))`, where `BandUpdate` is 9 static words (`Types.sol:155-165`). The envelope is `abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload)` (`ReportReceiver.sol:64-65`).

Envelope byte offsets for n updates:

| Offset | Content |
|---|---|
| 0x00 | kind (uint8, left-padded) |
| 0x20 | chainSelector (`2032988798112970440` on 46630) |
| 0x40 | scheduledAt = `at` |
| 0x60 | offset to payload = 0x80 |
| 0x80 | payload length = 32 + 32 + 288·n |
| 0xA0 | payload. Inside it: +0 = 0x20 (offset of the array); +0x20 = n; then n × 288 bytes |

Each 288-byte update holds 9 words: asset, closureId, anchor, lo, hi, fallbackLo, mode, checkpoint, signalUsed. The 1-asset total is 0xA0 + 352 = **512 bytes**, the same length as `contracts/test/fixtures/band_report_example.hex`.

### 3.4 Keeper handler (RESUMING)
Reads use Multicall3 `aggregate3` in chunks of ≤ 5 kb (Q7).

**Common reads:**
- `currentWindow()`, `settleBuffer`;
- per asset: `feedOf(asset)` and the feed's `updatedAt`;
- `lastScheduledAt(2)`, `lastScheduledAt(3)` on CrossKeeper.

**Kind 2 ENLIST**, sent only when `resumeAt ≤ at < clearAt` and, per asset, `feed.updatedAt ≥ resumeAt` (the reopen gate, D-022). Otherwise CrossKeeper only produces `PriceNotReopened` skips.
1. `market.borrowers()`, capped at `maxBorrowers` from config (64). Overflow is logged, and later runs pick up the rest.
2. Per user, in one multicall chunk: `healthFactor(user)`, `positionOf(user)` and, per asset, `lotOf(user, asset)`.
3. Candidates for an asset are users with `HF < 1e18`, `amounts[asset] > 0`, `debt > 0` and `lotOf.venue == 0`. This mirrors `OpeningCross._skipReason` (`:469-481`), so reports carry no skips.
4. **Order:** ascending by address (lowercased hex). This is deterministic and independent of the market's swap-and-pop order.
5. **Batches** of ≤ `N_ENLIST` users per report (below); one report per (asset, batch).
6. All reports in a run share `scheduledAt = at` and have distinct payloads. Equal `scheduledAt` is allowed by `ReportReceiver.sol:71`.
7. At most 10 writes per run (TargetsLimit); anything beyond is logged and left to the next run.

**Kind 3 CLEAR**, sent only when `clearAt ≤ at < crossEndsAt`. Per asset, read `crossOf(asset, closureId)`:
- Send if `opened && result.mode == NONE` (first clear), or if `unsettledLots > 0` (a later run settles the rest; CrossKeeper skips `clear` and only settles).
- Payload `abi.encode(address asset, uint64 closureId)`. `closureId` comes from the on-chain current window and must equal the bundle (C-8).
- Not opened, or nothing left → nothing sent. So it is once per (asset, closureId) plus settle-only follow-ups.

**Kind 2 payload bytes.** `abi.encode(address, address[])`:

| Offset | Content |
|---|---|
| +0 | asset |
| +0x20 | 0x40 |
| +0x40 | m |
| +0x60… | m users |

**Kind 3 payload bytes.** `abi.encode(address, uint64)` is 64 bytes. Envelope total = 0xA0 + 64 = **224 bytes**.

### 3.5 Gas and batch size

| Item | Value |
|---|---|
| Binding cap | CRE sim `TransactionGasLimit` **10,000,000**. The testnet allows 32M per tx, so CRE is the tighter bound. |
| ≥ 20% headroom | measured(n) × 1.25 ≤ 10,000,000, so measured ≤ 8,000,000 |
| F06 data (`contracts/README.md:104-115`) | `enlistMany` 31 lots = 10,479,308, so 338,042 per lot; the first open of a cross ≈ +400k (576,611 − 172,996). This was measured on direct calls, not through forwarder + keeper. |
| Provisional `N_ENLIST` | ⌊(8,000,000 − 400,000 open − ~150,000 envelope/forwarder/keeper)/338,042⌋ = **22**. I propose **20** until measured. |
| Final rule | New test `KeeperReportGas` (§4) measures `onReport` kind 2 through a forwarder-like caller with cold storage for n ∈ {1, 8, 16, 20, 24}. `N_ENLIST` = the largest n with measured × 1.25 ≤ 10M, and `gasLimit` = 10,000,000. If the arithmetic differs from the measurement, I report it. |
| Kind 3 | Clear worst case 1,321,694 (256 bids) + settle 8 lots ≈ 1.12M per batch. CrossKeeper loops while `gasleft() > 300,000`, so it bounds itself; `gasLimit` 10,000,000. The test asserts the worst case (256 bids, 64 lots) ends under 10M with the leftover lots counted as remaining. |
| Band | Measure n = 2, 7, 16 updates; `gasLimit = min(10M, ceil(1.25 × measured(16)))`. |
| Risk | Robinhood testnet is Arbitrum Orbit, and L1 data cost is charged in gas units. The owner's first broadcast receipt confirms there is margin; the runbook says to check `gasUsed`. |

### 3.6 Replay and repeats
- `scheduledAt = at`, per kind non-decreasing (equal allowed, `ReportReceiver.sol:71`). Identical bytes revert `ReplayedReport`.
- `ReportFromFuture` applies when `at > now + 300`; `ReportTooOld` when `at + 1800 < now`. So a broadcast must happen within 30 min of `at`.
- Before writing, the workflow reads `lastScheduledAt(kind)` and skips with a log line when:
  - band: `at ≤ last` (one band report per run);
  - keeper: `at < last`.
- **The same hour run twice:**
  - With cron in simulate, `at` is the wall clock, so it differs.
  - With HTTP and the same `at`: the band is skipped by that check; the keeper re-reads state, so already-enlisted users are filtered out and settled crosses send nothing. There are no reverted transactions.

### 3.7 Targets

| | demo | shadow |
|---|---|---|
| Reads | 46630: BandRegistry, GapguardOracle (`feedOf`), ReplayFeeds, Market, OpeningCross, CrossKeeper, Multicall3 | Base 8453: 7 Coinbase sources, 7 Aero pools (Multicall3 `0xcA11…CA11`, verified on Base in `research/spike/config/addresses.json`). HIP-3 only if Q3. |
| Writes | kind 1 → BandRegistry; kind 2/3 → CrossKeeper, via MockForwarder `0x0b93…3885`, **only with the owner's `--broadcast`** | **None** (Q2 = A): the shadow config has no receiver, the code path ends at "log report hex", and test T-S1 proves `writeReport` is never called. Option B adds a shadow registry on 46630. |
| Handlers | band + keeper | band only (the keeper is disabled in config) |
| Schedule | synthetic (F09) | bundled `closures_upcoming.json` |

### 3.8 Local dry-run fixture (Anvil, chain 46630 fork; Claude Code only)
- `cre/scripts/local-fixture.sh` runs on an Anvil fork of 46630 at `127.0.0.1:8545`. It **refuses unless the RPC host is 127.0.0.1 and `eth_chainId` ∈ {31337, 46630}**.
- It deploys F04–F06 with `forge create` / `cast send` against localhost, and sets the forwarder to the MockForwarder address.
- It pushes one synthetic window around "now" and seeds 2–3 positions, then writes `config/demo.local.json` (gitignored).
- This is the minimum the simulate runs need. F09 owns the real deploy and seed scripts. I will not commit a general deploy script.
- If you prefer not to have this in F07, the simulate runs against demo can only be shown in OPEN phase (Q11).

### 3.9 Failure modes (fail closed: no report, never a guessed one)

| Input | Failure | Behaviour |
|---|---|---|
| Bundled schedule | `at` not covered, or sha mismatch at sync | No report; log. Sync `--check` fails in tests. |
| On-chain window | Read error, or ≠ bundle | No report of any kind |
| Anchor feed | RPC error, `answer ≤ 0`, decimals ≠ 8, `updatedAt ≥ freezeStart`, P > 2^53 | That asset is omitted. If none remain, no report. Its band goes stale, and after `maxBandAge` (2 h) the oracle returns PAUSED. |
| DEX slot0 (shadow) | Read error / zero liquidity | That asset is omitted (Q9) |
| HIP-3 (if fetched) | HTTP error / no completed candle / not identical | Q3: the F03 fallback band (`reason no_signal`, mode 1), or no report |
| Params | `version` ≠ `f03-1` or sha ≠ `params_sha256` | No report |
| Keeper reads | Any multicall entry failed | No kind 2/3 for that asset |
| Reopen gate | `updatedAt < resumeAt` | No ENLIST for that asset; log "waiting for reopen" |
| Timing | Before `resumeAt`, at or after `clearAt` (enlist), before `clearAt` (clear) | Nothing sent (avoids `EnlistClosed`/`ClearTooEarly` reverts) |
| `writeReport` (broadcast) | tx error | Logged; the next run retries because it is idempotent |

### 3.10 No DON (D-004) and the owner runbook (`cre/README.md`, reused by F09)
- Without a DON, nothing runs on its own. Reports reach 46630 only when the owner runs `simulate --broadcast`.
- An unattended weekend has no bands, so the oracle is PAUSED: no new borrowing at frozen prices. Nobody enlists, so the cross never opens and liquidation waits for `crossEndsAt`, then takes the normal path (D-022 Q3/Q7).

Demo weekend, with times taken from the on-chain window (F09 pushes it). All commands run from `cre/`, through `scripts/run.sh`, which refuses any chain other than 46630 or 31337 and refuses `--broadcast` with `-T shadow`.

| When | Command | Check |
|---|---|---|
| Once | `bun install --cwd gapguard-workflow && bun run --cwd gapguard-workflow sync --check` | exit 0 |
| freeze ≤ t < resume, at each checkpoint and at least every < 2 h | `scripts/run.sh demo cron --broadcast`, which is `cre workflow simulate gapguard-workflow -T demo --non-interactive --trigger-index 0 --broadcast` | Explorer tx to BandRegistry; `cast call <reg> "bandOf(address)" <asset>` shows `updatedAt` |
| After the owner's ReplayFeed push at resume, and `updatedAt ≥ resumeAt` | same command (phase RESUMING → ENLIST) | `KeeperEnlist(asset, enlisted, 0)` |
| `clearAt ≤ t < crossEndsAt` | same command (→ CLEAR + settle); repeat while `crossOf(...).unsettledLots > 0` | `KeeperClear(...)` |
| Each run | Check the receipt's `gasUsed` < 8M | |

Shadow, Base live: `scripts/run.sh shadow cron` (dry run only; it prints the report hex).

---

## 4. Files

**New, under `cre/`**
- `project.yaml`: targets `demo` and `shadow`; RPCs `robinhood-testnet: ${RH_TESTNET_RPC_URL}` and `ethereum-mainnet-base-1: ${BASE_RPC_URL}`.
- `secrets.yaml` (references only), `.env.example` (names only), `README.md`.
- `scripts/run.sh`: chain guard; `--broadcast` only for 46630/31337, never shadow.
- `scripts/local-fixture.sh`: Anvil only (§3.8).
- `gapguard-workflow/`:
  - `package.json`, `bun.lock`, `tsconfig.json`, `workflow.yaml`, `main.ts`;
  - `handlers/{band,keeper,dispatch}.ts`;
  - `lib/{bandmath,schedule,report,reads,dex,hip3,abi,log}.ts`;
  - `config/{demo,shadow}.json`;
  - `generated/{band_params.json, schedule.json, abi/*.json, VERSIONS.json}`, written by sync and committed;
  - `scripts/sync.ts` (`--check`);
  - `test/*.test.ts`.

**Root:** `.gitignore` adds `cre/**/.env`, `cre/**/node_modules`, `cre/**/*.wasm`, `cre/**/demo.local.json`.

**`contracts/` (tests and fixtures only; `src/` unchanged)**
- `test/cre/F07Fixtures.t.sol`: rebuilds and asserts the committed fixtures `test/fixtures/{enlist_report_example.hex, clear_report_example.hex, windows_58.hex}`, all made with `cast abi-encode`. It delivers the kind-2/3 fixtures through CrossKeeper (expecting `KeeperEnlist`/`KeeperClear`) and checks `abi.encode(Window[58])` from `Schedule.sol`.
- `test/cross/KeeperReportGas.t.sol` (§3.5).
- `README.md`: the stale "reserved for F06" line.
- Existing vectors and `fork_parity.sh` are untouched.

**Docs:** `docs/specs/F07-plan.md`, `docs/DECISIONS.md` (D-023 with the Q answers and pinned deps), `docs/CONTEXT.md` (dated G-results), `CLAUDE.md` (repo map, commands, status).

**Dependencies (pinned exactly, recorded in D-023)**
- `@chainlink/cre-sdk` 1.25.0. Its transitive deps are as pinned by `bun.lock`.
- `viem` = the exact version the SDK resolves, as a direct dependency for `encodeAbiParameters`.
- `typescript` and `@types/bun` = the versions `cre init`'s template pins.
- Nothing else. 1.25.0 shipped today; if G2 fails on it, I fall back to 1.24.1 and record why.

---

## 5. Tests

| Name | Proves |
|---|---|
| T-B1 `bandmath.test.ts › vectors` | All **85** `cases` (shipped or `synthetic_params`) match with `===` on lo, hi, fallbackLo (bigint) and lo_ret/hi_ret (float), plus kind, reason, dex and min_width_clamped. Count guard = 85. Any mismatch is the HARD GATE: stop and report, with no tuning. |
| T-B2 `› selection` | All **28** selection cases match through `selectCheckpoint` (ISO converted at test time); count guard = 28 |
| T-B3 `› params` | `sha256(generated/band_params.json) == vectors.params_sha256` (`fb28bd97…`) and version `f03-1` |
| T-B4 `selftest in simulate` | `cre workflow simulate … --trigger-index <http> --http-payload '{"mode":"selftest"}'` (no broadcast) runs T-B1 and T-B2 **inside WASM/QuickJS** and logs `selftest 85/85 28/28`. The vectors are bundled for this mode only (66 kB). |
| T-R1 `report.test.ts › band golden` | TS encoding of the fixture inputs = `band_report_example.hex` byte for byte (keccak `0x42d8…6dc5`) |
| T-R2 / T-R3 | kind-2 / kind-3 TS bytes = `enlist_/clear_report_example.hex`, which Foundry delivers and decodes in `F07Fixtures.t.sol` |
| T-R4 | Offsets in §3.3/§3.4 and length ≥ 160 for every kind |
| T-S1 `schedule.test.ts › parity` | `generated/schedule.json` = conversion of `py/schedule/closures_upcoming.json` (58 entries, same sha) |
| T-S2 `› windows golden` | TS `abi.encode(Window[58])` = `windows_58.hex` (the same windows F04's `Schedule.sol` gives the registry; F09 pushes them) |
| T-S3 `› phase boundaries` | freeze−1 s OPEN, freeze FROZEN, resume−1 s FROZEN, resume RESUMING, crossEnds−1 s RESUMING, crossEnds OPEN; MIDWEEK without mid; LONG; DST closure |
| T-K1 `keeper.test.ts` | Candidate filter, address ordering, batching at `N_ENLIST`, write cap 10, the gates (reopen, before/after clearAt), and clear-once then settle-only, with mocked reads |
| T-K2 | `closureId` in kind 3 comes from the window and a bundle mismatch sends nothing (C-8) |
| T-F1 `failures.test.ts` | Every row of §3.9 gives "no report" (or the stated asset omission), with an injected read error |
| T-F2 | Replay pre-check: band at `at ≤ last` skipped; keeper at `at < last` skipped |
| T-S4 `shadow.test.ts` | The shadow config with any input never calls `writeReport` (spy), and `run.sh` refuses `-T shadow --broadcast` |
| T-D1 `dex.test.ts` | sqrtPriceX96 → D matches `diag_pool_slot0.py` output at a recorded Base block (fixture) |
| T-L1 `lint.test.ts` | Workflow sources contain no `Date`, `Math.random`, `fetch(`, `node:` or `process.`; there are no keys or URLs with keys in `config/` or `project.yaml` |
| T-Y1 `sync --check` | Generated files equal their sources (params, schedule, ABIs from `contracts/out`) |
| Foundry `F07Fixtures`, `KeeperReportGas` | As in §4; full `forge test` = baseline + new tests, 0 failures; both vector files byte-identical |
| Simulate dry runs (no broadcast) | (a) shadow cron at the current time: OPEN, logs only; (b) shadow band through the HTTP selftest; (c) demo band, keeper ENLIST and keeper CLEAR against the Anvil fixture (§3.8), each printing the report hex, which must equal the TS encoder's. Outputs go to `cre/README.md`. |

---

## 6. Commits (on `f07-cre-workflow`, each ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`)
1. `docs(f07): plan`
2. `chore(f07): cre init scaffold, pinned deps, gitignore` (after G0–G3)
3. `test(f07): F03 vector and selection tests for bandmath` (failing)
4. `feat(f07): bandmath port` (T-B1..B3 green; HARD GATE)
5. `test(contracts): F07 report and window fixtures; keeper report gas`
6. `test(f07): report encoding and schedule golden tests` → 7. `feat(f07): report encoder, schedule, sync`
8. `test(f07): band handler and failure modes` → 9. `feat(f07): band handler, demo and shadow configs`
10. `test(f07): keeper handler` → 11. `feat(f07): keeper handler (enlist, clear)`
12. `feat(f07): selftest mode, run.sh guard, local fixture script`
13. `docs(f07): cre README with runbook, simulate outputs, D-023, CONTEXT, CLAUDE.md, contracts README line`

I never push, merge or broadcast. `/tmp/pr-f07.md` is written after your build confirmation.

---

## 7. Open questions (my recommendation first)

| Q | Question | Recommendation |
|---|---|---|
| Q1 (C-1) | Integer-exact or float-exact port? | **Port float64 operation for operation**, as F03 does. Prices are bigint at the edges (≤ 2^53 guard), and there is no exp/log/sqrt. IEEE-754 multiply, add, floor and ceil are deterministic in QuickJS, and T-B4 proves it inside WASM. A bigint/1e18 port would fail the vectors, and making it pass would be tuning. Record it in D-023 as superseding spec W4. |
| Q2 (C-2) | Does shadow write? | **A: shadow never writes in F07** (your prompt), with T-S4 as proof. A shadow registry write (spec, F09) becomes an F09 decision. B: keep the spec, so shadow writes to a shadow BandRegistry on 46630 with the owner's `--broadcast`. |
| Q3 (C-3) | Fetch HIP-3 / the scenario file while every `use_signal=false`? | **Fetch only when the selected checkpoint has `use_signal=true`** (never with the shipped params), so HIP-3 downtime cannot block a band. The code path stays built and tested with fixtures and the synthetic params. When it is used, a missing signal follows F03 (`no_signal` fallback band, mode 1); I don't drop the report, because that fallback is calibrated, not guessed. The demo scenario-file fetch goes to F09 (it changes nothing under the shipped params). |
| Q4 (C-4) | Band `mode`? | Always compute with normal quantiles. **mode = 1 iff reason ∈ {no_signal, stale}**, else 0. Drop the spec's `stress_width`: the oracle's `maxWidthBps` already covers it. |
| Q5 (C-5) | Cron slots? | **A: add a second cron at minute 52** (CLEAR slot; it also re-runs enlist and band). B: one cron every 5 min. C: keep :05 only and accept that real weekends never clear without a manual run. |
| Q6 (C-6) | HTTP trigger time | **HTTP payload carries an explicit `at`**, used as `scheduledAt`. The chain bounds it (−1800 s/+300 s). The runbook uses the cron trigger, whose `at` is the trigger's scheduled time. |
| Q7 (C-7) | Keeper reads within 15 calls | **A: Multicall3 on 46630** if G8 finds code. If absent, B: cap `maxBorrowers` at 8 (HF only, positions read lazily), which is enough for F09's 6 seeded positions. C: you deploy Multicall3 via its keyless presigned tx (your broadcast). |
| Q8 | Read block | **Finalized** for band reads (the price is frozen anyway). For keeper reads, finalized unless G9 shows a lag > 5 min; then `latest`. The chain re-checks every condition, so a stale read only delays. |
| Q9 | DEX read fails (shadow) | **Omit that asset** (strict fail closed, your prompt). Alternative: send the band without widening. |
| Q10 | `checkpoint = 255` | F07 never sends it: it always sends 0..3 plus `signalUsed`. 255 stays reserved. |
| Q11 | Anvil fixture script (§3.8) in F07 | **Yes**, localhost-only, so the acceptance simulate runs show real reports without testnet contracts. It uses `forge create`/`cast send` against 127.0.0.1 only; approving this plan authorises exactly those local commands. |
| Q12 | Bun install | **I run the official installer** after approval (G0), or you run it. |

---

## 8. Owner answers and amendments (2026-12-10)

**Answers**

| Q | Decision |
|---|---|
| Q1 | Float64 port, operation for operation, with the same evaluation order and parenthesisation as `band.py`. `bigint` only at the edges, with the ≤ 2^53 guard. D-023 records that it supersedes spec W4. T-B1 + T-B4 are the HARD GATE: any mismatch, stop and report, no tuning. |
| Q2 | **B**, the spec's design (D-015, F09). Shadow may write, but only kind-1 band reports, only to a shadow BandRegistry on 46630, and only with the owner's `--broadcast`. In F07 the shadow receiver stays unset, so shadow logs the report hex and never calls `writeReport`. `run.sh` refuses `--broadcast` for shadow while the receiver is unset, and always for any chain except 46630. T-S4 proves both. F09 deploys the shadow registry and sets the receiver. |
| Q3 | Yes. HIP-3 is fetched only when the selected checkpoint has `use_signal=true`. A missing signal then follows F03's `no_signal` fallback. The demo scenario file goes to F09. |
| Q4 | **Changed.** First report the reason `band.compute` returns under the shipped params. Rule: mode = 1 only if `params.checkpoints[k].use_signal` is true **and** reason ∈ {no_signal, stale}; otherwise mode = 0. The designed fallback must never trigger STRESS. Drop `stress_width`. A test asserts that every shipped-params case encodes mode 0. |
| Q5 | **A.** Crons at :05 and :52. The :52 slot assumes `settleBuffer ≤ 480 s` (crossEndsAt − 8 min); if `settleBuffer` changes, the slot must move. A test asserts the :52 slot falls inside [clearAt, crossEndsAt) for all 58 bundled windows with the current `settleBuffer`. |
| Q6 | Yes. The HTTP payload carries an explicit `at`. |
| Q7 | A if G8 finds Multicall3 code; otherwise B (`maxBorrowers` 8). No C. |
| Q8 | Yes. G9's lag is recorded in CONTEXT. |
| Q9 | Yes. Omit the asset. |
| Q10 | Yes. |
| Q11 | Yes, localhost only: Anvil's default dev keys, never `cre/.env`'s key, and the script refuses unless the RPC host is 127.0.0.1. |
| Q12 | The owner installs Bun. G0 only checks the version. |

**Also**
- C-8: D-023 and the contracts README Deviations record that F06's planned `WrongClosure` check on kind 3 was not implemented, and that the workflow asserts `closureId` = the on-chain current window instead. No contract change.
- C-9: the stale README and NatSpec lines are fixed in the docs commit (comments only, no logic).
- Gas: `N_ENLIST` and every `gasLimit` come from `KeeperReportGas` measurements, not the provisional 20. The measured table is reported before the keeper commit.
- Stop after G2/G3 if a dry run needs `CRE_ETH_PRIVATE_KEY` in a way that could broadcast; report it and don't work around it.
- Stop conditions: any F04–F06 regression; vector files not byte-identical; a T-B1/T-B4 mismatch; any needed contract `src/` change.
- Before `/tmp/pr-f07.md`: a verification summary (commits, bun and forge test counts, the 85/85 and 28/28 selftest output from inside simulate, the gas table, the simulate dry-run outputs, D-023).
