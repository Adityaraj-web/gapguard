# Gapguard contracts (F04, F05)

Foundry project for the band registry, the session-aware oracle, the replay feed and the CRE report receiver (F04),
and the lending market with its Aave V4 liquidation mirror (F05).
Specs `docs/specs/F04.md`, `docs/specs/F05.md`; plans `docs/specs/F04-plan.md`, `docs/specs/F05-plan.md`.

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
- `forge build` · `forge test` (offline, no fork; includes the F05 invariants and the vector check)
- `forge coverage --no-match-path "test/fork/**" --report summary`
- Vectors (F05 L5): `GG_WRITE_VECTORS=1 forge test --match-contract LiquidationVectors` rewrites
  `test/vectors/liquidation.json`; a plain `forge test` fails if the file differs by one byte.
- Vectors (F06): `GG_WRITE_VECTORS=1 forge test --match-contract CrossVectors` rewrites `test/vectors/cross.json` (same
  byte rule); `cd ../py && uv run pytest tests/test_cross_ref.py` checks every case against the Fraction reference.
- Gas (F06): `forge test --match-contract CrossGas -vv`. Invariant path statistics: `forge test --match-contract
  CrossInvariants -vv` (clears, lots and clearing modes reached over all runs).
- Fork test (Base, reads `BASE_RPC_URL` from the repo-root `.env`; the URL is never printed):
  `set -a && . ../.env && set +a && script/fork_parity.sh` (F05; read-only, chain 8453 only)
  - Step 1 is the plain fork command, `FOUNDRY_PROFILE=fork forge test -vv`. It still works on its own for F04's fork
    test, but it does not run the per-case Aave replay and parity tests, and says so in one line.
  - Step 2 runs one CLI fork per Aave case: `--network base --fork-url … --fork-block-number N-1`.
  - It exits non-zero unless F04's fork test passed, every selected case (d3 + tierA, minus `tierAExcluded`) replayed
    and passed, and the Tier A, Tier B, dust, mock-control and halt-regression tests passed the expected number of
    times. It prints the `PARITY` lines and one `GASDIFF` line per earlier tx whose replay gas differs (diagnostic only).

## Contracts
| File | Role |
|---|---|
| `src/cre/ReportReceiver.sol` | CRE consumer base: forwarder-only `onReport`, optional workflow owner/name checks, envelope checks, replay protection. Reused by F06. |
| `src/BandRegistry.sol` | Owner-set closure schedule, registered assets, latest band per (asset, closure) from BAND reports. |
| `src/GapguardOracle.sol` | Phase plus market, borrow and liquidation prices and the risk level, per asset. |
| `src/ReplayFeed.sol` | Owner-driven AggregatorV3 mock (8 decimals), labelled TEST FEED. Testnet and tests only. |
| `src/lib/Types.sol` | `Window`, `BandUpdate`, `Band`, `Phase`, `RiskLevel`, `Quote`. |

| `src/market/LiquidationMath.sol` | F05: pure port of Aave V4 LiquidationLogic + SharesMath at c1856d5 (formulas and line links: `docs/notes/aave-v4-liquidation.md`). Proven against the live Base spoke, 0 wei. |
| `src/market/GapguardMarket.sol` | F05: USDC market (no interest), multi-collateral; risk mode on borrow/withdraw; Aave-mirror `liquidate`; `UseOpeningCross` in RESUMING; `enlistToCross`/`settleFromCross` for F06; bad debt recorded. |
| `src/mocks/MockUSDC.sol` | TEST TOKEN: 6 decimals, open mint, "Gapguard Test USDC". |
| `src/interfaces/{IGapguardMarket,ICrossVenue}.sol` | The market API (F06, F07, F10) and the F06 hook. |
| `src/cross/CrossMath.sol` | F06: pure clearing maths (floor, reserve, ticks, the top-down walk, fills, prefix lot shares). |
| `src/cross/OpeningCross.sol` | F06: the `ICrossVenue`: bids in escrow, lots via `enlistToCross`, one `clear`, settlement, claims, dust sweep. |
| `src/cross/CrossKeeper.sol` | F06: `ReportReceiver` for CRE kinds 2 (ENLIST) and 3 (CLEAR + settle in batches). |
| `src/interfaces/IOpeningCross.sol` | F06: structs, events, errors and views of the cross. |

Prices use 8 decimals everywhere, like the Coinbase sources on Base.

## F05 market
- **Health factors.** Liquidation HF: `liquidationPrice`, full CF, normal debt. Risk HF (borrow, withdraw): `borrowPrice`,
  CF × {NORMAL 1, STRESS `stressCfMultiplierBps`/1e4 (default 8,000), PAUSED 0}, debt + pending. Debt at 1e8 (Q3).
