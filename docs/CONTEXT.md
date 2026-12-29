# Context — verified facts

First checked on 2026-12-04; each later entry carries its own date. These facts age fast: re-verify anything older than a few weeks before it drives a decision. If code finds a contradiction, record it in the feature report instead of quietly adapting.

## Markets at risk
- **Aave V4 Equities Hub on Base**, live since 2026-09-25.
  - Collateral: AAPLc, AMZNc, GOOGLc, METAc, MSFTc, NVDAc, TSLAc (Coinbase-issued, on Base); SPCXc was added later (see the on-chain entry below). USDC is the only borrowable asset; stock-against-stock borrowing is off. Eligible non-US users only.
  - Collateral factors at launch: META 65%, TSLA 65%, NVDA 70%, AAPL 78%, MSFT 79%. Read the rest on-chain. In V4 the collateral factor is both the borrow limit and the liquidation threshold.
  - Caps at launch (LlamaRisk): $29M combined collateral, $32M USDC supply, $21M USDC borrow.
  - Prices: Chainlink 24/5 feeds (contract label "Coinbase <TICKER>", see 2026-12-29 below) hold their last value from Fri 20:00 to Sun 20:00 ET and on US holidays. Supply, borrow, repay, withdraw and liquidation all stay open.
  - *Verified 2026-12-04 (F01, Base block 65,944,386):* one spoke, "Coinbase Stocks" `0x17905Db0e4A3514467539956c084180616AE7B8D` (TransparentUpgradeableProxy → SpokeInstance `0x81a73c28…3b19`, Sourcify full match), hub `0xa4d5947Eb727A052bae69C593FfC84247EC9864E`, AaveOracle `0xabaf048f…2a47` (8 decimals). Nine reserves: AAPLc 0, AMZNc 1, GOOGLc 2, METAc 3, MSFTc 4, NVDAc 5, TSLAc 6, USDC 7, **SPCXc 8** (not in the launch list). On-chain CFs: AAPL 78 %, AMZN 73 %, GOOGL 76 %, META 65 %, MSFT 79 %, NVDA 70 %, TSLA 65 %, SPCX 55 %; maxLiquidationBonus 5.5 % (SPCX 6.5 %), liquidationFee 10 % of the bonus; all reserves on dynamic config key 0. Spoke liquidation config: target HF 1.24, HF for max bonus 0.90, bonus factor 90 %. Source: spoke view calls + Aave V4 API; see `research/spike/config/addresses.json`.
  - *Verified 2026-12-04 (F01):* each c-token's price source is an AggregatorV3 proxy described as "Coinbase <TICKER>" (version 6, 8 decimals, `latestRoundData` works); the USDC source "Capped USDC/USD" exposes only `latestAnswer`. CONTEXT's "Chainlink 24/5 feeds" label is not what the contracts call themselves; freeze timing is in F01 REPORT S6. *Added 2026-12-29: they are Chainlink feeds, see the next entry.*
  - *Verified 2026-12-29 (public pages, no key; corrects "the update policy is not documented"):* **the c-token price
    sources are Chainlink data feeds, and their update rule is published.**
    - Chainlink's feed directory for Base (`reference-data-directory.vercel.app/feeds-ethereum-mainnet-base-1.json`)
      lists "Coinbase TSLA" at `0xFaf869185383a24F8cb00e27BdA6b63B9905DCb4` and the six others at the addresses the
      AaveOracle returns: `threshold` 0.5 (%), `heartbeat` 86400 (s), market hours `us_equities_24/5`.
    - Base docs (docs.base.org/specifications/b20/tokenized-stocks): "During market hours the feed updates on a 0.5%
      price deviation or at least every 24 hours (its heartbeat). Off-hours … it stops updating and holds the last
      value"; "never settle or liquidate against a frozen feed".
    - Chainlink docs (docs.chain.link/data-feeds/tokenized-equity-feeds/coinbase): off-hours "the feed holds the last
      close"; "These feeds do not have heartbeats during off-hours"; integrators set their own staleness bounds.
    - So a price that is hours old at 20:00 ET is within the published rule. The pages give no bound on its age off-hours.
  - *Verified 2026-12-04 (F01 S3, Base blocks 65,953,217–65,965,204):* census U = 1,569 users (Aave API activities since 2026-09-25 12:48 UTC ∪ current reserve holders; |H \ A| = 1); 586 positions, 379 borrowing, $8.76M USDC debt (on-chain sum within 2e-11 of the reserve total). 2 positions below HF 1.05 (~$1 debt), 10 below HF 1.10. API vs on-chain per position: median relative difference ~1e-6. 51 liquidations since launch.
  - *Verified 2026-12-04:* `UserAccountData` on-chain fields are `totalDebtValueRay` (USD × 1e26 × 1e27) and `borrowCount`; `totalCollateralValue` is USD × 1e26 (aave/aave-v4@c1856d5 `ISpoke.sol`).
  - *Verified 2026-12-15 (F08 HF check, 13 freeze snapshots 2026-09-26 → 2026-12-12):* some supplied tokens are not
    enabled as collateral; the S8 snapshot does not record the flag. Inferred from `hf` and `avg_cf`: 62 positions with
    debt across 10 snapshots (9 in block 69,234,122); 15 positions without debt in 69,234,122 show the same pattern.
    The spoke's drawnIndex was 1.0063 RAY at block 69,234,122, and SPCX carries risk premium 1000 (owner's
    `diag_aave_liquidation.py`, D-025). SPCXc has no oracle price in the snapshots before 2026-11-07 (not yet listed).
  - *Verified 2026-12-15 (F08, block 69,234,122):* 618 positions, 402 with debt ($9.13M). The liquidation config
    (target HF 1.24e18, HF for max bonus 0.9e18, bonus factor 9000) and every reserve's CF / maxBonus / fee are
    unchanged since block 65,944,386 (checked also at 63,186,122 and 66,210,122).
