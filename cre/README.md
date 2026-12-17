# Gapguard CRE workflow (F07)

One Chainlink CRE TypeScript workflow, `gapguard-workflow`, that writes Gapguard's reports:

| Phase (bundled schedule, D-015) | Handler | Report | Receiver |
|---|---|---|---|
| FROZEN `[freezeStart, resumeAt)` | band | kind 1 BAND: the F03 band of every asset (`abi.encode(BandUpdate[])`) | BandRegistry |
| RESUMING `[resumeAt, clearAt)` | keeper | kind 2 ENLIST: `(asset, users[])`, ≤ 20 users per report | CrossKeeper |
| RESUMING `[clearAt, crossEndsAt)` | keeper | kind 3 CLEAR: `(asset, closureId)`, clear + settle | CrossKeeper |
| OPEN | — | nothing | — |

Plan: `docs/specs/F07-plan.md` (decisions in D-023). There is no DON (D-004): the workflow runs only through
`cre workflow simulate`, and only the owner passes `--broadcast` (D-019).

## Layout
    cre/
    ├── project.yaml           targets demo / shadow / local; RPC URLs only as ${RH_TESTNET_RPC_URL}, ${BASE_RPC_URL}
    ├── secrets.yaml           no secrets used
    ├── .env.example           variable names (copy to cre/.env; gitignored)
    ├── scripts/run.sh         owner entry point with the broadcast guards
    ├── scripts/local-fixture.sh   Anvil fork of 46630 on 127.0.0.1 with F04–F06 deployed (dry runs only)
    └── gapguard-workflow/
        ├── main.ts            CRE adapter: triggers, EVM reads, HTTP (HIP-3), report + writeReport
        ├── handlers/          dispatch (phase), band, keeper, selftest
        ├── lib/               bandmath (F03 port), report (encoders), schedule, chain (Multicall3, read budget),
        │                      config (validation), dex, hip3, isotime, abi, chains
        ├── generated/         params, vectors, schedule, ABIs (scripts/sync.ts; committed)
        ├── config/            demo.json, shadow.json (demo.local.json is written by local-fixture.sh)
        └── test/              bun tests (offline) + fixtures