- **Liquidation.** OPEN and FROZEN: the normal path. RESUMING with a venue set: `UseOpeningCross()`; after
  `crossEndsAt` the phase is OPEN and the normal path applies. The liquidator pays `repay` USDC and gets
  `toLiquidator`; `protocolFee` goes to `feeRecipient`. $1,000 dust rule as Aave (every testnet liquidation of a few
  faucet tokens is a full one, F09 note).
- **Cross.** `enlistToCross` (venue only, RESUMING): full Aave amounts; seized (fee included) to the venue; repay
  becomes pending; lot `{venue, closureId, repay, seized, protocolFee}`. `settleFromCross` (venue only, any phase):
  pending first, surplus to the borrower, collateral back, unpaid back to debt, bad-debt check, lot deleted.
- **Invariants** (`test/invariant/MarketInvariants.t.sol`, 256 runs × depth 64): I1
  `usdc.balanceOf(market) + totalDebt + totalPending + badDebt − totalSurplus == totalSupplied − totalWithdrawn`;
  I2 collateral held by the market and each venue; I3 borrowers and totals; I4 bad debt never decreases; I5 every open
  lot's venue is the current `crossVenue`. A direct USDC donation makes I1's left side strictly greater (unit test).
- **Coverage** (src/market, src/mocks): LiquidationMath 100% lines, branches and functions; GapguardMarket 100% lines
  and functions, 99.32% statements, 96.36% branches; MockUSDC 100%. The two branches reported as not taken are the
  constructor's `oracle == address(0)` and `decimals > 18` reverts: `test_constructor_zeroAddressesAndDecimals` asserts
  both with their exact errors, which no other line can raise; why `forge coverage` does not count them is not known.
- **Parity** (HARD GATE, `script/fork_parity.sh`): Tier A 11 real liquidations 242/242 fields, Tier B 228/228, dust
  scenario 19/19, all 0 wei. Details and path coverage: `docs/notes/aave-v4-liquidation.md`, D-021.

## F06 opening cross
Mechanism, timeline, Lesson 2 and the reopen gate: `docs/notes/opening-cross.md`. Decisions: D-022.
- **API.** `bid(asset, maxPrice, budget)` (FROZEN and RESUMING until `clearAt`; below the floor reverts, at or above the
  top tick clamps, otherwise on a tick), `topUp(bidId, extra)`, `withdraw(bidId)` (before `resumeAt`),
  `enlist(user, asset)` / `enlistMany(users ≤ 32, asset)` (RESUMING, feed reopened, ≤ 64 lots), `clear(asset)` (once,
  from `clearAt`), `settleLots(asset, closureId, start, count)`, `claim(bidId)` (anyone; tokens go to the bidder),
  `sweepDust(asset, closureId)`. Constructor `(market, registry, oracle, usdc, feeRecipient)`.
- **Prices.** Floor from the window's first band; reserve `max(floor, ⌈P·10,000/maxBonus⌉)` with P read in `clear()`;
  512 ticks of `anchor·tickBps/10,000` (default 10 bps). Modes: NO_SUPPLY, NO_DEMAND, PRO_RATA, BETWEEN, EXACT, UNDER,
  EXPIRED, NOT_REOPENED.
- **Invariants** (`test/invariant/CrossInvariants.t.sol`, 256 runs × depth 64, two scheduled windows): X1/X2 the cross's
  USDC and collateral balances equal its per-cross ledgers and cover every claim and lot, dust < 1 unit per bid; X3 each
  lot settled once and `market.openLots` matches; X4 `p* ≥ reserve ≥ floor` and the A3 claim bound
  `spent·k ≤ q·limit + p* + 2k`; X5 tick aggregates and bitmap equal the active bids; F05 I1–I5 with the real venue.
  Paths reached in one run of 256 sequences: 158 clears, 352 lots; NO_SUPPLY 78, NO_DEMAND 32, PRO_RATA 23, EXACT 1,
  UNDER 22, NOT_REOPENED 2, expired crosses settled in 39 calls (BETWEEN is covered by unit tests and vectors).
- **Vectors.** `test/vectors/cross.json`: 47 cases, all eight modes; recomputed exactly by `py/scripts/ref_cross.py`.
- **Gas** (`test/cross/CrossGas.t.sol`; every touched contract cooled with `vm.cool`, 21,000 base and calldata excluded):