- **Aave V4 mechanics**
  - Health factor = Σ(collateral value × CF) / debt. A position is liquidatable below 1.0.
  - A liquidation repays only enough debt to reach a spoke-level Target Health Factor.
  - The bonus rises as HF falls (Dutch-auction style), capped at maxLiquidationBonus.
  - Dynamic risk configuration: parameter changes apply to new positions; existing positions keep their old parameters until they take on more risk.
    - *Read again 2026-12-29 (aave/aave-v4 `main` @ `1feac3f`, `docs/overview.md`):* still so for a **new** configuration
      (`setUsingAsCollateral`, `borrow` and `withdraw` refresh a position). But the Governor can also edit an existing
      configuration (`updateDynamicReserveConfig`), which affects the positions bound to it, or refresh a position's.
  - *Read again 2026-12-29:* aave.com/docs/aave-v4/positions/liquidations matches the rules above (HF below 1.0, target HF,
    rising bonus, $1,000 dust rule). `LiquidationLogic.sol`, `SharesMath.sol` and `ISpoke.sol` on `main` are byte-identical
    to `c1856d5`.
  - *Licence, read 2026-12-29 (`LICENSE` at `c1856d5`, same file on `main`):* Business Source License, licensor Aave Labs,
    test environments only; changes to MIT at the earlier of 5 years after V4's Ethereum mainnet deployment or a date
    set by governance.
- **Aave V4 data**: the public AaveKit GraphQL API at `https://api.v4.aave.com/graphql` needs no key and covers hubs, spokes, reserves and user positions.
  - *Verified 2026-12-04 (introspection):* root type `V4Query`; `activities` requires `types` (14 ActivityType values) and pages 50 items, newest first; `reserveHolders` items carry `address` and require `orderBy`; `userSupplies`/`userBorrows` select by `userSpoke {spoke: SpokeId, user}`. Paging the full activity history takes ~3 s per page.
