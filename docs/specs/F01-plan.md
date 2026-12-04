# F01 — Validation spike: implementation plan

## Amendments (owner review, 2026-12-04)
1. C1 writes this plan with this section and commits it; the build continues straight into C2 without stopping.
2. No hardcoded run dates. S4 uses the last Sunday 19:55 ET before the run and the Wednesday 12:00 ET before that. S6 uses the last three closures before the run, plus Thanksgiving `2026-11-25_2026-11-27` if it is not among them. Both are computed in `timeutil` and unit-tested with a fixed "now".
3. S5 n is pinned before any data: n = the number of distinct closures with at least one (ticker, closure) pair; the pooled Pearson corr is over all pairs. Exactly one verdict is printed, with the pair count alongside. No dual-verdict branch.
4. CRE: only read-only commands are run. If `cre account access` is interactive or could submit anything, it is not run, and deploy access is recorded as "requested, pending (owner, 2026-12-04)".
5. Wherever this plan says "only if the owner approves" (the R1 log fallback), the build stops at that point and reports instead of proceeding.

## Context
F01 (`docs/specs/F01.md`) answers six questions with real data before any architecture exists: how large closure gaps are, whether 24/7 HIP-3 signals see them coming, whether liquidations can execute at reopen, whether the Base oracle freeze matches Fri 20:00 → Sun 20:00 ET, whether the free tooling works, and whether a block-addressed record of every position at every closure since launch can be built for free. It ends with the pre-registered D-003 verdict (§6) and starts the snapshot record for F08.

This plan changes no definition, threshold or decision rule in the spec. Where the spec has to be interpreted, the plan says so and the build logs it under "Deviations / interpretations" in REPORT.

Plan date: 2026-12-04 (Friday). Branch `f01-validation-spike`, clean, 2 commits ahead of root. Local tools verified: uv 0.13.12, Python 3.14.4, anvil/cast 1.8.7, cre present at `~/.cre/bin/cre`. `.env` has BASE_RPC_URL, RH_TESTNET_RPC_URL, DEV_WALLET_ADDRESS, PYTH_API_KEY (unused). `.gitignore` already ignores `research/spike/data/raw/`, `.env`, `.venv/`.

### Facts found while planning (read-only, need confirming in the build)
- `aave/aave-v4` `main` @ `c1856d565a7b63b7c7e75a2797064eb981af15f4` (2026-11-11), `src/spoke/interfaces/ISpoke.sol`:
  - `getUserAccountData(address) → UserAccountData{riskPremium, avgCollateralFactor (WAD), healthFactor (WAD), totalCollateralValue, totalDebtValueRay (Value × RAY), activeCollateralCount, borrowCount}`. **The spec says `totalDebtValue` and `borrowedCount`.** The names differ and debt is RAY-scaled. This is a naming and units deviation: log it, do not adapt silently.
  - Per-user: `getUserSuppliedAssets(reserveId,user)`, `getUserDebt(reserveId,user) → (drawn, premium)`, `getUserTotalDebt(reserveId,user)`, `getUserPosition(reserveId,user)` (holds the per-position `dynamicConfigKey`), `getUserReserveStatus`.
  - Per-reserve: `getReserveCount()`, `getReserve(id) → {underlying, hub, assetId, decimals, collateralRisk, flags, dynamicConfigKey}`, `getReserveConfig(id)`, `getDynamicReserveConfig(id, key) → {collateralFactor, maxLiquidationBonus, liquidationFee}`, `getReserveSuppliedAssets(id)`, `getReserveTotalDebt(id)`, `getReserveDebt(id)`, `getLiquidationConfig() → {targetHealthFactor, healthFactorForMaxBonus, liquidationBonusFactor}`, `getLiquidationBonus(id,user,hf)`, `ORACLE()`.
  - `IAaveOracle.getReserveSource(id)`, `IPriceOracle.getReservePrice(id)` and `decimals()`.
  - **`IPriceFeed` (the price-source interface) requires only `decimals()`, `description()` and `latestAnswer()`. It does not require `latestRoundData`/`updatedAt`.** S6 must probe for AggregatorV3 support rather than assume it (see R4).

---

## 1. Project layout (`research/spike/`, uv project `gapguard-spike`)

