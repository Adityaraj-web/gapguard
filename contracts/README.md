# Gapguard contracts (F04)

Foundry project for the band registry, the session-aware oracle, the replay feed and the CRE report receiver.
Spec `docs/specs/F04.md`, plan `docs/specs/F04-plan.md`.

## Diagnostics (F04 §5)
| Item | Value | Evidence |
|---|---|---|
| MockKeystoneForwarder, robinhood-testnet | `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885` | CLI JSON = docs directory; 4,579 bytes code, "MockKeystoneForwarder 1.0.0", block 162,335,205 (2026-12-07T23:30:53Z) |
| KeystoneForwarder, robinhood-testnet | `0x8E6E6A1f2B2D4dF503bfd67951CF28F27BF3AF19` | CLI JSON = docs directory; 8,591 bytes code, "KeystoneForwarder 1.0.0", same block |
| Chain selector, robinhood-testnet | `2032988798112970440` | `research/spike/data/cre_supported_chains.json` (`cre workflow supported-chains --output json`, CLI v1.42.0, 2026-12-04); not on the docs page |
| evm_version | `prague` | `py/scripts/diag_rh_evm.py`, block 162,335,394: cancun, prague **and osaka** all deploy on 46630 (0xfe control reverts). Prague chosen (owner, 2026-12-07): no contract needs osaka opcodes and prague is the more portable target (F11). |
| solc | `0.8.39` | `latestRelease` of binaries.soliditylang.org, 2026-12-07 |

Sources: `contracts/script/diag/ForwarderDirectory.md`; diag output in `py/data/raw/diag/{cre_forwarder,rh_evm}.txt` (gitignored).
Run: `cd py && uv run python scripts/diag_cre_forwarder.py` (D1 gate + D3) and `uv run python scripts/diag_rh_evm.py` (D2).

## Setup
- Created with `forge init --empty --no-git --force` (Foundry 1.8.7). Dependencies are git submodules of the root repo,
  pinned by tag: `lib/forge-std` v1.17.0 and `lib/openzeppelin-contracts` v5.7.0 (latest 5.x on 2026-12-07, `git ls-remote`).
  After cloning the repo: `git submodule update --init contracts/lib/forge-std contracts/lib/openzeppelin-contracts`.
- `foundry.toml`: solc 0.8.39, evm_version prague, optimizer 200 runs, fuzz 1,024 runs. The default profile excludes
  `test/fork/**`; the `fork` profile runs only those.

## Commands
- `forge build` · `forge test` (offline, no fork)
- Fork test (Base, reads `BASE_RPC_URL` from the repo-root `.env`; the URL is never printed):
  `set -a && . ../.env && set +a && script/fork_parity.sh` (F05; read-only, chain 8453 only)
  - Step 1 is the plain fork command, `FOUNDRY_PROFILE=fork forge test -vv`. It still works on its own for F04's fork
    test, but it does not run the per-case Aave replay and parity tests, and says so in one line.
  - Step 2 runs one CLI fork per Aave case: `--network base --fork-url … --fork-block-number N-1`.
  - It exits non-zero unless F04's fork test passed and every selected case, minus `tierAExcluded`, ran and passed.

## Contracts
| File | Role |
|---|---|
| `src/cre/ReportReceiver.sol` | CRE consumer base: forwarder-only `onReport`, optional workflow owner/name checks, envelope checks, replay protection. Reused by F06. |
| `src/BandRegistry.sol` | Owner-set closure schedule, registered assets, latest band per (asset, closure) from BAND reports. |
| `src/GapguardOracle.sol` | Phase plus market, borrow and liquidation prices and the risk level, per asset. |
| `src/ReplayFeed.sol` | Owner-driven AggregatorV3 mock (8 decimals), labelled TEST FEED. Testnet and tests only. |
| `src/lib/Types.sol` | `Window`, `BandUpdate`, `Band`, `Phase`, `RiskLevel`, `Quote`. |

Prices use 8 decimals everywhere, like the Coinbase sources on Base.

## Phases (from the schedule only)
```
        freezeStart            resumeAt          crossEndsAt
 OPEN  ─────┼──────── FROZEN ──────┼── RESUMING ───────┼─────  OPEN
            t ≥ freezeStart        t ≥ resumeAt        t ≥ crossEndsAt
 borrowPrice: price | min(price, lo); stale → min(price, lo, fallbackLo); no band → 0 | price
 liquidationPrice: the feed answer in every phase
```
Each phase starts at its boundary second, inclusive. `maxBandAge` defaults to 2 h (owner-set). `maxWidthBps` defaults to 2,000 (owner-set).