| Call | Gas |
|---|---|
| `clear`: 256 bids on ticks 0, 2, …, 511 (all 512 bitmap steps, UNDER) | 1,321,694 |
| `clear`: 4 ticks (PRO_RATA) | 395,000 |
| `bid` (first bid: opens the cross, snapshots the band) | 576,611 |
| `bid` (cross open) | 172,996 |
| `enlist` (one lot; includes the market's `enlistToCross`) | 559,569 |
| `enlistMany` (31 lots) | 10,479,308 (≈ 338k per lot) |
| `settleLots` (1 lot) | 257,449 |
| `settleLots` (8 lots) | 1,121,436 (140,179 per lot) |
| `settleLots` (64 lots, one call) | 8,279,032 (129,359 per lot) |
| `claim` | 171,678 |

- **Coverage** (`forge coverage --no-match-path "test/fork/**"`, src/cross): CrossKeeper and CrossMath 100% lines,
  statements, branches and functions; OpeningCross 100% lines and functions, 99.55% statements, 97.67% branches. The
  two branches not taken are `enlist`'s post-call checks (`_expect` cleared and exactly one lot added; balance grew by
  exactly `seized`), which only a misbehaving market could fail; the real `GapguardMarket` cannot.

## F09 scripts (`script/`, no `src/` change)
- `DemoBase.sol` (shared base): every script refuses any chain but 31337 and 46630; network `robinhood-testnet`
  requires 46630. Inputs come from `script/config/{31337,46630,market}.json`, generated by `cd ../py && uv run gg demo
  params` (`--check` in tests) from their sources (each file's `_source`); no parameter is typed in Solidity.
- `Deploy.s.sol run(network)`: MockUSDC, ReplayFeed ×2, BandRegistry, GapguardOracle, GapguardMarket, OpeningCross,
  CrossKeeper and the shadow BandRegistry (7 Base c-tokens); wiring to the MockKeystoneForwarder and selector
  2032988798112970440; writes `../deployments/<network>.json` (addresses, constructor args, initCodeHash, codehash).
  Idempotent: an address whose code and initCodeHash match is skipped.
- `Schedule.s.sol`: `live` pushes the next 8 closures to the **shadow** registry only (D-026 Q7); `demo` pushes one
  compressed window (closureId 90000000 + n) to the demo registry.
- `Seed.s.sol`, `Fund.s.sol`, `Demo.s.sol` (push, frozen bid, bids, claims, surplus, sweep, fallback liquidation,
  reset): driven by `gg demo` (`docs/DEMO.md`). In-memory tests: `test/script/DeployScript.t.sol`.
- Run only through `gg demo`: dry runs against an Anvil fork at 127.0.0.1 (`--unlocked`, impersonated senders);
  testnet broadcasts only by the owner with the Foundry keystores (D-019).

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
- Envelope: `abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload)`. Kind 1 is BAND (BandRegistry); kinds 2 (ENLIST, `abi.encode(address asset, address[] users)`) and 3 (CLEAR, `abi.encode(address asset, uint64 closureId)`) go to CrossKeeper (F06). The F07 workflow (`cre/`) produces all three.
- BAND payload: `abi.encode(BandUpdate[])`, 1–16 updates, where
  `BandUpdate(address asset, uint64 closureId, uint256 anchor, uint256 lo, uint256 hi, uint256 fallbackLo, uint8 mode, uint8 checkpoint, bool signalUsed)`.
- `Window(uint64 closureId, uint64 freezeStart, uint64 resumeAt, uint64 crossEndsAt)`. `closureId` is the yyyymmdd of `d_prev`; the three times are `freeze_utc`, `resume_utc` and `cross_ends_utc` of `py/schedule/closures_upcoming.json` in unix seconds. Example: 2026-12-11_14 → `(20261211, 1797037200, 1797210000, 1797213600)`.
- Example BAND report: `test/fixtures/band_report_example.hex`, 512 bytes, keccak256 `0x42d84d47708755b92eaddd6c9e68227f285b139ffbd84f9c063606e7eae46dc5`.
  - Source: F03 vector `freeze-normal-fallback-dex_outside-min_width_off` (TSLA).
  - Asset: RH testnet TSLA `0xC9f9…3Bd4E`; closure 20261204.
  - anchor 40588400000, lo 37448630613, hi 42446902477, fallbackLo 34928941043; mode 0, checkpoint 0, signalUsed false.
  - Selector 2032988798112970440, scheduledAt 1796432400.
- F07 fixtures (`test/cre/F07Fixtures.t.sol`; inputs in `test/fixtures/f07_reports.json`): `enlist_report_example.hex`
  (352 bytes, kind 2), `clear_report_example.hex` (224 bytes, kind 3), both delivered through CrossKeeper, and
  `windows_58.hex` = `abi.encode(Window[58])` of `py/schedule` (= `Schedule.load()`). The TS encoders in
  `cre/gapguard-workflow/lib/` reproduce every fixture byte for byte.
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

## Deviations (from `docs/specs/F05.md`; decisions in D-021)
1. **Replay fixture instead of a census borrower** (Q1, Q2). The F01 snapshots have no addresses, so L3 replays real
   liquidation txs (hashes committed, users decoded at run time) and mocks prices on those positions.
2. **Fork runner on Base mainnet** (D-019 deviation): `script/fork_parity.sh`, read-only, chain 8453 only; c-tokens
   (`0xEF`) need `--network base` CLI forks.
3. **USDC price** constant 1e8 in the market (Q3); the fork test uses the real capped feed.
4. **Cross fee** not charged in F05; the lot stores it for F06 (Q4).
5. **`withdrawSurplus`** added (Q6). **`repay` returns** the amount repaid; `liquidate` returns (repay, seized, fee).
6. **Bad debt waits while a lot is open** for that user (a lot may still return collateral).
7. **Venue replacement** only while no lot is open (`VenueHasOpenLots`, owner amendment, invariant I5); the venue can
   never be the market or address(0), and once set it cannot be cleared.
8. **Aave config constants** (target HF 1.24, HF for max bonus 0.90, bonus factor 9,000) live in
   `test/market/utils/AaveParams.sol`, citing D2; per-asset parameters are read from `aave_reserves.csv`.
9. **Dust paths in parity.** MustNotLeaveDust and collateral dust are not reached on the fork (unreachable on the
   pre-registered position); they are covered by L1 unit tests and by the vectors.
10. **Vectors.** 155 cases (spec: ≥ 40), in identity mode, values as decimal strings; SPCXc keeps its 8 decimals,
    TSLAc/AMZNc use 18 like the testnet tokens.
11. **Extra commits** beyond the plan's 13: `920d93e` (halt fix), `f832a6b` (gas diagnostic lines), `a2eb6fd` (branch
    coverage tests).