```
research/spike/
  pyproject.toml        requires-python >=3.12; deps: httpx, pandas, numpy, scipy, matplotlib,
                        yfinance, eth-abi, eth-utils (keccak), python-dotenv, tzdata; dev: pytest
                        [project.scripts] spike = "spike.cli:main"
  README.md             run instructions, env vars, cache behaviour, offline mode, snapshot command
  config/addresses.json every address as {address, chain, source, verified_block, status}
  config/abi/           minimal JSON ABIs (ISpoke subset, IAaveOracle, IPriceFeed, AggregatorV3,
                        Multicall3, ERC20, quoters/factories), each with a header naming the source
  scripts/diag_*.py     one diagnostic per external dependency (§8)
  src/spike/
    config.py      paths, env loading (never prints secrets), constants (tickers, κ, sizes, CU table)
    http.py        polite cached client: per-host token bucket, retry/backoff on 429/5xx/timeouts,
                   disk cache keyed by sha256(method+url+body) in data/raw/cache/, --offline =
                   cache-only (a miss raises OfflineMiss), request counters per host
    pagination.py  generic cursor loop (stops on empty next, raises on a repeated cursor, page cap)
    timeutil.py    ET↔UTC (zoneinfo America/New_York), trading-calendar → closures, closure types,
                   expected freeze window, the four boundaries, session classifier
    gaps.py        S1: price fetch (yfinance → Stooq fallback), split sanity, gaps.csv, summaries
    thresholds.py  pure defs: d_liq, d_bad, loss, LIF, stalled; S2 exposure tables; basket check
    decision.py    pure §6 verdict from (A_i, A_ii, corr, n), with INCONCLUSIVE checked first
    hl.py          S5 + S8 candles: perpDexs/meta discovery, candleSnapshot, reference-price
                   selection, 1m/5m merge + dedupe, l2Book capture, signal metrics (Pearson,
                   Spearman, OLS, RMSE, sign hit-rate, discovery-bound flags)
    aave_api.py    GraphQL client: introspection, typed operations, paged fetchers, raw page saves
    census.py      S3: user sets A/H/U, |H\A|, b0/b1 bracket, API vs chain comparison, aggregate
                   reconciliation, liquidation classification, config-change history, position_key
    chain/rpc.py        JSON-RPC over http.py (batch-free, one call per request), block header cache
    chain/multicall.py  Multicall3 aggregate3 encode/decode, adaptive chunking, allowFailure=true
    chain/blocks.py     block-by-timestamp search (§5), Denim anchor, result cache
    depth.py       S4: pool discovery, quoter eth_calls, slippage, stalled flag
    oracle.py      S6: price-source probing, hourly sampling, freeze start/end detection
    rh_testnet.py  S7: chain id, candidate token checks, Blockscout deployer + faucet transfers
    logprobe.py    S7: the ONLY module containing eth_getLogs; range ladder + cap search
    infra.py       S7: archive check, anvil fork smoke test, CRE command capture
    snapshot.py    S8: points, writer (idempotent, atomic), sidecars, candles/book/API capture
    charts.py      the four PNGs (title, axis units, source, date range on each)
    report.py      REPORT.md from derived CSVs + verdict; S7 checklist; S8 inventory
    cli.py         `spike <s1..s8|all|snapshot> [--offline]`, snapshot flags per spec
  tests/            unit tests, fixtures under tests/fixtures/ (no network; http.py is monkeypatched
                    to raise if touched)
  data/             derived CSV/JSON (committed); data/raw/ (gitignored: cache, raw API pages,
                    per-address data, diag output)
  data/snapshots/   positions/, hip3/, hip3_book/, api/ (committed)
  charts/           01_gap_hist.png 02_signal_scatter.png 03_exit_depth.png 04_oracle_freeze.png
  REPORT.md
```

Rate limits enforced in `http.py` (host → max rate): Alchemy 10 req/s; each public RPC 1 req/s; api.hyperliquid.xyz 1 req/s; api.v4.aave.com 2 req/s; Blockscout (Base, RH testnet) 1 req/s; Yahoo/Stooq 1 req/s. Backoff: exponential 1→32 s with jitter, max 6 tries, honour `Retry-After`.

---

## 2. Tests first (acceptance criterion 1)

Each module's tests are written and fail before the module is written. Fixtures are small hand-made or trimmed real responses, committed under `tests/fixtures/`.

| AC1 item | Test file | Fixtures |
|---|---|---|
| Closure detection: weekend, long weekend, Thanksgiving midweek, plus the expected freeze window | `test_timeutil.py` | synthetic trading-day lists (2026 Nov–Dec incl. 11-26 holiday, 12-25 holiday; a Good Friday week) |
| Boundaries in UTC: Thanksgiving `2026-11-25_2026-11-27` → freeze Thu 01:00, pre_resume Fri 00:55, post_resume Fri 02:00, post_open Fri 15:30; DST `2026-10-30_2026-11-02` → freeze Sat 00:00, pre_resume Mon 00:55; Christmas `2026-12-24_2026-12-28` (synthetic) → freeze Fri 01:00, pre_resume Mon 00:55 | `test_timeutil.py` | none (pure) |
| ET→UTC across DST: Fri 20:00 ET → Sat 00:00 UTC (July), Sat 01:00 UTC (December) | `test_timeutil.py` | none |
| Split sanity | `test_gaps.py` | `prices_nvda_split_ok.csv` (adjusted, 2024-06-03..14) passes; `prices_nvda_split_raw.csv` (unadjusted ×10 jump) fails the `|g|>50%` check |
| `d_liq`, `d_bad`, `loss`; H=1.05, b=0.05: MSFT c=0.79 → d_bad 0.21, NVDA 0.70 → 0.30, TSLA 0.65 → 0.35 (to 1e-9) | `test_thresholds.py` | none |
| Morpho LIF to 4 dp: 0.625 → 1.1268, 0.77 → 1.0741 | `test_thresholds.py` | none |
| HIP-3 candle selection at boundaries (last candle whose close time ≤ target, the exact-equality case, a gap in candles, resolution/time-error recorded) and the 1m merge (dedupe by open time, newer wins, sorted, idempotent) | `test_hl.py` | `hl_candles_1h.json`, `hl_candles_1m_a.json`, `hl_candles_1m_b.json` (overlapping) in the real candleSnapshot shape (`t,T,s,i,o,c,h,l,v,n`) |
| Block search on a fake chain, 2 s → 200 ms with 5 blocks per timestamp: returns the first block with ts ≥ T (T before switch, at switch, after switch, T inside a 5-block same-second run, T exactly on a timestamp, T = head ts, T > head raises) | `test_blocks.py` | `FakeChain` class in the test (no file) |
| Pagination stops when `pageInfo.next` is empty and never repeats a cursor (also raises on a repeated cursor, respects page cap) | `test_pagination.py` | `pages_activities_3.json` (3 pages, last with null next), `pages_loop.json` (cursor repeats) |
| User-set union and the `|H\A|` report | `test_census.py` | small lists of mixed-case addresses |
| `position_key` stable and case-insensitive | `test_census.py` | none |
| Liquidation session classifier (`closure`, `post_resume`, `post_open`, `weekday`, edges at exact boundary times, DST weekend, Thanksgiving) | `test_census.py` | timestamps list |
| Log-probe range search on a fake provider capped at 2,000 blocks returns 2,000 (and the 2-consecutive-errors stop rule) | `test_logprobe.py` | `FakeLogProvider` in the test |
| Snapshot writer idempotent: a second run writes 0 files | `test_snapshot.py` | tmp dir, fake chain reader returning canned multicall results |