- **Morpho on Robinhood Chain**: since 2026-10-22, Robinhood Stock Tokens back USDG loans. Listed LLTVs are 62.5% (NVDA, SPCX) and 77% (SPY). Feeds are 24/5, while the tokens trade 24/7. *(Reported by news sites; the feed schedule was not checked on chain.)*
  - *Verified 2026-12-29 (Morpho's public API `api.morpho.org/graphql`, chain 4663, listed markets only):* USDG loans
    against NVDA, TSLA, AAPL, GOOGL, META and SPCX at 62.5%, and SPY, QQQ, AMZN, MSFT and GOOGL at 77% (GOOGL has both).
    docs.morpho.org/developers/contracts/addresses lists Robinhood Chain among Morpho Blue's deployments.
- **Morpho Blue mechanics**
  - Markets are isolated, and each market's params (loan token, collateral token, oracle, IRM, LLTV) are immutable.
  - One `price()` (scaled by 1e36) drives both borrowing and liquidation.
  - LIF = min(1.15, 1/(0.3·LLTV + 0.7)).
  - Bad debt is realised immediately against that market's suppliers.
  - *Verified 2026-12-29 (`morpho-org/morpho-blue` `src/Morpho.sol` @ `0190874`):* params are written once in `createMarket`
    (L158); `price()` is read by `liquidate` (L361) and `_isHealthy` (L518); bad debt reduces the market's supply (L400).
    The LIF constants 1.15 and 0.3 are in `ConstantsLib.sol`. docs.morpho.org: a market's oracle "cannot be modified".

## Weekend signals
- **Chainlink 24/7**, live since 2026-10-29.
  - Joins 24/5 session data with quotes from several perpetual-futures venues while exchanges are closed, and filters stale or outlier inputs.
  - Launch user: Aave Horizon (institutional). No confidence field is described.
  - ~~The Base Equities Hub is reported as still using 24/5 feeds. Verify on-chain (F01, step S6).~~ *Answered by F01 S6
    (next entry), and by Chainlink's directory on 2026-12-29: `us_equities_24/5`.*
  - *Read again 2026-12-29 (chain.link/blog/introducing-chainlink-24-7, dated 2026-10-29):* "now live"; Aave (Horizon) is
    the launch partner. It mentions bid and ask prices during open sessions, and no confidence value.
  - *Verified 2026-12-04 (F01 S6, the "0–47 min" and "0.04–2.2 %" figures superseded 2026-12-06, see next entry; closures 2026-11-20_23, 2026-11-25_27 Thanksgiving, 2026-11-27_30):* for all 21 token-closures the c-token price sources made no update strictly inside Fri/Wed 20:00 ET → resume-day 20:00 ET, and the first update came 0–47 min after the 20:00 ET resume. The sources are deviation-triggered *(seen from their behaviour then; the 0.5% / 24 h rule is documented, 2026-12-29 entry above)*, so the last pre-freeze update can be hours before 20:00 ET (up to ~9.7 h on the Black Friday half day). Reopen jumps 0.04–2.2 %. Aave's `getReservePrice` matched the source in every sample.
  - *Verified 2026-12-06 (F02 P4 diagnostic, archive binary search on `latestRoundData()`, no sampling):* for closures 2026-10-02_2026-10-05 and 2026-11-27_2026-11-30, all 7 tokens, the first source update after the 20:00 ET resume came **0.3–0.85 min** after it. For each token the round id at the found block is exactly +1 over the round at `block_at(resume) − 1`, the found block's timestamp equals `updatedAt`, and the block before it still shows the frozen answer, so no earlier update was missed. Found blocks: 2026-11-27_30 AAPLc 64,050,212 (01:00:18Z), GOOGLc 64,050,226, TSLAc 64,050,276, MSFTc 64,050,279, METAc 64,050,335, AMZNc 64,050,342, NVDAc 64,050,348 (01:00:45Z); 2026-10-02_05 AMZNc 52,184,540 (00:00:27Z), METAc 52,184,541, TSLAc 52,184,545, NVDAc 52,184,548, AAPLc and GOOGLc 52,184,549, MSFTc 52,184,552 (00:00:51Z). No update strictly inside either freeze.
    - F01 S6's 37.85 / 47.27 / 40.55 min for GOOGLc / NVDAc / TSLAc and its smallest jump (NVDAc +0.04 %) came from hourly sampling: by the 02:00Z sample those sources had already updated 3 / 5 / 3 times (latest `updatedAt` 01:37:51Z / 01:47:16Z / 01:40:33Z), and S6 took the latest one as the first. The true first-update jumps on 2026-11-27_30 are GOOGLc +0.806 %, NVDAc +1.284 %, TSLAc +1.056 % (S6: +0.790 %, +0.040 %, +1.081 %).
    - *Full panel, F02 P4 build 2026-12-06 (`py/data/oracle_reopen.csv`, 11 closures 2026-09-25_09-28 → 2026-11-27_30, 77 token-closures):* first update after the 20:00 ET resume min 0.30 / median 0.55 / max 0.92 min (min: AAPLc 2026-11-27_30, block 64,050,212; max: AAPLc 2026-09-25_28, block 51,882,154 at 2026-09-28T00:00:55Z). Every row has round delta +1 and block timestamp = `updatedAt`. No update strictly inside any freeze. Reopen jumps |j| 0.011–2.80 %. The last pre-freeze update was up to 10.3 h before 20:00 ET on an ordinary Friday (MSFTc, 2026-10-02), so the Black Friday 9.7 h is not exceptional. ~~Closure 2026-12-04_12-07 (first Nasdaq 23/5 weekend) is pending until after Mon 2026-12-07 10:30 ET.~~ *superseded 2026-12-08, see next entry.*
    - *Verified 2026-12-08 (F02 P4, `py/data/oracle_reopen.csv`, closure 2026-12-04_2026-12-07, the first Nasdaq 23/5 weekend):* the sources still froze from Fri 20:00 to Sun 20:00 ET, with no update inside the freeze. First update after the 20:00 ET resume 0.40–1.57 min (median 0.65; min NVDAc block 67,074,243, max AAPLc block 67,074,592 at 2026-12-07T01:01:34Z). Round delta +1 and block ts = `updatedAt` for all 7 tokens. |j| 0.22–2.18 %. Panel now 12 closures / 84 token-closures: min 0.30, median 0.55, **max 1.57 min** (was 0.92).
    - *Verified 2026-12-28 (F02 P4, `py/data/oracle_reopen.csv` at `df11487`):* 15 closures, including the first 3-day
      freeze (2026-12-24_2026-12-28). At that freeze AMZNc's last update was 19.0 h old, the oldest so far (was 10.3 h),
      and inside the 24 h heartbeat.
- **Weekend-gap calibration (F03, 2026-12-06, `py/results/f03/REPORT.md`, data manifest `b8a3c188…`; refit 2026-12-07 on manifest `dae3353b…` with 652 closures, see REPORT and D-020; the figures below are as of 2026-12-06, the weekly refit moves them):**
  - σ_t (std of daily gap g, 651 closures 2015-01-02 → 2026-11-30): AAPL 1.390 %, AMZN 1.274 %, GOOGL 1.211 %, META 1.310 %, MSFT 1.105 %, NVDA 2.354 %, TSLA 2.531 %.
  - Since launch (77 token-closures), corr(g, j) = 0.572 and std(g) is about 6× std(j). The out-of-fold g-calibrated 95% band covers 98.7% of j, with a mean width of 5.96%, 2.15× the 95% range of j (2.78%).
  - NVDA 2026-11-20_23: g = +33.1% (Yahoo close 125.53 → open 167.04). HIP-3 xyz:NVDA 5m candles moved 136 → 164 at Mon 2026-11-23 09:00 ET, after the HIP-3 resume read (134.02, r = +6.3%) and the oracle reopen (j = +2.8%). This is a real pre-market move, not a data error.
- **Chainlink 24/5 Data Streams**: the schema includes a market status. Status 5 means closed (weekends, holidays, unexpected closures) and comes with stale values.
- **Hyperliquid HIP-3**
  - 24/7 stock perps. Trade[XYZ] runs about 99% of HIP-3 volume (reported, third party, about 2026-12-04).
  - Discovery bounds keep the mark within about ±1/maxLeverage of an anchor (~5% at 20x) and move the anchor in capped steps.
  - Weekends carry only ~5.3% of HIP-3 stock volume (reported, same source and date), so they are thin.
  - API: `POST https://api.hyperliquid.xyz/info`.
    - `{"type":"perpDexs"}` lists the HIP-3 dexs.
    - `{"type":"meta","dex":"xyz"}` lists that dex's coins, with prefixed names such as `xyz:NVDA`.
    - `candleSnapshot` returns only the latest 5000 candles: 1h covers about 208 days, and 4h reaches back to launch.
    - *Verified 2026-12-04:* all seven tickers are on dex `xyz` as `xyz:<TICKER>` (also partly on flx, km, cash, mkts, io). 4h history starts 2025-11-12 (NVDA) to 2025-11-21 (AAPL). A candle's close is valid at `t + interval` (`T = t + interval − 1 ms`). `l2Book` returns 20 levels per side.
- **Coinbase c-tokens on Base** trade 24/7. Aerodrome handles 76–98% of the volume, and Uniswap most of the rest (reported, third party, about 2026-12-04). These pools are also where liquidators would sell seized collateral. base.org/stocks lists the venues and contract addresses.
  - *Verified 2026-12-04 (F01 S4):* the deepest c-token/USDC pools sit on CLFactory `0x9CB220581b91b0C83223012FE69688b92aD07a76` ("Aero", Sourcify-verified, deployed block 52,881,649), which is **not** in the Aerodrome FactoryRegistry `0x5C3F18F0…37C0` or the aerodrome-finance READMEs; found via `research/spike/scripts/diag_dex_holders.py`. At Sun 2026-11-29 19:55 ET (block 64,048,622) a single-venue $250k sale slipped 0.7–4.3 % for six tokens and 36 % for MSFTc; $1M slipped 22–84 % for all seven. Hooked Uniswap v4 pools are not discoverable without logs.
  - *Verified 2026-12-06 (F02 P5/P6, `py/data/dex_weekend.csv`, `py/data/depth.csv`):*
    - The c-tokens have 8 decimals and USDC 6. USDC is token0 in every c-token/USDC pool found.
    - The Aero Metaquoter `0x1dDfeC50…d8227868` has no code at blocks 51,795,727 (launch, 2026-09-25 20:00 ET) or 51,881,977 (2026-09-27 19:55 ET), and has code at 64,048,622.
    - The best single venue at each closure's pre_resume block (lowest $250k slippage) was Slipstream gauges-v3 ts10 for the closures 2026-09-25 → 10-16, and Aero CL ts10 from 2026-10-23 on, for all 7 tokens.
    - Over 32 points (11 pre_resume, 11 post_open, 10 Wednesdays 12:00 ET) × 7 tokens, a $250k sale was stalled (slippage > bonus − 0.5 %) in 49 of 224 cases. Median $250k slippage was 0.8 % (AMZNc) to 6.3 % (MSFTc).
    - Sequential sells are path-independent: on a local Anvil fork at block 64,048,622, NVDAc on Aero CL ts10, $100k then $150k gave out(x1) + out(x2 | after x1) − out(x1 + x2) = −1 raw USDC unit (−4.0e-12).
- **Pyth**: 24/7 single-name equity indices (`Equity.Index.*`) and 24/5 equity feeds with overnight coverage. Since 2026-08-26, Hermes and Benchmarks require an API key, and the free option is a trial, so Pyth is optional here.
- **Nasdaq 23/5**: the night session was scheduled to start Sun 2026-12-06 (Sun 21:00 ET to Fri 20:00 ET), subject to final approvals. *Checked 2026-12-29: the pages we could read were written before that date and call it planned (finimize.com 2026-12-04, databento.com); no page confirming the start was found. "First Nasdaq 23/5 weekend" in this file means the scheduled one. The c-token feeds kept their Friday-to-Sunday freeze either way.*
- **3-day freezes**: Christmas (Fri 2026-12-25), observed as closure 2026-12-24_2026-12-28; New Year's Day (Fri 2027-01-01) is still ahead.

## Tooling
- **Alchemy free plan**: includes full archive data (100M CU/month, about 30 req/s). Base endpoint: `https://base-mainnet.g.alchemy.com/v2/<KEY>`. Networks are enabled per app.
- **Base block time (verified 2026-12-04):** 2 s blocks until block 53,556,127 (2026-11-05 18:00:01 UTC, Denim); after it ~5 blocks share each whole-second timestamp. Head on 2026-12-04 10:13 UTC: 65,944,029.
- **Keyless Base RPCs (verified 2026-12-04):** `mainnet.base.org`, `base.drpc.org`, `1rpc.io/base` serve archive `eth_call`; `base-rpc.publicnode.com` refuses archive calls without a token; `base.llamarpc.com` returned HTTP 525. `base.blockscout.com/api/v2` and `stooq.com` CSV downloads sit behind browser challenges (not usable from scripts). *`eth_getLogs` range caps (verified 2026-12-04, F01 S7):* `base.drpc.org` 101 blocks (full deploy→head scan ≈ 143.5k requests); `base-rpc.publicnode.com` 50,001 blocks but only near head (archive needs a token); `1rpc.io/base` ≤ 50 blocks near head, pruned before block 52,500,000; `mainnet.base.org` rate-limited (429). `alchemy_getAssetTransfers` for one c-token needs ≈ 9,300 pages of 1,000 from deployment (dense history).
- **Alchemy free-tier limit (verified 2026-12-04)** — `eth_getLogs` accepts at most a 10-block range per request. Historical event scans must therefore use an indexer or API (e.g. the Aave V4 GraphQL API), or another free RPC that allows wider ranges. Point reads (`eth_call` at a block) are unaffected, and archive access works.
- **Anvil forks of Base (verified 2026-12-06, Foundry 1.8.7):**
  - Anvil's default dev account `0xf39F…2266` carries an EIP-7702 delegation on Base mainnet (`0xef0100…`), which a fork inherits, so it is not a plain sender. Use a fresh `cast wallet new` account funded with `anvil_setBalance`.
  - Through the fork, Alchemy answered `eth_feeHistory` with HTTP 503, so EIP-1559 estimation failed. `cast send --legacy --gas-price …` avoids that call.
  - `cast wallet new --json` wraps its output in `{schema_version, success, data, errors, warnings}`; `cast send --json` returns the bare receipt.
- **Coinbase c-tokens and Foundry (verified 2026-12-08, F05 D3, Foundry 1.8.7):**
  - Every c-token (`0xB200…`) has the one-byte code `0xEF`. It is a Base-native token, not EVM bytecode.
  - Its calls run only under Foundry's `--network base`, and only on a CLI fork (`forge test --fork-url …
    --fork-block-number …`, or `anvil --fork-url … --network base`). On a `vm.createSelectFork` fork they fail with
    `OpcodeNotFound`, even with `--network base`. An Anvil fork without `--network base` (or with
    `--network ethereum`) fails the same way.
  - *Note for F08:* any Anvil fork that moves c-tokens must run with `--network base`.
  - Foundry's state-diff recording (`AccountAccess.reverted`) marks frames that end in REVERT but not halts such as
    out of gas. So a replayed tx's status cannot be read from it alone (`docs/notes/aave-v4-liquidation.md`, D3).
    - After `vm.transact`, `vm.lastCallGas()` reports the tx's top frame: limit = tx gas limit minus intrinsic gas, and
      `gasRemaining == 0` after a halt.
    - For a contract-creation tx it does not: it still holds the previous call.
    - Debug-trace recording (`isOutOfGas`) needs `-vvv`.
  - `vm.revertToState` does not undo `vm.mockCall`; call `vm.clearMockedCalls()` as well
    (`test_case_tierB_mockLeakControl`). *Note for F08:* clear mocks between replayed scenarios.
  - *F08 caution:* Anvil replay gas is not Base gas (27/997 differ); compare state and logs, never gas.
- **CRE**
  - Install with `curl -sSL https://app.chain.link/cre/install.sh | bash`.
  - `cre workflow simulate` dry-runs on-chain writes unless you pass `--broadcast`.
  - Deploying to a DON needs Early Access (`cre account access`).
  - The usable chains are tenant-specific (`cre workflow supported-chains`).
  - *Verified 2026-12-04 (F01 S7):* CLI v1.42.0; this tenant lists 58 chains including `robinhood-testnet`, `ethereum-testnet-sepolia-base-1`, `ethereum-testnet-sepolia-arbitrum-1` and `ethereum-testnet-sepolia`. `cre whoami`: Deploy Access "Not enabled"; access requested, pending (owner, 2026-12-04). *Not granted as of 2026-12-29 (owner). The docs still say "Workflow deployment requires approval" (docs.chain.link/cre/guides/operations/deploying-workflows, updated 2026-12-21).*
  - Triggers: cron, HTTP, EVM log.
  - *Observed 2026-12-18 (F10 acceptance window, owner's terminal, CLI v1.42.0):* **the CRE CLI checks the
    credentials against `api.cre.chain.link` on every `cre workflow simulate`.** An outage of
    that API therefore stops a demo run mid-window. At the late band of window 90000005 the check got HTTP 520, then
    "context deadline exceeded" for about 15 minutes (until about 11:39 UTC, when `cre whoami` worked again). The
    window was abandoned (D-027, O-17). Nothing on chain was at fault.
  - *Verified 2026-12-07 (F04 D1/D3, `py/scripts/diag_cre_forwarder.py`, Robinhood testnet block 162,335,205 at 23:30:53Z):* for `robinhood-testnet` the CRE CLI JSON (v1.42.0) and the docs Forwarder Directory (docs.chain.link/cre/guides/workflow/using-evm-client/forwarder-directory-ts, read 2026-12-07) agree: MockKeystoneForwarder `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885` (4,579 bytes of code, `typeAndVersion()` = "MockKeystoneForwarder 1.0.0") and KeystoneForwarder `0x8E6E6A1f2B2D4dF503bfd67951CF28F27BF3AF19` (8,591 bytes, "KeystoneForwarder 1.0.0"). Chain selector `2032988798112970440` (CLI JSON only; the docs page lists no selectors). D-010 holds.
  - *Verified 2026-12-10 (F07 G1–G10, CLI v1.42.0, `@chainlink/cre-sdk` 1.25.0, Bun 1.4.5; D-023):*
    - `cre workflow simulate` needs a `cre login` session (free account), not a key: with no `CRE_ETH_PRIVATE_KEY` it
      prints "Using default private key for chain write simulation" and dry-runs writes.
    - A dry-run `writeReport` returns `txStatus` SUCCESS without executing the receiver (a receiver with no
      `onReport` also "succeeds"). `rawReport` = a 109-byte metadata header + the `encodedPayload` bytes unchanged.
    - A cron trigger's `scheduledExecutionTime` in simulate is the **next** slot (run 15:16Z with `0 5 * * * *` →
      16:05:00Z), not the wall clock.
    - Workflows run on Javy/QuickJS: no `btoa`, `fetch` or `node:*` (use the SDK's `bytesToBase64`); `TextEncoder`
      works; IEEE-754 float maths matches Bun (the F03 vectors pass inside WASM).
    - `callContract` on `ethereum-mainnet-base-1` works through a `project.yaml` RPC `${BASE_RPC_URL}`; an HTTP
      `candleSnapshot` call to Hyperliquid with identical consensus returns the same closes as curl.
    - `project.yaml` accepts `http://127.0.0.1:8545` as the `robinhood-testnet` RPC (an Anvil fork), and needs at least
      one RPC per target; an unset `${VAR}` fails at settings load.
    - `cre workflow limits export`: ChainRead 15 calls and 5 kb `PayloadSizeLimit`, ChainWrite 10 targets and 10,000,000
      gas, HTTP 15 calls, report 50 kb, 5 min execution. Simulate does **not** enforce the 5 kb read limit on
      `callContract` (`aggregate3` with 400 sub-calls: 76,868-byte request, 115,264-byte response accepted).
    - Chain selectors (SDK `SUPPORTED_CHAIN_SELECTORS`): `robinhood-testnet` 2032988798112970440,
      `ethereum-mainnet-base-1` 15971525489660198786.
    - Key format (CRE getting-started docs, TS and Go): `CRE_ETH_PRIVATE_KEY` is 64 hex characters without `0x`.
- **Robinhood Chain testnet** — chain id `46630` (verified 2026-12-04 via `robinhood-testnet.g.alchemy.com`). Faucet: `faucet.testnet.chain.robinhood.com` (test ETH + Stock Tokens TSLA, AMZN, PLTR, NFLX, AMD). Contract list: docs.robinhood.com/chain/contracts. Dev wallet received 0.01 test ETH. ~~**Testnet stock-token addresses: unresolved.**~~ *superseded 2026-12-04: resolved in F01 S7.* The two addresses copied from the docs (`0x12f190a9…bF54`, `0x322F0929…3b2d`) have no code on the testnet or on Arbitrum One.
  - *Verified 2026-12-10 (F06, read-only JSON-RPC through the `.env` endpoint `RH_TESTNET_RPC_URL`, an Alchemy endpoint, not a public RPC; chain id checked = 46630; block 163,305,706 at 08:48:28Z, all calls at that block):* **gas limits. Sizing input for F07's CRE write gas limit and kind-2 batch size** (`/tmp/pr-f06.md` §F07 and its successor in the F07 plan).
    - Block gasLimit: `eth_getBlockByNumber("latest").gasLimit` = **1,125,899,906,842,624 (2^50)**. That is the Arbitrum Nitro nominal header value, not a usable bound. The same value was seen at block 163,304,655 (08:44:39Z).
    - **Per-transaction cap = 32,000,000**, from `eth_call` to the ArbGasInfo precompile `0x000000000000000000000000000000000000006c`, `getMaxTxGasLimit()`. This is the chain's own per-transaction getter, not the block field. It was not probed by estimating or sending a transaction above 32M.
      *Added 2026-12-16 (F09):* the cap limits **L2 execution gas only, not the L1 (parent-chain) posting gas**; see the F09 L1 bullet below.
    - Same block: `getGasAccountingParams()` = (speedLimitPerSecond 7,000,000; gasPoolMax 32,000,000; maxBlockGasLimit 32,000,000). The interface comment says `gasPoolMax` "is always zero". Here it reads 32,000,000, so the field is not relied on.
    - ArbOS version 61: `ArbSys(0x64).arbOSVersion()` returned 116, and the interface documents an offset of 55. `getMaxTxGasLimit` exists from ArbOS 50.
    - Interface source: github.com/OffchainLabs/nitro-precompile-interfaces @ `7849a47` (`ArbGasInfo.sol` L53–61, `ArbSys.sol` L35–38), read 2026-12-10.
  - *Verified 2026-12-10 (F07 G8/G9, `py/scripts/diag_rh_cre_reads.py`, read-only, block 163,407,162 at 14:42:58Z):*
    Multicall3 `0xcA11bde05977b3631167028862bE2a173976CA11` has 3,808 bytes of code. Finality lag (latest − finalized
    timestamps, 3 samples): 1,331 / 1,353 / 1,373 s (≈ 22 min; `safe` ≈ 16 min). Base's lag the same day: 1,033 s.
  - *Verified 2026-12-07 (F04 D2, `py/scripts/diag_rh_evm.py`, block 162,335,394):* creation code compiled with solc 0.8.39 runs under `eth_call` for evm_version cancun (TSTORE/MCOPY), prague (BLS12-381 G1ADD precompile 0x0b returns 128 bytes) and osaka (CLZ); a 0xfe control reverts. ~~`contracts/` uses osaka.~~ *Corrected 2026-12-29: `contracts/foundry.toml` sets `evm_version = "prague"`.*
  - *Verified 2026-12-04 (F01 S7, testnet block 160,912,205):* faucet stock tokens (minted from 0x0 to the dev wallet, 5 each, 18 decimals, same deployer `0x2DD5b0Ea7c29006bA9450B9a4f3ADc234409e5Da`): TSLA `0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E`, AMZN `0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02`, AMD `0x71178BAc73cBeb415514eB542a8995b82669778d`, PLTR `0x1FBE1a0e43594b3455993B5dE5Fd0A7A266298d0`, NFLX `0x3b8262A63d25f0477c4DDE23F83cfe22Cb768C93`. The explorer also lists "Aave Stock …" and "Edel …" lending tokens (unverified).
  - *Verified 2026-12-15 (F09 D1, `py/scripts/diag_f09_faucet_tokens.py`, block 165,533,594):* the TSLA and AMZN faucet tokens are OZ v5 ERC-20 proxies (name Tesla / Amazon, 18 decimals, totalSupply 6,746,605e18 each); balance slot base `0x52c63247e1f47db19d5ce0460030c497f067ca4cebf71ba98eeadabe20bace00` (allowances at `…ace01`); `transfer`, `approve` and `transferFrom` work for fresh addresses (eth_call with state overrides): no allowlist.
  - *Verified 2026-12-15 (F09 D2, `py/scripts/diag_f09_forwarder.py`, block 165,534,048):* MockKeystoneForwarder `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885` (`typeAndVersion()` "MockKeystoneForwarder 1.0.0"; the readable source says 1.0.0-dev): `report(address,bytes,bytes,bytes[])` and `route(bytes32,address,address,bytes,bytes)` are callable by anyone; a receiver revert does not revert the forwarder transaction; `route()` returns true even for an EOA receiver (the 1.0.0-dev source returns false there). Metadata (workflow owner and name) can be forged through `route()`. Consequence: on testnet anyone can submit reports; acceptance is proven only by the receiver's `ReportAccepted` (D-026).
  - *Verified 2026-12-15 (F09 D3, `py/scripts/diag_f09_gas.py`, block 165,533,671):* gas price 10,000,000 wei (0.01 gwei) = base fee; ArbGasInfo L1 calldata price 0 and L1 base fee estimate 0, so a plain transfer estimates 21,000 ~~(no L1 surcharge)~~. *Re-read 2026-12-16 (`gg demo budget --live`, block 165,788,969):* gas price unchanged, `eth_maxPriorityFeePerGas` 0; ~~contract-creation estimates 0.8–1.0 % above Anvil gas.~~ *superseded 2026-12-16: both readings fell in periods when the L1 price was 0; the L1 charge is not 0 in general (next bullet).*
  - *Verified 2026-12-16 (F09 L1 diagnostic, `py/scripts/diag_f09_l1gas.py [--block N]` and `gg demo budget --live`, read-only `eth_call`s):* **every transaction pays L1 (Sepolia) posting gas on top of L2 execution gas, and its price moves.**
    - Mechanism: `eth_estimateGas` returns execution gas + posterCost / L2 base fee. NodeInterface `0x00000000000000000000000000000000000000C8` `gasEstimateL1Component(to, contractCreation, data)` returns the L1 part alone (arbitrum-docs, "How to estimate gas"). Anvil forks charge none of it.
    - L1 price per calldata byte (ArbGasInfo `getPricesInWei()[1]`): 0 at blocks 165,533,671, 165,788,969, 165,816,341 and 165,819,243, and at 48 of 49 samples every 7,200 blocks back from 165,819,481 (≈ 24 h). A dense scan (every 250 blocks, edges by bisection) finds one spike: **non-zero from block 165,799,004 (ts 1797442673) to 165,809,909 (ts 1797449592), 10,906 blocks ≈ 1.9 h**. It peaked at **85.69 gwei/byte** (block 165,799,750, L1 base fee estimate 5.36 gwei) and decayed in steps 72.9 → 57.0 → 47.7 → 36.6 → 18.1 → 10.1 → 5.4 → 0.
    - At block 165,803,303 (47.70 gwei/byte, 2.98 gwei L1 base fee): a plain transfer has 752,329 L1 gas (`eth_estimateGas` 783,658 in the owner's run); a 36-byte call has 943,199; the CRE band forwarder call (1,156 B) has 2,734,491; the creations have 8.7M–64.3M (OpeningCross 22,833 B: 4,885,513 execution + 64,322,871 L1). L1 gas scales linearly with the price per byte (peak / 165,803,303 = 1.7964 for both price and gas).
    - The plain transfer estimated 24,338 at block 165,819,243 while NodeInterface gave 0 L1 gas there: the 3,338 above 21,000 is not L1. Its origin is not determined, and the budget does not use `eth_estimateGas`.
    - **The 32M per-transaction cap is L2 execution only.** Sources: (1) arbitrum-docs, ArbOS 51 release notes, EIP-7825 section: "a 32 million gas limit (Child chain execution gas, not including parent chain gas) per transaction … Arbitrum chains can customize this value"; (2) arbitrum-docs troubleshooting: "The effective block gas limit (32 million) only accounts for execution gas limit … gas limit corresponding to L1 costs is practically unlimited"; (3) Nitro state transition: the poster cost is charged first (dataGas = posterCost / basefee), then from ArbOS 50 the remaining compute gas is capped at the per-transaction limit. On 46630: ArbOS 61 (`arbOSVersion()` 116), `getMaxTxGasLimit()` = 32,000,000. Chain behaviour: at block 165,799,750, `eth_estimateGas` (with MockUSDC code overridden at the fork address, from an unrelated sender) returned GapguardMarket **103,947,398** (98,985,473 L1) and OpeningCross **121,393,624** (115,551,098 L1) without error; at 165,803,303, 59.7M and 69.8M; BandRegistry 35.8M (owner run). The largest F09 execution gas is 4,885,513 (OpeningCross), 15 % of the cap. The node accepts gas limits above 32M as long as execution stays under it. Not proven by a send (D-019).
  - *Verified 2026-12-17 (F09, owner's testnet run 2026-11-20 + source read):* **a CRE write needs its full gas limit × maxFeePerGas upfront.** The node refused the first band write: "insufficient funds for gas * price + value: address <cre> have 199888420000000 want 200000000000000" = 10,000,000 × 20,000,000 wei. Sources: CRE CLI v1.42.0 (module build info read from `~/.cre/bin/cre` with `strings`: go-ethereum v1.17.4, chainlink/v2 `edb5ba6687a0`); `chainlink` `core/capabilities/fakes/evm_chain.go` `WriteReport` at that commit sets only `auth.GasLimit = input.GasConfig.GasLimit` (the workflow config's `gasLimit`); go-ethereum v1.17.4 `accounts/abi/bind/v2/base.go` `createDynamicTx`: gasTipCap = `SuggestGasTipCap` (0 on 46630), gasFeeCap = tip + 2 × latest base fee (`basefeeWiggleMultiplier = 2`). forge and cast use the same 2 × base fee (+ tip; forge's effective price 10,000,001 wei = base + 1 wei tip, broadcast receipts 2026-12-17) with gas limit = estimate × 1.3.
  - *Owner's deployment, 2026-12-16 (F09, commit `4d11181`; record `deployments/robinhood-testnet.json`, source: forge's broadcast receipts):* deployer `0x450ca57667615ea704d0dC1e0A297C43d79F60be`; **deploy blocks 165,829,361–165,829,571** (25 Deploy transactions + 1 `Schedule live`, all status 1). MockUSDC `0x0445Cd36b8a3ef11bBEc9d2f0E2ef87a5714C6Ad`; FeedTSLA `0x1BbDAB72ee3Dea6b07efc8BB9dFf934d9Fda4EcD`; FeedAMZN `0xdC0d2bEDCC565AbeEE9f09252e7FF414CDCed5F6`; BandRegistry `0x84055902dEF24aA5F02E1752a1C86429e78af3B6`; GapguardOracle `0x3aAE56B37a42106B3cE2A32Cf2F0237bD130d8Ac`; GapguardMarket `0xf282C890136dc91350ca4184953345Ef8e9f56d7`; OpeningCross `0xDD4aae0ad3B885DcfCf71CC133948B94Bb868120`; CrossKeeper `0x89a3e3ae76B06B717bfbbFC2F24Cd2BE64462eba`; ShadowBandRegistry `0x2c46A04e834cE4fe89575066bAbB86D9020Fb83c`. Forwarder: MockKeystoneForwarder `0x0b93082D9b3C7C97fAcd250082899BAcf3af3885`, selector 2032988798112970440. *Verified by the owner's `gg demo verify --chain 46630`:* all 30 checks PASS (9 code hashes, wiring, 3 forwarders, 2 listed assets, 7 shadow assets); output not committed. Public wallet addresses: `deployments/wallets.robinhood-testnet.json`. Explorer links per transaction: `docs/DEMO.md`, Testnet runs.
  - *Learned from the owner's testnet runs, 2026-12-16/17 (F09, receipts in `contracts/broadcast/*/46630/` and `py/demo/runs/testnet/`, read offline):* (1) **L1 price**: no L1 posting gas showed in any run (blocks 165,829,361–166,059,926): every forge and cast step's gasUsed equals the Anvil dry run's to within 12 gas (except where the starting state differed), so the 2026-12-16 spike (block 165,799,004–165,809,909) was not repeated while the demo ran; the L1 price was not read per transaction. Budget and preflight still price live L1 gas, because a spike makes every transaction cost more. (2) **Upfront rule**: the node checks gas limit × maxFeePerGas, not the gas that will be used, before accepting a transaction; a 10M CRE write needs 2e14 wei at a 0.01 gwei base fee although the largest CRE write in the runs used 995,150 gas (≈ 1.0e13 wei). All 294 forge receipts paid 10,000,001 wei per gas; the base fee stayed at 0.01 gwei. (3) Total fees for deploy, fund and the three runs, including the abandoned 2026-11-20 attempt: 526,603,112,819,927 wei ≈ 0.000527 ETH over 318 transactions.
  - *Verified 2026-12-17 (F10 step 1, `py/scripts/diag_f10_public_rpc.py`, read-only, 165 requests, head 166,103,601 at 1797530103):* **public RPC `https://rpc.testnet.chain.robinhood.com`** (source: docs.robinhood.com/chain/connecting, "Public Endpoints" table, RPC row, testnet column, read 2026-12-17; the page says the public endpoints "are available but are rate-limited and not recommended for production use", no numbers; it lists no public JSON-RPC WebSocket).
    - `eth_chainId` 46630. **CORS open:** the preflight (OPTIONS, Origin `http://localhost:3000` or `https://gapguard.vercel.app`, which is someone else's site; ours is `https://gapguard-six.vercel.app`) answers 204 with `access-control-allow-origin: *`, `-methods: POST`, `-headers: content-type`, `-max-age: 600`; POSTs carry `access-control-allow-origin: *`. JSON-RPC batches work (10 → 10).
    - **`eth_getLogs`: no range limit found** up to 4,096,000 blocks ending at the head (BandRegistry, 45 logs back to the deploy). One demo window (freeze → crossEndsAt, 40 min) ≈ 9,200 blocks.
    - **Not an archive node:** `eth_call` at a past block works only ≈ 5,250–6,000 blocks back (≈ 23–26 min; two runs, bisected), then "historical state … is not available". A `cast call --block N` against it must run within ≈ 20 min of block N.
    - Rate limit: no 429 with sequential requests aimed at 5/10/20 req/s for 3 s each; latency-bound at 0.4–1.0 req/s achieved. Latency from this machine (8 samples each, two runs): median 0.9–1.6 s, max 8.4 s.
    - Block rate 3.84–3.85 blocks/s (last 100,000 blocks). Lag latest − finalized 1,304–1,787 s (≈ 22–30 min); `safe` 905–1,317 s (two runs, 3 samples each).
    - Deployment (F09) on it: code at all 9 addresses; BandRegistry windows 90000001–90000004 *(on 2026-12-17; 90000005 was abandoned and 90000006 completed on 2026-12-18)*, all ended, `currentWindow()` not found, phase OPEN; ShadowBandRegistry 8 windows (closureIds 20261218 → 20270205, the first freezing 1797642000) and **no band stored** (`bandFor.updatedAt` = 0 for 7 assets × 8 windows); `market.borrowers()` = b1–b6, the wallets file's borrowers.
    - Locating a window's start block: estimate from the block rate, then 2 `getBlockByNumber` probes reach within 60 s before `freezeStart`.
  - *Verified 2026-12-17 (F10 step 1 (b), `web/scripts/diag-toolchain.sh`):* node v22.23.4 runs `.ts` files directly (type stripping), npm 10.9.9, Bun 1.4.5. npm registry latest: next 16.5.3 (engines node ≥ 20.9.0), react 19.3.1, tailwindcss 4.3.5, vitest 5.1.2, typescript 7.0.2, viem 2.58.14, lighthouse 13.9.0. No system Chrome; Playwright's Chrome for Testing 156.0.8078.4 (`~/.cache/ms-playwright/chromium-1248`) launches headless in WSL, so Lighthouse can run locally with `CHROME_PATH`. `contracts/out` OpeningCross ABI includes CrossMath's `BelowFloor` and `OffTick` errors.
  - *Verified 2026-12-15 (F09 D4, `py/scripts/diag_f09_explorer.py`):* explorer `https://explorer.testnet.chain.robinhood.com` (source: docs.robinhood.com/chain/connecting, Block Explorer row), Blockscout v10.2.6, indexed about 10 blocks behind the RPC head. Links: `/tx/<hash>`, `/address/<addr>`.
  - *Owner, 2026-12-16:* the dev wallet `0x450ca57667615ea704d0dC1e0A297C43d79F60be` holds 0.02 test ETH and one faucet claim (5 TSLA, 5 AMZN); F09 imports it as the `gapguard-dev` keystore (deployer). *Owner, later 2026-12-16:* it now holds 0.03 test ETH.
- **Uniswap CCA** (Continuous Clearing Auction, a uniform-price auction run in continuous time) is live on Ethereum, Unichain, Arbitrum and Base. *Read again 2026-12-29 (developers.uniswap.org, Liquidity Launchpad deployments): also Robinhood Chain and Sepolia.*

## Prior art
- StockShield (ETHGlobal HackMoney 2026): a Uniswap v4 hook that protects tokenized-stock LPs from gaps and toxic flow. It covers the trading side, not lending.

## Sources
- https://theblock.co/news/defi/2026-09-25-aave-v4-on-base-adds-coinbase-tokenized-stocks-as-collateral-for-usdc-loans-416372
- https://www.ccn.com/news/crypto/aave-tokenized-stocks-usdc-collateral-base/
- https://en.cryptonomist.ch/2026/09/25/coinbase-tokenized-stocks-collateral/
- https://cryptoslate.com/aave-stock-token-loans-expose-usdc-lenders-to-weekend-price-gap/
- https://aave.com/docs/aave-v4 · https://aave.com/blog/aave-v4-risk-isolation · https://aave.com/docs/aave-v4/getting-started/graphql
- https://www.hokanews.com/2026/10/morpho-adds-robinhood-stock-tokens-as.html · https://crypto.news/robinhood-chain-1-14b-tvl-morpho-stock-token-loans/
- https://chain.link/blog/introducing-chainlink-24-7 · https://docs.chain.link/data-streams/rwa-streams/24-5-us-equities-user-guide
- https://www.coinperps.com/learn/hyperliquid-hip-3-statistics · https://www.dwellir.com/docs/hyperliquid/meta-and-asset-ctxs · https://docs.chainstack.com/reference/hyperliquid-info-candle-snapshot
- https://cryptobriefing.com/base-tokenized-stocks-5-billion-dex-volume/
- https://docs.pyth.network/price-feeds/use-historical-price-data · https://docs.pyth.network/price-feeds/core/upgrade/preparing
- https://governancebeat.cooley.com/24-hour-trading-nasdaqs-faqs-and-secs-roundtable/
- https://alchemy.com/pricing · https://www.alchemy.com/rpc/base
- https://docs.chain.link/cre/reference/cli/workflow · https://docs.chain.link/cre/getting-started/cli-installation/macos-linux
- https://robinhood.com/us/en/support/articles/robinhood-chain-mainnet/ · https://docs.robinhood.com/chain/contracts
- F01 diagnostics and REPORT: `research/spike/scripts/diag_*.py`, `research/spike/REPORT.md` (2026-12-04)
- https://github.com/aave/aave-v4 (commit c1856d5, `src/spoke/interfaces/ISpoke.sol`) · https://sourcify.dev (SpokeInstance, chain 8453)
- https://docs.robinhood.com/chain/connecting (testnet explorer, F09 D4) · F09 diagnostics `py/scripts/diag_f09_*.py` (outputs in `py/data/raw/diag/`, gitignored)
- https://docs.uniswap.org/contracts/liquidity-launchpad/CCA · https://ethglobal.com/showcase/stockshield-eth-2wuvy
- Read 2026-12-29: https://docs.base.org/specifications/b20/tokenized-stocks · https://docs.chain.link/data-feeds/tokenized-equity-feeds/coinbase · https://reference-data-directory.vercel.app/feeds-ethereum-mainnet-base-1.json · https://aave.com/docs/aave-v4/positions/liquidations · https://github.com/morpho-org/morpho-blue · https://docs.morpho.org/learn/concepts/oracle/ · https://docs.morpho.org/learn/concepts/blue/liquidation/ · https://docs.morpho.org/developers/contracts/addresses/ · https://docs.chain.link/cre/guides/operations/deploying-workflows