## Report encoding (F07 must produce these bytes)
- Envelope: `abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload)`. Kind 1 is BAND; kinds 2 and 3 are reserved for F06.
- BAND payload: `abi.encode(BandUpdate[])`, 1–16 updates, where
  `BandUpdate(address asset, uint64 closureId, uint256 anchor, uint256 lo, uint256 hi, uint256 fallbackLo, uint8 mode, uint8 checkpoint, bool signalUsed)`.
- `Window(uint64 closureId, uint64 freezeStart, uint64 resumeAt, uint64 crossEndsAt)`. `closureId` is the yyyymmdd of `d_prev`; the three times are `freeze_utc`, `resume_utc` and `cross_ends_utc` of `py/schedule/closures_upcoming.json` in unix seconds. Example: 2026-12-11_14 → `(20261211, 1797037200, 1797210000, 1797213600)`.
- Example BAND report: `test/fixtures/band_report_example.hex`, 512 bytes, keccak256 `0x42d84d47708755b92eaddd6c9e68227f285b139ffbd84f9c063606e7eae46dc5`.
  - Source: F03 vector `freeze-normal-fallback-dex_outside-min_width_off` (TSLA).
  - Asset: RH testnet TSLA `0xC9f9…3Bd4E`; closure 20261204.
  - anchor 40588400000, lo 37448630613, hi 42446902477, fallbackLo 34928941043; mode 0, checkpoint 0, signalUsed false.
  - Selector 2032988798112970440, scheduledAt 1796432400.
- Replay protection: per kind, `scheduledAt` may not decrease (`StaleReport`), and the same report bytes are accepted only once (`ReplayedReport`).

## Fork test result (2026-12-07)
Base block 65,944,386 (timestamp 1796379252), TSLAc source `0xFaf869185383a24F8cb00e27BdA6b63B9905DCb4` ("Coinbase TSLA", round 36893488147419105038):
`GapguardOracle.price(TSLAc)` = `source.latestRoundData().answer` = `AaveOracle.getReservePrice(6)` = **41403960322** (414.03960322).

## Deviations (from `docs/specs/F04.md`; see `docs/specs/F04-plan.md` §6)
1. **BandUpdate invariant.** The spec required `fallbackLo ≤ lo`; 44 of the 85 F03 vectors break that. The check is now `0 < fallbackLo, 0 < lo < hi`, and a stale band gives `min(price, lo, fallbackLo)`. Spec amended 2026-12-07.
2. **fallbackLo formula.** F07 follows the vectors (× `fallback.widen_w`, floored in 8-decimal integers). With w = 1.0 the values are identical.
3. **Closure count.** F03 now has 652 closures (manifest `dae3353b…`), not the 651 written in D-012 and CONTEXT.
4. **Fork command.** The fork test runs with `FOUNDRY_PROFILE=fork`, not `--match-path`, which the default exclusion would cancel. The fork profile's `no_match_path` is a glob that matches nothing; an empty string excludes every file.
5. **Bands on testnet.** There is no DON on the testnet, so bands arrive only when the owner runs `cre workflow simulate --broadcast`. A weekend without manual runs goes stale and borrowing becomes PAUSED. This is the intended fail-closed behaviour. Note for the F07 runbooks and F09.
6. **Reopen delay.** The CONTEXT maximum is now 1.57 min (2026-12-04_07). Contracts are unaffected because the phase comes from the schedule.
7. **Source names.** The price sources call themselves "Coinbase <TICKER>", not Chainlink 24/5. The fork test asserts this.
8. **`setFeed` decimals.** `setFeed` also requires `decimals() == 8`. This is an addition to the spec.
9. **Malformed payloads.** A payload that passes the length check but is otherwise malformed reverts inside `abi.decode`, with no custom error (a Solidity limit).
10. **Replay rule.** The spec asked for strictly increasing `scheduledAt` per kind. The contract allows an equal `scheduledAt` and adds a per-report hash set, because one F07 keeper run sends one report per asset.
11. **`addWindows` batch error.** An empty or oversized `addWindows` batch reverts with `BadBatchSize`; the plan named it `TooManyWindows`. `truncateWindows` is also capped at 16 windows per call.