Extra cheap tests (not in AC1, but protect the verdict): `test_decision.py` (verdict table order, INCONCLUSIVE first, boundary values 0.5/0.7/n=30); `test_multicall.py` (aggregate3 encode/decode round-trip, against a captured real return blob in `multicall_aggregate3_return.hex`); `test_http.py` (offline mode raises on a miss, cache hit returns without I/O).

---

## 3. Steps S1–S8

All times are computed in `timeutil` and stored in UTC. Every on-chain read records `block` and `block_ts`.

### S1 — Historical closure gaps
- Source: `yfinance.download(tickers, start="2015-01-01", end=<today+1>, auto_adjust=False, actions=False, interval="1d")`, one ticker per call. Use `Open` and `Close` (split-adjusted, not dividend-adjusted).
- Cache: `data/raw/prices/yahoo_<TICKER>.csv` plus `fetched_at`. Re-use if it exists (the `--refresh` flag forces a re-fetch).
- Fallback: Stooq `https://stooq.com/q/d/l/?s=<ticker>.us&i=d` → `data/raw/prices/stooq_<TICKER>.csv`. Run the same sanity test. Record the source in REPORT.
- Calendar: trading days are the union of dates across the 7 tickers. Assert that every ticker has every union date (a mismatch is logged). Today's bar is used only if Open exists.
- Closures: consecutive trading days with `(d_next − d_prev).days ≥ 2`. WEEKEND = Fri→Mon. LONG = more than 2 non-trading days. MIDWEEK = otherwise.
- Rate: 1 req/s, 7 requests.
- Outputs: `data/gaps.csv`, `data/gap_summary.csv` (n, σ, P1, P5, P95, P99, min, max, worst-5 with dates), the count of closures with ≥4 of 7 at g ≤ −5%, and `charts/01_gap_hist.png` (lines at −d_liq(1.05) and −d_bad(1.05,c,b) per ticker, with c and b from S3 or labelled illustrative).

### S2 — Threshold exposure
- Pure computation over `gaps.csv`. H ∈ {1.00, 1.05, 1.10, 1.25} × ticker, giving share d≥d_liq, share d≥d_bad, and mean loss when there is bad debt.
- c = the latest `getDynamicReserveConfig(id, getReserve(id).dynamicConfigKey).collateralFactor`. b = `maxLiquidationBonus`, converted from its on-chain units (diag prints the raw value; the unit is taken from the NatSpec at the pinned commit). Both are read at S3's `b1` and stored in `data/aave_reserves.csv`. If unavailable, use published CFs and b=0.05, labelled "illustrative".
- Basket check: an equal-weight (by value at the freeze) 7-stock position at H=1.05, evaluated per closure where all 7 have a gap.
  - Basket gap: `g_B = mean_i(g_i)`, with `d = max(0, −g_B)`.
  - Equal value weights make the HF's CF term `c̄ = mean_i(c_i)`, and `b̄ = mean_i(b_i)`.
  - Basket loss = `loss(d, 1.05, c̄, b̄)`. Report the worst loss and its closure.
  - **Interpretation, logged:** the spec doesn't define the basket's c and b, so this is the closest faithful reading.
- Outputs: `data/threshold_exposure.csv` and a REPORT table.

### S3 — Exposure and census (API first, chain-verified)
See §4 for the API sub-plan. Outputs: `data/aave_reserves.csv`, `data/exposure_summary.csv`, `data/census_crosscheck.csv`, `data/liquidations_by_session.csv`, `data/config_changes.csv`. Per-address data goes only to `data/raw/aave/`.

### S4 — Exit depth at reopen
- Addresses from official docs, each recorded in `addresses.json` with its URL:
  - Uniswap v3 Factory + QuoterV2, and v4 PoolManager + StateView + V4Quoter, from `docs.uniswap.org/contracts/v3/reference/deployments/base-deployments` and the v4 deployments page.
  - Aerodrome classic PoolFactory + Router, and Slipstream CLFactory + QuoterV2, from `aerodrome.finance/docs` / `github.com/aerodrome-finance/{contracts,slipstream}` deployment lists.
  - Cross-check pools against base.org/stocks.
  - USDC = the Aave USDC reserve's `underlying` (source of truth), cross-checked with Circle's Base address.
  - Each address gets an `eth_getCode` check and `verified_block`.
- Pool discovery (eth_call only):
  - v3: `getPool(token, USDC, fee)` for fee ∈ {100, 500, 3000, 10000}.
  - Slipstream: `getPool(a, b, tickSpacing)` for ts ∈ {1, 50, 100, 200, 2000}.
  - classic: `getPool(a, b, stable)` for both values.
  - v4: `StateView.getSlot0(poolId)` for PoolKeys built from common (fee, tickSpacing) pairs with `hooks=0`. Hooked v4 pools can't be found without logs, so that is recorded as a limitation.
  - Keep pools with non-zero liquidity at the block.