## Triggers
| Index | Trigger | `at` (the report's `scheduledAt`) |
|---|---|---|
| 0 | cron `0 5 * * * *` | the trigger's scheduled time |
| 1 | cron `0 52 * * * *` (the CLEAR slot) | the trigger's scheduled time |
| 2 | HTTP `{"at": <unix s>}` or `{"mode": "selftest"}` | the payload's `at` (Q6) |

The :52 slot lies in `[clearAt, crossEndsAt)` because `clearAt = crossEndsAt − settleBuffer` and
`480 ≤ settleBuffer = 600 < 3300` (`test/schedule.test.ts` checks all 58 bundled closures). **If the owner changes
`OpeningCross.settleBuffer` outside `[480, 3300)`, the slots must move.**

## Commands
From `cre/gapguard-workflow/` (Bun ≥ 1.2.21; `export PATH=$HOME/.bun/bin:$PATH` if needed):
- `bun install` · `bun test` (offline) · `bun run typecheck`
- `bun run sync` regenerates `generated/` from `py/params`, `py/schedule` and `contracts/out` (run `forge build`
  first); `bun run sync --check` fails if anything differs.

From `cre/` (a `cre login` session is required; the free account is enough):
- `scripts/run.sh <demo|shadow|local> <cron|clear|now|at <unix>|selftest> [--broadcast]`
  - without `--broadcast` it is a dry run: reads are real, writes are simulated (the receiver is **not** executed).
  - `GG_RUN_PRINT=1` prints the `cre` command; `GG_ENV_FILE=<file>` replaces `cre/.env`.
- `scripts/run.sh shadow selftest` runs the 85 F03 vectors and 28 selection cases inside WASM; expect `selftest 85/85 28/28`.
- Local fixture (Claude Code's dry runs): `set -a; . ../.env; set +a; scripts/local-fixture.sh start && scripts/local-fixture.sh deploy`,
  then `warp`, `push`, `scripts/run.sh local at <t>` and `deliver <receiver> <hex>`; `scripts/local-fixture.sh stop`.

## Guards (`scripts/run.sh`, tested in `test/runsh.test.ts`)
`--broadcast` is refused:
- for `local` (deliver on the fork with `local-fixture.sh deliver`) and for `selftest`;
- unless the config's write chain is `robinhood-testnet` **and** `RH_TESTNET_RPC_URL` answers chain id 46630;
- for `shadow` while `config/shadow.json` has no `bandReceiver` (F09 deploys the shadow BandRegistry; Q2).

The workflow itself never writes a report without a receiver: it logs the hex instead (shadow, `test/band.test.ts` T-S4).

## Owner runbook (demo weekend on 46630)
**F09:** `cd py && uv run gg demo run --chain 46630 --scenario <id>` drives this whole table for one demo weekend
(it calls `scripts/run.sh demo now --broadcast` at each step, checks each forwarder transaction's receipt and the
receiver's `ReportAccepted`, and rewrites `config/demo.json`'s schedule per run). Full owner runbook, including
`cre whoami` before the first broadcast: `docs/DEMO.md`. The testnet deploy points `config/shadow.json`'s registry and
bandReceiver at the shadow BandRegistry, which lifts run.sh's shadow refusal; shadow broadcasts stay owner-run, later.

Prerequisites: F09 has deployed the contracts, filled `config/demo.json` (registry, bandReceiver, oracle, keeper
addresses), pushed the window and seeded positions; `cre/.env` holds `CRE_ETH_PRIVATE_KEY` (64 hex characters
without `0x`, per the CRE getting-started docs), `RH_TESTNET_RPC_URL`, `BASE_RPC_URL`.

**Use `now` for broadcasts.** In simulate, a cron trigger's `scheduledExecutionTime` is the **next** slot (G2: run at
15:16Z, `at` = 16:05Z). The receivers reject a report more than 300 s in the future (`ReportFromFuture`) and one more
than 1800 s old (`ReportTooOld`), so a cron broadcast is accepted only if run within 5 minutes before its slot.
`now` sends `at` = the current time through the HTTP trigger.

| When | Command (from `cre/`) | Check |
|---|---|---|
| once | `cd gapguard-workflow && bun install && bun run sync --check` | exit 0 |
| `freezeStart ≤ t < resumeAt`, at each checkpoint and at least every < 2 h (`maxBandAge`) | `scripts/run.sh demo now --broadcast` | log `kind 1 → <registry> … txStatus 2`; `cast call <registry> "lastScheduledAt(uint8)(uint64)" 1` = `at` |
| after the ReplayFeed rounds at/after `resumeAt` | `scripts/run.sh demo now --broadcast` | `KeeperEnlist(asset, enlisted, skipped)` |
| `clearAt ≤ t < crossEndsAt` | `scripts/run.sh demo now --broadcast`; repeat while `crossOf(asset, closureId).unsettledLots > 0` | `KeeperClear(...)` |
| every broadcast | the explorer receipt's `gasUsed` < 8,000,000 | 20% headroom under CRE's 10M |

An unattended weekend has no bands, so the oracle reports PAUSED (no new borrowing at frozen prices); nobody
enlists, the cross never opens, and liquidations wait for `crossEndsAt` and the normal path (D-022).

Shadow (live Base data, read-only): `scripts/run.sh shadow now` during a real freeze prints the 7-asset band report.

## Reads and limits (`cre workflow limits export`, CLI v1.42.0)
- ≤ 15 `callContract` per run: every read goes through Multicall3 `aggregate3` (`lib/chain.ts`), in chunks of
  ≤ 4,800 request bytes. Band: 1 head call + 1–2 calls. Keeper: 1 head call + 1 + ⌈user sub-calls⌉; the config
  rule `maxBorrowers × (2 + assets) ≤ 128` keeps the user reads ≤ 7 calls.
- ≤ 10 writes per run (ENLIST reports first, then CLEAR); the rest is logged and left for the next run.
- Read block: `latest` (config `readBlock`). Finality lag measured 2026-12-10: 46630 ≈ 22 min, Base ≈ 17 min, so a
  finalized read would miss the window right after a freeze and a feed round from the last minutes before it. Every
  condition is re-checked on chain, and the band handler only uses feed rounds with `updatedAt < freezeStart`.

## Gas (contracts `test/cross/KeeperReportGas.t.sol`, cold, `receiver.onReport` only)
| Report | Gas used | gasLimit in config |
|---|---|---|
| BAND, 2 / 7 / 16 updates | 555,209 / 1,719,806 / 3,821,002 | 10,000,000 (F09: was 5,000,000; 46630 adds L1 posting gas, below) |
| ENLIST, 1 user (opens the cross) / 8 / 16 / **20** / 24 / 32 | 945,559 / 3,278,767 / 5,945,874 / **7,279,675** / 8,613,609 / 11,281,974 | 10,000,000 (`nEnlist` = 20, the largest n ≤ 8M) |
| CLEAR worst case (256 bids, 64 lots) at a 9.7M cap; follow-up settle | 9,454,874 (8 lots left); 1,558,569 | 10,000,000 (CrossKeeper stops at `settleGasReserve` 300k) |

**L1 posting gas (F09, 2026-12-16).** On 46630 every forwarder transaction also pays L1 (Sepolia) posting gas, and
the gas limit must cover it. At the 85.69 gwei/byte peak (block 165,799,750, `docs/CONTEXT.md`):
- demo BAND (2 assets, 1,156 B): 5,498,118;
- shadow BAND (7 assets, 2,596 B): ≈ 7,628,390.
Both exceeded the old 5M band limit, so it is now 10M. At the same peak the following can **exceed 10M**: ENLIST with
16 users ≈ 10.2M and 20 users (`nEnlist`) ≈ 12.3M; worst-case CLEAR ≈ 13.3M. The demo's own reports (≤ 2 users, a few
lots) stay under 5M. Unchanged here; run when the L1 price is 0.