## Deviations (from `docs/specs/F06.md`; decisions in D-022, plan `docs/specs/F06-plan.md` §7–§8)
1. **Lesson 2 refund is 81,999.999999 USDC, not 82,000** (owner-accepted). `Q_above = ⌊A·k/p*⌋` rounds down, so the
   marginal tick takes the leftover collateral unit and `R_t = ⌈Q_t·p*/k⌉` rounds up to 110,500,000,001. The extra
   micro-USDC goes to the lots (bob: 154,000.000001), never to a bidder.
2. **Clearing reserve** `max(floor, P/maxBonus)` read at `clear()` (Q10, amends D-016); the spec's floor alone could
   sell below Aave's max-bonus price at the reopened oracle price.
3. **Between-tick clearing price** (Q2): the spec's tick-only rule can sell more than the supply.
4. **`BandRegistry.firstBandFor`** (Q1): an additive F04 view and one SSTORE on a window's first band; `fork_parity.sh`
   re-run after it (exit 0).
5. **Reopen gate and MODE_NOT_REOPENED** (A1): enlisting and clearing need the feed's `updatedAt ≥ resumeAt`, read via
   `oracle.feedOf(asset)` through a local interface (no F04/F05 change). A clear with lots but no post-resume round
   sells nothing and returns every lot. `enlistMany` skips with reason 1.
6. **Signatures:** `bid(asset, maxPrice, budget)` instead of `bid(asset, tick, budget)`; post-window functions take
   `(asset, closureId)` (Q6). The constructor also takes the oracle (for P and the gate).
7. **Expiry** (Q7): not cleared by `crossEndsAt` → EXPIRED, full refunds and full lot return.
8. **No fee in the cross** (Q4, option A); `minBidBudget` 10 USDC (Q8), which is no anti-spam on testnet (MockUSDC
   mints freely); dust swept to the cross's `feeRecipient` (Q5).
9. **Commit order:** CrossKeeper (plan commit 9) was built before the end-to-end tests (plan commit 6), because the e2e
   tests use keeper reports. Extra commits beyond the plan: `a449acc` (A1 reopen-gate diagnostic, asked for by the
   owner) and `9e15b1d` (tests for the paths the coverage run found untested).

## Deviations (F07; decisions in D-023)
1. **Kind-3 `closureId` is not checked on chain (C-8).** F06's planned `WrongClosure` check (`docs/specs/F06-plan.md`)
   was not implemented: `CrossKeeper` acts on the `(asset, closureId)` it receives. The F07 workflow takes `closureId`
   from the bundled schedule and sends nothing unless `BandRegistry.currentWindow()` equals that window. No contract
   change.
2. **Stale comments fixed (C-9):** this README and `src/cre/ReportReceiver.sol`'s NatSpec said kinds 2 and 3 were
   "reserved for F06". Comment only; no logic changed.
3. **Gas for CRE writes:** `test/cross/KeeperReportGas.t.sol` measures `onReport` per kind; the table and the chosen
   gas limits are in `cre/README.md` and D-023.