- Blocks (amendment 2): the last Sunday 19:55 ET before the run and the Wednesday 12:00 ET before that, computed by `timeutil.s4_points(now)`, via §5.
- Quotes: amount_in for $100 = 100 / oracle price at that block (from S3's AaveOracle). ref = out/amount_in. For X ∈ {50k, 250k, 1M}: amount_in = X/ref, slippage = 1 − (out/amount_in)/ref. Calls are `quoteExactInputSingle` (v3/Slipstream/v4) and `getAmountsOut` (classic), all as `eth_call` at the block. If there is no direct USDC pool, use the best 2-hop route via WETH (or cbBTC) with `quoteExactInput` path, flagged `route=2hop`.
- stalled = slippage > b − κ (κ = 0.005, configurable).
- Cost: ~7 tokens × ~4 venues × 4 sizes × 2 blocks ≈ 224 eth_calls (multicall-batched where the quoter is view-compatible).
- Outputs: `data/exit_depth.csv` (token, venue, pool, route, block, block_ts, size, out, slippage, b, stalled) and `charts/03_exit_depth.png`.

### S5 — Signal quality (HIP-3)
- `POST https://api.hyperliquid.xyz/info` with:
  - `{"type":"perpDexs"}`
  - `{"type":"meta","dex":"xyz"}`, mapping the 7 tickers to coin names. If one is missing, query `meta` for the other dexs and record the choice.
  - `{"type":"candleSnapshot","req":{"coin":<coin>,"interval":"1h"|"4h","startTime":<ms>,"endTime":<now ms>}}`. startTime is 0 for 4h and now−210d for 1h.
- Cache: `data/raw/hl/{perpDexs,meta_<dex>}.json` and `data/raw/hl/candles_<coin>_<interval>.json` (merged across runs, dedupe by `t`).
- Rate: 1 req/s, about 2 + 7×2 = 16 requests.
- Reference prices: for each closure since listing, HL_close / HL_freeze / HL_resume / HL_open = close of the last candle with close time ≤ target. The close-time convention (`T` vs `t+interval`) is fixed from the diag. Prefer 1h, else 4h. Record the resolution and time error per price.
- Metrics per §4, per ticker and pooled.
- **n (amendment 3, pinned before data):** n = the number of distinct closures with at least one (ticker, closure) pair; the pooled Pearson corr is over all pairs. One verdict is printed, with the pair count alongside.
- Outputs: `data/hl_closures.csv`, `data/signal_metrics.csv`, `charts/02_signal_scatter.png`.

### S6 — Oracle ground truth
- Sources: `AaveOracle.getReserveSource(reserveId)` for each c-token (from S3). Probe each source (§9 R4).
- Closures (amendment 2): the last three closures before the run, plus Thanksgiving `2026-11-25_2026-11-27` if not among them, computed by `timeutil.s6_closures(closures, now)`. Sample hourly from 18:00 ET on d_prev to 10:00 ET on d_next (~170 sample times).
- Per sample: §5 block search, then one Multicall3 reading `latestRoundData()` (or `latestAnswer()` plus whatever freshness getter exists) on all 7 sources, plus `AaveOracle.getReservePrice` as a cross-check. That is 171 eth_calls plus the block searches.
- Freeze detection: observed freeze start = the max `updatedAt` before the long constant stretch. Observed end = the first `updatedAt` after it. Compare with the expected 20:00 ET and resume-day 20:00 ET. Reopen jump % = answer after / answer before − 1. `updatedAt` gives exact times, so hourly sampling is enough to bracket.
- Outputs: `data/oracle_freeze.csv` (token, block, ts, answer, updatedAt, session), `data/oracle_freeze_summary.csv`, `charts/04_oracle_freeze.png`.

### S7 — Infrastructure checks
- Archive: `eth_call` Multicall3 `getEthBalance(USDC)` (any cheap view) at a block ≥ 31 days old, then `getBlockNumber()` at the same block. Record success.
- Fork:
  - `anvil --fork-url $BASE_RPC_URL --fork-block-number <S6 block> --port 8547` (subprocess, the URL is passed via env and never echoed).
  - Read one source's `latestRoundData` on the fork and directly, then compare.
  - Kill anvil.
- CRE:
  - `cre version`, `cre whoami`, `cre workflow supported-chains --output json` → `data/cre_supported_chains.json`.
  - On "unknown command", store the exact stderr plus `cre --help`/`cre workflow --help` output and the closest equivalent.
  - Record presence of 46630, Base Sepolia, Arbitrum Sepolia, Ethereum Sepolia. Deploy access (amendment 4): `cre account access` is run only if it is read-only. Otherwise deploy access is recorded as "requested, pending (owner, 2026-12-04)".
  - Not logged in → record it. No accounts are created.
- RH testnet and wide log ranges: see §6.
- Pyth: record "skipped (D-005)".

### S8 — Position snapshots
See §7.

---

## 4. Aave API sub-plan (S3)

**4.1 Introspection first.**
- Send the standard `IntrospectionQuery` (full `__schema`) to `https://api.v4.aave.com/graphql` and save it to `data/raw/aave/schema.json`.
- `aave_api.py` builds a summary (`data/raw/aave/schema_summary.txt`): every `Query` field with its args, the input object types expanded two levels, and the return types for `chains`, `hubs`, `spokes`, `reserves`, `reserveHolders`, `activities`, `userPositions`, `userSupplies`, `userBorrows`, plus the `PageInfo` shape.
- Operations are written **after** reading that summary. Their names and fields below are the expected shapes from the docs. Wherever the schema differs, the schema wins and the difference is logged (R1).

**4.2 Operations** (as `.graphql` strings in `aave_api.py`; field selections finalised from the schema):
```graphql
query Spokes($chainId: ChainId!) { spokes(request: {query: {chainIds: [$chainId]}}) { address name chain { chainId } hub { address name } } }

query Reserves($spoke: Address!, $chainId: ChainId!) {
  reserves(request: {query: {spoke: {address: $spoke, chainId: $chainId}}}) {
    id reserveId underlying { address symbol decimals }
    settings { collateralFactor maxLiquidationBonus liquidationFee supplyCap borrowCap dynamicConfigKey priceSource }
    summary { supplied { amount usd } borrowed { amount usd } }
  } }

query ReserveHolders($reserveId: ReserveId!, $filter: ReserveHolderFilter!, $cursor: Cursor) {
  reserveHolders(request: {reserve: {reserveId: $reserveId}, filter: $filter, pageSize: FIFTY, cursor: $cursor}) {
    items { user amount { amount usd } } pageInfo { next prev } } }

query Activities($spoke: Address!, $chainId: ChainId!, $cursor: Cursor) {
  activities(request: {query: {spoke: {address: $spoke, chainId: $chainId}}, pageSize: FIFTY, cursor: $cursor}) {
    items { __typename id user timestamp txHash ... on LiquidatedActivity { collateral { ... } debtRepaid { amount usd } } ... }
    pageInfo { next prev } } }

query UserPositions($user: Address!, $chainId: ChainId!) { userPositions(request: {user: $user, filter: {chainIds: [$chainId]}}) { spoke { address } healthFactor totalCollateral { usd } totalDebt { usd } ... } }
query UserSupplies($user: Address!, $spoke: Address!, $chainId: ChainId!) { userSupplies(request: {query: {userSpoke: {user: $user, spoke: {address: $spoke, chainId: $chainId}}}}) { reserve { reserveId } principal { amount } withdrawable { amount usd } isCollateral } }
query UserBorrows(...same selector...) { userBorrows(...) { reserve { reserveId } debt { amount usd } } }
```
- Discovery:
  - Every spoke on 8453.
  - For each spoke, its reserves. Keep spokes holding any of the 7 tokens, matched by underlying symbol, then by base.org/stocks address.
  - Every hub those spokes attach to.
  - Raw responses → `data/raw/aave/{spokes,reserves_<spoke>}.json`.

**4.3 Pagination loop** (`pagination.py`, shared by `reserveHolders` and `activities`):
- `cursor=None; seen=set()`, then loop: fetch → save the raw page to `data/raw/aave/<op>/<key>/page_<NNNN>.json` → yield items → `next = pageInfo.next`. Stop if `next` is falsy. Raise `RepeatedCursor` if `next in seen`. Raise at a configurable `max_pages` (default 10,000).
- Resume: on restart, replay saved pages from disk and continue from the last saved `next`.
- `activities` has no types filter (all types), paged to the end. Record item count, earliest and latest timestamps, and counts per `__typename`. If the earliest is later than 2026-09-25 + 1 day, raise R2.

**4.4 User sets.** A = distinct lower-cased `user` over the activities of every relevant spoke. H = union of `reserveHolders` SUPPLIED for the 7 collateral reserves and BORROWED for USDC. U = A ∪ H. Report |A|, |H|, |H\A| (the H\A list goes to raw only).

**4.5 Bracketed position read.**
- `b0 = eth_blockNumber` (with ts).
- Per user in U: `userPositions` filtered to the spoke, `userSupplies`, `userBorrows`. That is 3|U| requests at 2 req/s, cached per user under `data/raw/aave/users/<position_key>.json`, so the read is resumable. **Time estimate printed first.** If 3|U|/2 s exceeds 3 h, stop and report (R1b).
- Then `b1`. Users with any activity timestamp in [ts(b0), ts(b1)] are flagged `moved_during_read` and excluded from the difference stats (count reported).

**4.6 On-chain cross-check at `b1`** (Multicall3 `aggregate3`, `allowFailure=true`):
- Per user: `getUserAccountData(user)`, plus for each reserve id in the spoke `getUserSuppliedAssets(id,user)` and `getUserTotalDebt(id,user)`.
- Per reserve: `getReserve`, `getDynamicReserveConfig(id, key)`, `getReserveSuppliedAssets`, `getReserveTotalDebt`, `ORACLE().getReservePrice(id)`, `getReserveSource(id)`. Also `getLiquidationConfig()`.
- **ABI source:** minimal ABI hand-extracted from `aave/aave-v4@c1856d5:src/spoke/interfaces/{ISpoke,IAaveOracle,IPriceOracle,IPriceFeed}.sol`. Before use, diag compares it with the deployed contract's verified ABI from Sourcify (`https://sourcify.dev/server/v2/contract/8453/<spoke>?fields=abi`), falling back to Blockscout `GET /api/v2/smart-contracts/<spoke>`. Selector mismatches → the deployed ABI wins, plus a deviation entry.
- Multicall3 `0xcA11bde05977b3631167028862bE2a173976CA11`: verify `eth_getCode` is non-empty and `getBlockNumber()` returns the queried block. Source: multicall3.com / github.com/mds1/multicall.
- Chunking: start at 50 users per call (~1 + 2R subcalls each). Halve on an out-of-gas or size error. The size is persisted.
- Compare per position: HF, total debt (USD, normalising RAY/Value units), total collateral (USD). Report median and P95 relative difference and the count > 1% → `data/census_crosscheck.csv`.

**4.7 Aggregates.** Σ on-chain user USDC debt vs `getReserveTotalDebt(USDC)` vs the API `borrowed`. Same for supplied per collateral token. More than 1% apart → Deviation.

**4.8 History.**
- Liquidations from activities. Class precedence: `closure` [freeze, resume) → `post_resume` [resume, +3h) → `post_open` [09:30 ET d_next, +3h) → `weekday`. Hours of exposure per class are computed over [launch, run time]. Count and USD repaid per class, and per hour.
- Config changes: from activities if the schema exposes them. Otherwise, with no logs: for each reserve, read `getReserve(id).dynamicConfigKey` at head, and for each key k ≤ latest read `getDynamicReserveConfig(id,k)`. Find the first block where `dynamicConfigKey ≥ k` by binary search on archive eth_call (≈ 26 calls per change). Timestamp from the block → `data/config_changes.csv`.

---

## 5. Block-by-timestamp search (`chain/blocks.py`)
- Contract: `block_at(T)` = the first block with `timestamp ≥ T`. Raises if T > head ts.
- Header cache: `data/raw/blocks/headers.json` (number → ts), result cache `data/raw/blocks/at_ts.json` (T → block). Both are used by S4, S6, S8 and the S7 deploy search.
- Seeding only: piecewise-linear interpolation between the nearest cached anchors on each side of T. At start the anchors are genesis-free: head, plus the Denim anchor once found. Rates 2 s and 0.2 s seed an anchor when only one side is known. **No result depends on the rate.**
- Search:
  1. Guess g from the seed.
  2. Gallop: if ts(g) ≥ T, step down by 2^k until ts(lo) < T; else step up until ts(hi) ≥ T (clamped to [0, head]).
  3. Bisect on the invariant `ts(lo) < T ≤ ts(hi)` until `hi = lo + 1`.
  4. Return `hi`.

  With 5 blocks per second after Denim, this lower-bound bisection returns the first of the same-second blocks.
- Denim anchor: find the switch block by bisection on the predicate `ts(n+50) − ts(n) < 50` (≈ 28 header reads, once, cached). Record the observed switch block and its ts. If it isn't 2026-11-05 18:00 UTC (±1 block-second), that is a Deviation.
- Boundary blocks: each closure boundary (freeze 20:00 ET d_prev, pre_resume 19:55 ET resume day, post_resume 21:00 ET resume day, post_open 10:30 ET d_next) → UTC in `timeutil` → `block_at`. S6 hourly samples and S8 daily 21:00 UTC points use the same function.
- Cost: ≈ 12–20 `eth_getBlockByNumber(n,false)` per uncached T.

---

## 6. S7 sub-plans

### 6.1 Robinhood Chain testnet tokens (`rh_testnet.py`)
1. `eth_chainId` on `RH_TESTNET_RPC_URL` == 46630.
2. For each candidate (TSLA, AMZN, AMD, PLTR, NFLX from spec §S7): `eth_getCode` (length, keccak), plus `name()`, `symbol()`, `decimals()`, `totalSupply()` via eth_call at a recorded block.
3. Deployer: `GET https://explorer.testnet.chain.robinhood.com/api/v2/addresses/<addr>` → `creator_address_hash`, `creation_tx_hash` (raw saved).
4. Ground truth: `GET .../api/v2/addresses/<DEV_WALLET_ADDRESS>/token-transfers` (paged via `next_page_params`). Faucet transfers are inbound transfers to the dev wallet. Their token addresses and the sender (faucet) are recorded.
5. Status:
   - `verified-faucet`: the token appears in faucet transfers to the dev wallet.
   - `verified-deployer`: has code, and its deployer equals the deployer of a `verified-faucet` token.
   - `candidate`: has code, no link.
   - `rejected`: no code.

   Tokens received from the faucet that aren't in the candidate list are added as `verified-faucet`.
6. Balances: `eth_getBalance(dev)` plus `balanceOf(dev)` per verified token. REPORT says "dev wallet" and does not print the address.
7. F00 rejected addresses: CONTEXT.md holds only truncated forms (`0x12f190a9…bF54`, `0x322F0929…3b2d`), so per spec they are **not** added to addresses.json. REPORT notes that.
8. Other lending deployments: Blockscout `GET .../api/v2/search?q=Aave`, `q=Edel`, `q=Morpho`, `q=Stock`. Names and addresses only, unverified, in REPORT (input to O-02/O-03).
- Politeness: 1 req/s, about 20 requests.

### 6.2 Wide log-range probe (`logprobe.py`, the only `eth_getLogs`)
- Target: the equities spoke from S3. Its deployment block comes from bisection on `eth_getCode(spoke, n) != "0x"` over [0, head] (≈ 28 archive calls, cached).
- Sources: `BASE_RPC_URL` (Alchemy), `https://mainnet.base.org`, `https://base-rpc.publicnode.com`, `https://base.drpc.org`, `https://base.llamarpc.com`, `https://1rpc.io/base`.
- Ladder: sizes 10, 100, 1k, 10k, 100k, 1M. Each is tried (a) from the deployment block and (b) ending at head−20. Filter `{address: spoke, fromBlock, toBlock}`. For each: ok/error, error text (truncated 300 chars), latency, log count.
- Cap search: after the ladder, bisect between the largest success and smallest failure (≤ 10 extra calls, integer blocks) to find the exact cap. This is the function tested with the 2,000-block fake provider.
- Stop rule: 2 consecutive errors at the same size → stop that source.
- Correctness: one 10-block window holding at least one spoke log (block found from S3 activities' txHash via `eth_getTransactionReceipt`). Each source's result is compared with Alchemy's as the set of (blockNumber, txHash, logIndex, topics, data).
- Politeness: ≤ 1 req/s per public endpoint, ≤ 10 req/s Alchemy. No historical loop over 10-block windows.
- Non-RPC:
  - Blockscout `GET https://base.blockscout.com/api/v2/addresses/<spoke>/logs` (paged): items per page and the oldest block reached, at 1 req/s up to 300 pages. If deployment isn't reached, extrapolate the pages needed from block density.
  - `alchemy_getAssetTransfers` `{fromBlock: deploy, toBlock: latest, contractAddresses: [one c-token], category: ["erc20"], maxCount: "0x3e8", order: "asc"}`, paged on `pageKey`: page count and coverage (first block ≤ deploy + small).
- Subgraph: record "no Aave V4 subgraph in aave/protocol-subgraphs as of 2026-12-04". No account.
- Output: `data/log_sources.csv` (source, mode, size, ok, err, latency_ms, n_logs, correct). REPORT names the cheapest full-coverage source and `ceil((head − deploy)/cap)` requests (≈ 432,000 blocks/day post-Denim).

---

## 7. S8 design (`snapshot.py`)
- Points:
  - Every closure whose `d_prev` ≥ launch (2026-09-25, or the earliest activity date if earlier) × {freeze, pre_resume, post_resume, post_open}.
  - Daily 21:00 UTC from launch.
  - Only times ≤ head ts, and only blocks ≥ the spoke deployment block (earlier → skipped with reason).
  - As of 2026-12-04: 11 closures (10 weekends + Thanksgiving) × 4 = 44, plus ~70 daily ≈ 114 points.
- Layout under `--out` (default `research/spike/data/snapshots/`):
  - `positions/<UTC date>_<kind>_<block>.csv`: `position_key, coll_<T>_raw, coll_<T>_usd (×7), debt_usdc, hf, avg_cf`. Only rows with collateral or debt > 0. No addresses.
  - `positions/<UTC date>_<kind>_<block>.json`: block, block_ts, oracle prices (7), |U|, source `archive-eth_call`, git commit (+ dirty flag), spike version, chunk size, request/CU counts.
  - `hip3/<closure_id>_1m.csv.gz`, `hip3/<closure_id>_5m.csv.gz`.
  - `hip3_book/<UTC timestamp>.json.gz`.
  - `api/<UTC date>.csv` (`position_key, hf, debt_usd` from the API, reusing the S3 per-user cache when it is from the same date).
- Idempotency:
  - A point is "done" if both `<date>_<kind>_*.csv` and the matching `.json` exist (glob, so no block search is needed to skip).
  - Writes are atomic (tmp → `os.replace`), sidecar last.
  - Candle files are rewritten only if the merged content hash changes.
  - `api/<date>.csv` is skipped if it exists.
  - `l2Book` is captured only when "now" is inside a closure window (16:00 ET d_prev → 10:30 ET d_next), so a re-run outside a window writes 0 files. **Note:** a re-run inside a live closure window will legitimately add a new book file and new candles. The AC7 check is run outside a window, or with `--backfill-only`.
- Each run:
  1. Refresh U (incremental activities pages from the saved cursor chain; holders re-pulled).
  2. Compute points → skip done ones.
  3. Per new point: `block_at` → one multicall batch set (account data + per-reserve supplied/debt for every user in U + 7 `getReservePrice`).
  4. Collect off-chain data: `candleSnapshot` 1m and 5m for 7 coins, windowed to each closure inside the last 5000-candle horizon; book if inside a window; API view.
- Flags:
  - `--dry-run`: prints the point list with exists/new, no chain calls beyond `eth_blockNumber`.
  - `--backfill-only` / `--collect-only`: as specified.
  - Ends with request counts per host and the Alchemy CU estimate. A pre-run estimate over 2,000,000 CU stops before any read.
- CU estimate (Alchemy's per-method CU table, kept in `config.py` and re-checked against `alchemy.com/docs/reference/compute-unit-costs` in diag; assumed: eth_call 26, eth_getBlockByNumber 16, eth_blockNumber 10, eth_getCode 26, getAssetTransfers 150, eth_getLogs 75):
  - Per point: block search ≈ 20 × 16 = 320. Multicall = ceil(|U|/50) × 26 + 26.
  - |U| = 2,000: ≈ 1,400 CU/point × 114 ≈ **160k CU**.
  - |U| = 10,000: ≈ 5,550 CU/point ≈ **630k CU**.
  - Whole F01 (S3 + S4 + S6 + S7 + S8 + deploy/Denim searches) is under 1M CU, about 1% of the free 100M/month, and under the 2M stop.
- Idempotency test: a fake reader plus tmp dir → run → N files; run again → 0 files (counted by the writer).

---

## 8. Diagnostic scripts (written and run first; output to stdout + `data/raw/diag/<name>.txt`)
No secrets are printed: RPC URLs are shown as host only.

| Script | Must print |
|---|---|
| `diag_prices.py` | yfinance version. NVDA + AAPL 2024-06-03..14 with `auto_adjust=False`: columns, row count, NVDA Close on 06-07 and Open on 06-10 (expect ~120, not ~1,200). Max \|g\| over that span. Same for one Stooq CSV (HTTP status, first/last row). |
| `diag_hyperliquid.py` | perpDexs names. xyz meta coin names matching the 7 tickers (and any other dex holding them). For one coin: 1h candle count, first/last `t`, `T − t` (close-time convention), 4h earliest `t` (listing), 1m and 5m counts and spans. One `l2Book` level count per side. Response headers relevant to rate limits. |
| `diag_aave_api.py` | Introspection: root query fields + args for the 9 ops of §4.1, `PageInfo` fields, enum values for page size and holder filter, activity item `__typename`s. Then one live call each: spokes on 8453 (address, name, hub), reserves of the equities spoke (reserveId, symbol, underlying, CF, bonus, price source), one `activities` page (n, first/last timestamp, types, next cursor shape), one `reserveHolders` page, one user's userPositions/Supplies/Borrows. |
| `diag_base_rpc.py` | chainId. Head number + ts. Header ts of 12 consecutive blocks now (expect ~5 per second) and 12 from Oct 2026 (expect 2 s). Archive `eth_call` at head − 31 days ok. Multicall3 code size + `getBlockNumber()` at that block. The observed Denim switch block/ts. `alchemy_getAssetTransfers` one-page probe (count, has pageKey). |
| `diag_aave_chain.py` | For the spoke from diag_aave_api: code size, Sourcify/Blockscout ABI found? (selector diff vs pinned repo ABI), `getReserveCount`, per reserve `getReserve`, `getDynamicReserveConfig` (raw units), `getLiquidationConfig`, `ORACLE()`, `getReservePrice`, `getReserveSource`. Per source: code size, then try `decimals/description/latestAnswer/latestRoundData/aggregator/getRoundData` (✓/✗ + values). `getUserAccountData` for one activity user (raw struct, units decoded). |
| `diag_dex.py` | USDC from the Aave USDC reserve (symbol/decimals). Code-present for each factory/quoter in addresses.json. For NVDAc: every discovered pool per venue with liquidity, and a $100 quote from each. |
| `diag_rh_testnet.py` | chainId. Per candidate: code length, symbol, decimals, totalSupply. Blockscout creator for each. Dev-wallet token-transfer count, distinct token addresses + symbols, and distinct senders (shown in console only, raw file gitignored). |
| `diag_public_rpcs.py` | Per public Base RPC: chainId, head, latency, and an archive `eth_call` at head − 31 days ok/err. (No getLogs: that lives only in logprobe.) |
| `diag_blockscout_base.py` | One page of `/addresses/<spoke>/logs`: item count, `next_page_params` keys, newest/oldest block in the page. |
| `diag_cre.py` | `cre version`, `cre --help` command list, `cre whoami` (exit code + stderr), `cre workflow --help` (does `supported-chains` exist?). |

Any diag result that contradicts CONTEXT.md or the spec goes into a running `data/raw/diag/DEVIATIONS.md`, copied into REPORT.

---

## 9. Risks and fallbacks
- **R1 — API schema differs from the docs.** The schema dump is authoritative. Operations are written against it. Every renamed or missing field becomes a REPORT deviation. If `reserveHolders` or `activities` don't exist, H or A comes from what does exist (e.g. a spoke-level positions query). If neither works, the build **stops and reports** (amendment 5); there is no log fallback without the owner. Otherwise S3/S8 run on the partial U with the gap stated.
  - R1b: if the per-user pull would exceed 3 h, stop and report. The fallback is to drop `userSupplies`/`userBorrows` (keep `userPositions`) as a logged deviation.
- **R2 — activities don't reach launch.** Record the earliest timestamp. Supplement A with H. Use archive `getUserAccountData` at an early block for users in U to confirm they were active (no logs). State that users who fully exited before the earliest activity are invisible to U. S8 launch = min(2026-09-25, earliest activity). This is a Deviation.
- **R3 — holders missing from activities (|H\A| > 0).** Report it as a data-quality finding with the count. U = A ∪ H still covers them. For a sample of up to 20, look up their txs on Blockscout to classify the cause (e.g. position-manager or relayer `user` attribution).
- **R4 — price source isn't AggregatorV3.**
  - Probe in order: `latestRoundData`, `latestAnswer` + `latestTimestamp`, then `aggregator()`/`source()`/`getFeed()`-style getters leading to an underlying AggregatorV3, and Sourcify/Blockscout verified source to read what it wraps.
  - Document the type and the read path.
  - If no timestamp is obtainable, the freeze is inferred from the first/last change in `answer` across samples (hourly resolution, refined by block bisection on value change ≤ 25 calls per edge). Labelled as such. No guessing.
- **R5 — no direct USDC pool.** Best 2-hop via WETH or cbBTC (or USDbC → USDC), flagged `route=2hop` in CSV and REPORT. If no route exists, the token is reported "no exit route", counts as stalled for §6 A(ii), and this is logged as an interpretation.
- **R6 — Yahoo blocks.** Stooq CSVs with the same tests. If Stooq's opens look dividend-adjusted or unadjusted, the split sanity catches the split case. A cross-check of 20 random closures against cached Yahoo rows (if any) is recorded. If both fail, stop S1/S2 and report (the verdict then can't be computed: INCONCLUSIVE path, stated).
- **R7 — every free log source capped.** That is the finding itself. REPORT gives the best (source, cap) and the request count deployment → head, and notes that F01 doesn't need logs (the census is API + multicall). If even Alchemy getAssetTransfers can't cover, record "no free full-coverage log path"; F02 inherits the question.
- **R8 — other:**
  - HIP-3 coin missing for a ticker → other dex or excluded, recorded.
  - The CRE CLI lacks `supported-chains` → closest command recorded.
  - Anvil fork fails on the Alchemy free tier → record the error and retry with a public RPC.
  - The Denim time is off → Deviation, with no code change needed (search is rate-free).
  - The spec field names `totalDebtValue`/`borrowedCount` vs the repo's `totalDebtValueRay`/`borrowCount` → Deviation (naming/units).
  - |U| large → CU guard.

---

## 10. Commit plan (branch `f01-validation-spike`, each with the `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` trailer; never push/merge/rebase/switch)
1. `docs(F01): add implementation plan`: `docs/specs/F01-plan.md` (with amendments).
2. `chore(spike): scaffold uv project`: pyproject, README stub, empty package, cli skeleton, pytest config, `config/addresses.json` (Multicall3 with source).
3. `feat(spike): polite cached http client + pagination` (tests first: test_http, test_pagination).
4. `chore(spike): diagnostic scripts`. Run them, and record findings in `data/raw/diag/` (gitignored) and DEVIATIONS draft. Pin ABIs in `config/abi/` with sources. Update addresses.json with discovered spoke/hub/oracle/USDC/DEX addresses.
5. `feat(spike): timeutil closures, boundaries, sessions` (test_timeutil first).
6. `feat(spike): S1 gaps + split sanity` (test_gaps first).
7. `feat(spike): thresholds, LIF, decision rule` (test_thresholds, test_decision first).
8. `feat(spike): chain rpc, multicall, block search` (test_blocks, test_multicall first).
9. `feat(spike): HIP-3 client, reference prices, candle merge, signal metrics` (test_hl first).
10. `feat(spike): Aave API client + census` (test_census first).
11. `feat(spike): S4 exit depth`.
12. `feat(spike): S6 oracle ground truth`.
13. `feat(spike): S7 rh testnet, log probe, infra checks` (test_logprobe first).
14. `feat(spike): S8 snapshot command` (test_snapshot first).
15. `feat(spike): charts and report generator`.
16. `data(spike): full run, derived data, charts, snapshots, REPORT`. One `uv run spike all`, then `uv run spike all --offline` (S1/S2/S5 reproduce), `spike snapshot` twice (second writes 0), and the grep check for AC6.
17. `docs: CONTEXT verified facts, CLAUDE.md repo map/commands/status for F01`. Facts are dated and sourced. Contradicted lines are marked "superseded 2026-12-xx: <reason>".

## 11. Verification (end of build)
- `cd research/spike && uv run pytest`: all green.
- `uv run spike all`, then `uv run spike all --offline` with network disabled for S1/S2/S5 (OfflineMiss would fail loudly).
- `uv run spike snapshot --dry-run` lists points. `uv run spike snapshot` twice: the second prints "0 files written".
- `grep -rn "eth_getLogs" research/spike/src` → only `logprobe.py`.
- Check that all §7 files exist, charts carry title/units/source/range, every on-chain number in REPORT has block + ts, every address in addresses.json has source + status.
- `git diff main --stat` contains no `.env`, nothing under `data/raw/`, and no 0x addresses in committed per-position files (a grep over `data/snapshots` and `data/*.csv` for `0x[0-9a-fA-F]{40}` finds only contract addresses from addresses.json).