Local delivery on the Anvil fork (whole tx through the impersonated MockForwarder, 2026-12-10): BAND 2 assets
551,852; ENLIST 2 users 1,234,466 and 896,967; CLEAR + settle 557,130 and 450,175.

## Dry-run results (2026-12-10, no `--broadcast`, default simulator key, `-e` a key-less env file)
- **shadow cron** (15:36Z): `at 1796918700 target shadow phase OPEN` → `0 report(s)` (`at` = the next :05 slot).
- **selftest** (HTTP): `selftest 85/85 28/28` inside WASM/QuickJS (T-B4, HARD GATE part 2).
- **shadow FROZEN, past `at`** (HTTP `at` 1796432700 = closure 2026-12-04 freeze + 5 min): one Multicall3 call read 7
  feeds + 7 pools on Base; every asset omitted (`feed updated at 17969… ≥ freezeStart 1796432400: not frozen`) → no report.
- **local** (Anvil fork of 46630, F04–F06 deployed by `local-fixture.sh`, window 90000001):
  - FROZEN `freeze+300`: TSLA `lo 38448582687 hi 42446902477 fallbackLo 34928941043`, AMZN `lo 24918680123 hi
    26173063632 fallbackLo 23814471188`, `fallback/use_signal_false`, mode 0, reads 3/15; the 800-byte report from
    WASM equals the TS encoder byte for byte; delivered: status 1. Same `at` again: `lastScheduledAt(1) … skipped`.
  - RESUMING `resume+300` after rounds at −15% (TSLA) and −7% (AMZN): ENLIST TSLA 2 users, ENLIST AMZN 2 users,
    reads 3/15; delivered: 2 + 1 lots (see note). Re-run: 0 candidates.
  - `crossEnds−601`: nothing. `crossEnds−480` (:52 slot): CLEAR TSLA and AMZN (224 bytes each), reads 1/15;
    delivered: both crosses `mode 2` (no bids), `unsettledLots 0`. Re-run: `cleared (mode 2) and settled` → nothing.

Note: the AMZN report planned 2 users but enlisted 1. The first report's TSLA lot moved U2's debt to pending (HF 0.93
→ 1.73), so CrossKeeper skipped U2 for AMZN (`SKIP_HEALTHY`, no revert). The workflow plans every report from one
snapshot; a later run re-reads.

## Deviations (from `docs/specs/F07.md` and the plan; recorded in D-023)
1. Float64 band maths (Q1) instead of spec W4's integer port; T-B1 + T-B4 pass with no tuning.
2. All reads at `latest` instead of the approved Q8 "finalized for band reads" (finality lag above).
3. CLEAR replay pre-check skips when `at ≤ lastScheduledAt(3)` (plan: `<`): the CLEAR payload repeats, so the same
   `at` would revert `ReplayedReport`. ENLIST keeps `at < last`.
4. Selftest and the T-L1 lint landed with the band handler (commit 9), not commit 12/8: `main.ts` needs the selftest.
5. HIP-3 (unused under the shipped params) reads 5-minute candles only; F02 falls back to 1h/4h candles.
6. ChainRead's 5 kb `PayloadSizeLimit` is not enforced by simulate for `callContract` (probe: 76.9 kb request,
   115 kb response accepted); the workflow still chunks requests at 4,800 bytes.
