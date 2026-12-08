# F05 plan — market and risk mode (approved 2026-12-08)

Branch `f05-market-risk-mode`. Once approved, this file is copied to `docs/specs/F05-plan.md`, which becomes the first commit. I have written nothing in the repo yet. The Aave source was read at `aave/aave-v4@c1856d565a7b63b7c7e75a2797064eb981af15f4` (2026-11-11) through `gh api`, which is free and read-only. A copy sits in the scratchpad.

## Context
Aave V4 liquidates in one atomic call, so Gapguard shows its weekend risk layer on its own small market instead (D-013). F08's replay must stay comparable with the real market. So the market's liquidation maths has to be the same as Aave V4's, integer for integer, and a Base fork test against the live spoke has to prove it. F05 delivers:
- `LiquidationMath`, a port of the Aave source, proven on the fork
- `GapguardMarket`: USDC debt, several collaterals, and a risk mode that reads F04's `GapguardOracle`
- `MockUSDC`
- the cross-hook surface that F06 will use
- at least 40 vectors for F08

---

## 1. Scope summary (from `docs/specs/F05.md`) and conflicts
**In scope:**
- **L1 notes:** `docs/notes/aave-v4-liquidation.md`.
- **L1 config probe:** a script that reads the live liquidation config.
- **L2:** the `LiquidationMath` library.
- **L3:** the fork parity test.
- **L4:** `GapguardMarket`:
  - supply and withdraw for lenders
  - deposit, withdraw, borrow and repay for borrowers
  - listing, risk mode, liquidation, `UseOpeningCross`, enlist and settle, bad debt, and views
- **L5:** `liquidation.json`, at least 40 cases.
- `MockUSDC`, `ICrossVenue`, `IGapguardMarket`, and edits to CLAUDE.md and CONTEXT.

**Out of scope (D-017):**
- interest, reserve factor, flash loans, governance, upgrades, permit
- borrowing one stock against another, isolation modes
- liquidating any collateral other than the one named in the call
- spreading bad debt across lenders

**F04 changes: none.** The market uses only `IGapguardOracle` (`phase`, `quote`, `liquidationPrice`). `Quote.closureId` gives the closure id, so the market needs no registry. The stale rule, replay rule, 160-byte minimum and `maxBandAge` stay as they are. The only F04-era file that changes is `contracts/foundry.toml` (fs_permissions and the invariant profile, see §4).

**Conflicts I found** (details and my recommendations in §7, Q1–Q3):
- **C1.** The spec says to pick a borrower "from the F01 census snapshot". The committed snapshots (`research/spike/data/snapshots/positions/*.csv`) only hold anonymised `position_key` hashes, with no addresses. So no address can be found from them at run time.
- **C2.** Your prompt prefers real on-chain ground truth: replaying real liquidation transactions. That needs tx hashes, which are only in the gitignored F01 API cache (`research/spike/data/raw/aave/activities/…`). There are 54 `LiquidatedActivity` records, with HF from 0.956 to 0.999999. None is at or below 0.90. To replay them, a small file of tx hashes has to be committed. The spec says "never a committed address list".
- **C3.** Aave values debt at the capped USDC/USD price (0.99979 at block 67,002,122, from the snapshot JSON). The spec gives our market no USDC price.

---

## 2. Gates to run before building
All of these are read-only. None sends a transaction or uses a paid service. Their output goes to `py/data/raw/diag/` (gitignored), and the notes doc records what they found.

| # | What it checks | Command | Pass condition |
|---|---|---|---|
| D0 | F04 baseline | `cd contracts && forge build && forge test` | 87 tests pass, build is clean |
| D1 | Source = chain. EIP-1967 impl slot of the spoke `0x1790…7B8D`. `spoke.getLiquidationLogic()`: LiquidationLogic is an **external linked library**, so it has its own address. The hub proxy's impl. Then fetch Sourcify v2 metadata (free, no key) for the impl, the library and the hub impl, and compare the keccak of every source file in §3 with GitHub raw at c1856d5. | `cd py && uv run python scripts/diag_aave_v4_source.py --blocks 65944386,<min and max fixture block>` | At every block: impl = `0x81a73c28…3b19` (CONTEXT). The library address and the hub impl don't change. Sourcify shows a full or exact match for all three. All 12 source files are byte-identical to c1856d5. **If any of this fails: stop and report.** |
| D2 | Live liquidation config (spec L1 probe): `getLiquidationConfig()`, and for reserves 0–8: `getReserve` (decimals, dynamicConfigKey), `getDynamicReserveConfig(id, key)`, `AaveOracle.getReserveSource`, `getReservePrice`, `hub.getAssetDrawnIndex(USDC)` | `cd py && uv run python scripts/diag_aave_liquidation.py --block 65944386` | Target HF 1.24e18, HF for max bonus 0.9e18, bonus factor 9000. Stocks: maxBonus 10550 (SPCX 10650), fee 1000. CFs match `aave_reserves.csv` and CONTEXT. Any difference goes under Deviations. It doesn't stop the build. |
| D3 | Fork mechanics, on the first tx in the fixture | `cd contracts && set -a && . ../.env && set +a && /usr/bin/time -v env FOUNDRY_PROFILE=fork forge test --match-contract ForkMechanics -vv` | (a) `vm.createSelectFork(url, txHash)` lands on the fixture block. (b) With `vm.recordLogs` and `vm.startStateDiffRecording` running, `vm.transact(txHash)` emits `LiquidationCall`, and the recorded accesses contain the inner `spoke.liquidationCall` calldata. (c) `deal(USDC, a, x)`, then `balanceOf(a) == x` and a transfer works. (d) `vm.mockCall(source, latestAnswer())` changes `AaveOracle.getReservePrice`. (e) Peak RSS < 3 GB. |

**D3 fallbacks** (fixed now, not after the run):
- If (b) fails: decode the `liquidationCall` arguments from the tx input, only for txs whose `to` is the spoke. Txs sent through a bot contract are left out and listed.
- If (c) fails: `vm.prank` a USDC holder found at run time. The candidate is the liquidator of the replayed tx, after its own tx.

**Replay fixture.**
- Script: `cd py && uv run python scripts/diag_aave_liquidations.py`.
- It reads the F01 cache, and falls back to the free Aave GraphQL API if the cache is missing.
- For each tx it adds point reads only: `eth_getTransactionByHash` (block, `to`) and the spoke impl at that block. There are no `eth_getLogs` calls.
- It writes `contracts/test/fixtures/aave_liquidations.json` with `{txHash, block, to, apiHF, collateralReserveId, apiDebt}` and a `source` header. No user addresses (see Q1).
- Txs where the impl is not `0x81a7…` go under `excluded` with the reason.

---

## 3. Aave V4 formula table (c1856d5)
Abbreviations: `LL` = `src/spoke/libraries/LiquidationLogic.sol`, `SP` = `src/spoke/Spoke.sol`.

Units:
- prices: 8 decimals
- Value: 1e26 = $1
- HF: WAD
- CF, bonus, fee and bonus factor: BPS, where the bonus is above 10,000 (e.g. 10550)
- debt: ray-scaled asset units

| # | Quantity | Formula, exactly as in the source | Rounding | Source |
|---|---|---|---|---|
| F1 | Value | `amount * price * 10^(18 - decimals)` | exact; reverts if decimals > 18 | `SpokeUtils.toValue` L34–40 |
| F2 | Collateral value of a reserve | `toValue(hub.previewRemoveByShares(suppliedShares))`, summed only when CF > 0 and shares > 0. `activeCollateralCount` counts these reserves. | previewRemove = floor (against the user) | `SP._processUserAccountData` L728–751 |
| F3 | Debt value | `Σ (drawnShares * drawnIndex + premiumDebtRay) → toValue` = `totalDebtValueRay` | exact | `SP` L754–766 |
| F4 | Health factor | `mulDiv(Σ(CF * collValue).bpsToWad(), RAY, totalDebtValueRay, Floor)`. No debt gives `type(uint256).max`. | floor | `SP` L769–781 |
| F5 | Liquidatable | `HF < 1e18` (`HEALTH_FACTOR_LIQUIDATION_THRESHOLD`) | – | `LL._validateLiquidationCall` L544–547, constant L182 |
| F6 | Borrow and withdraw check | after the action, `HF ≥ 1e18`, with the same F4 (CF is both the borrow limit and the liquidation threshold) | – | `SP._refreshAndValidateUserAccountData` L686–696; `borrow` L296, `withdraw` L263–265 |
| F7 | Bonus | if `hf ≤ hfForMaxBonus`, then `maxB`. Otherwise `minB = (maxB − 1e4).percentMulDown(bonusFactor) + 1e4`, and `minB + (maxB − minB).mulDivDown(1e18 − hf, 1e18 − hfForMaxBonus)` | both floor | `LL.calculateLiquidationBonus` L312–333 |
| F8 | Debt to target | `penalty = bonus.bpsToWad().percentMulUp(CF)`, then `mulDiv(totalDebtValueRay, debtUnit * (targetHF − hf), (targetHF − penalty) * debtPrice.toWad(), Ceil)` → debt asset units × RAY | ceil | `LL._calculateDebtToTargetHealthFactor` L795–813 |
| F9 | Premium first, capped by debtToCover | `prem = debtRayToTarget.roundRayUp().min(premiumDebtRay)`. If `debtToCover < prem.fromRayUp()`, then `prem = debtToCover.toRay()`. | roundRayUp | `LL._calculateDebtToLiquidate` L750–755 |
| F10 | Drawn shares | only when `prem == premiumDebtRay && prem < debtRayToTarget`: `min((debtRayToTarget − prem).divUp(index), mulDiv(debtToCover − prem.fromRayUp(), RAY, index, Floor), drawnShares)` | to target: ceil; to cover: floor | `LL` L757–773 |
| F11 | Debt dust rule | `leavesDebtDust = drawn < drawnShares && toValue(remainingDebtRay) < 1000e26 * RAY` (**$1,000**). When true, all drawn shares and all premium are liquidated, and the target is bypassed. | – | `LL` L775–788; `DUST_LIQUIDATION_THRESHOLD` L185 |
| F12 | Collateral seized, in shares | `debtRay = drawn * index + prem`, then `coll = mulDiv(debtRay, debtPrice * collUnit * bonus, debtUnit * collPrice * 1e4 * RAY, Floor)`, then `shares = hub.previewAddByAssets(coll)` | floor, then floor | `LL._calculateCollateralToLiquidate` L707–729 |
| F13 | Collateral dust and cap | If `shares < supplied`, then `leavesCollDust = toValue(previewRemoveByShares(supplied − shares)) < 1000e26`. If `shares > supplied` or (`leavesCollDust` and `drawn < drawnShares`): `shares = supplied`, then `debtRay = mulDiv(previewAddByShares(supplied), collPrice * debtUnit * 1e4 * RAY, debtPrice * collUnit * bonus, Ceil)`, then the premium/drawn split (`roundRayUp`, `divUp`). If drawn > drawnShares: cap it, recompute `shares = F12(...).min(supplied)`. | ceil and up in the cap path | `LL._calculateLiquidationAmounts` L612–681 |
| F14 | Must not leave dust | `require(debtToCover ≥ drawn.rayMulUp(index) + prem.fromRayUp(), MustNotLeaveDust)` | up | `LL` L684–688 |
| F15 | Protocol fee and liquidator's share | `toLiquidator = shares − shares.mulDivUp(fee * (bonus − 1e4), bonus * 1e4)`, and `feeShares = shares − toLiquidator` | fee rounded up (against the liquidator) | `LL` L690–694, L479–482 |
| F16 | Debt repaid (USDC pulled from the liquidator) | `drawn.rayMulUp(index) + prem.fromRayUp()` | up | `LL._liquidateDebt` L505–511 |
| F17 | Collateral removed and sent | `amountRemoved = previewRemoveByShares(shares)`. The liquidator gets `previewRemoveByShares(toLiquidator)` when `toLiquidator < shares`, otherwise `amountRemoved`. | floor | `LL._liquidateCollateral` L455–477 |
| F18 | Deficit | `collEmpty && activeCollateralCount ≤ 1 && (!debtEmpty || borrowCount > 1)` → `ReportDeficit` for every debt reserve | – | `LL._evaluateDeficit` L816–826; `SP.liquidationCall` L375–383 |
| F19 | Share conversions | `toSharesDown/Up(a) = mulDiv(a, S + 1e6, A + 1e6, Floor/Ceil)`, `toAssetsDown/Up(s) = mulDiv(s, A + 1e6, S + 1e6, …)`. `previewAddByAssets` = sharesDown, `previewAddByShares` = assetsUp, `previewRemoveByShares` = assetsDown. | as named | `hub/libraries/SharesMath.sol` L13–62; `Hub.sol` L456–473; `AssetLogic.sol` L99–128 |
| F20 | Other checks | user ≠ liquidator; debtToCover > 0; supplied > 0; drawn > 0; CF > 0. Liquidation config: `targetHF ≥ 1e18`, `bonusFactor ≤ 1e4`, `hfForMaxBonus < 1e18`. Reserve config: `CF < 1e4`, `maxB ≥ 1e4`, `maxB.percentMulUp(CF) < 1e4`, `fee ≤ 1e4`. | – | `LL` L534–551; `SP.updateLiquidationConfig` L109–118; `SP._validateDynamicReserveConfig` L921–930 |
| F21 | Price read | `AaveOracle._getSourcePrice` calls the source's **`latestAnswer()`**, not `latestRoundData` (F04's oracle uses the latter), and requires > 0 | – | `spoke/AaveOracle.sol` L80–88 |

**Helpers:**
- `PercentageMath.percentMulDown` L15 and `percentMulUp` L32
- `WadRayMath.rayMulUp` L88, `toWad` L132, `toRay` L146, `fromRayUp` L167, `bpsToWad` L177, `roundRayUp` L205
- `MathUtils.divUp` L86, `mulDivDown` L98, `mulDivUp` L114
- `Math.mulDiv` comes from OZ (the source uses `src/dependencies/openzeppelin/Math.sol`, and D1 checks it)

**Aave V4 has no close factor.** Only the target HF, the $1,000 dust rule and the collateral cap limit a liquidation.

**How the market uses the port (identity mode).** Our market has no interest and no hub shares. It calls the port with:
- `drawnIndex = RAY`, `premiumDebtRay = 0`, hub totals `A = S = 0`
- so every F19 conversion is `x * 1e6 / 1e6 = x`, exactly
- USDC: decimals 6, price `1e8` (Q3)

An L1 fuzz test proves that the wrapper equals the core with these inputs.

---

## 4. Files to add or change

### `src/market/LiquidationMath.sol`: pure library, a line-by-line port with each function citing its source lines
- Structs:
  - `LiquidationConfig {targetHF, hfForMaxBonus, bonusFactor}`
  - `CollateralIn {amountOrShares, price, decimals, cf}`
  - `CoreParams`: every field of `CalculateLiquidationAmountsParams` (LL L152–172), plus collateral hub totals `{addedAssets, addedShares}`
  - `Amounts {collSharesToLiquidate, collSharesToLiquidator, drawnSharesToLiquidate, premiumDebtRayToLiquidate, repay, seized (= amountRemoved), toLiquidator, protocolFee, bonus}`
- Functions:
  - `healthFactor(CollateralIn[], debtRay, debtPrice, debtDecimals) → (hf, totalCollValue, totalDebtValueRay, activeCount)` (F1–F4)
  - `bonusAt(hfForMaxBonus, bonusFactor, hf, maxBonus)` (F7)
  - `debtToTarget(...)` (F8)
  - `core(CoreParams) → Amounts` (F9–F17; reverts `MustNotLeaveDust`)
  - `isDeficit(...)` (F18)
  - share helpers (F19)
  - `liquidationAmounts(Position, collateralIndex, maxRepay, cfg) → Amounts`: the spec's market wrapper, in identity mode
  - `validateConfig` / `validateReserve` (F20)
- Errors: `MustNotLeaveDust()`, `InvalidLiquidationConfig()`, `InvalidCollateralConfig()`
- **D-016 lot sizes for F06:** `Amounts.seized` (total collateral taken from the borrower, fee included) and `Amounts.repay`.

### `src/market/GapguardMarket.sol`
Inherits `Ownable` and `ReentrancyGuard` (OZ 5.7) and uses `SafeERC20`. Constructor: `(IERC20 usdc, IGapguardOracle oracle, address feeRecipient, LiquidationConfig cfg)`.

**Owner functions**
- `listCollateral(asset, cf, maxBonus, liqFee)`: F20 checks, plus `cf > 0`. It reads decimals once (≤ 18) and checks that `oracle.price(asset)` works.
- `setLiquidationConfig`, `setStressCfMultiplierBps` (default 8000, ≤ 10000), `setCrossVenue`, `setFeeRecipient`

**Lenders**
- `supply(amount)`
- `withdraw(amount)`: limited to `balance − totalSurplus`

**Borrowers**
- `depositCollateral(asset, amount)`
- `withdrawCollateral(asset, amount)`: the risk HF must be ≥ 1 after the action
- `borrow(amount)`: the risk HF must be ≥ 1 after the action, and liquidity is checked
- `repay(amount, onBehalfOf)`: repays `min(amount, debt)`; anyone can repay
- `withdrawSurplus()`: Q6

**Risk HF**
It is F4 with, for each asset, `price = quote.borrowPrice` and `cf × {NORMAL: 1, STRESS: stressBps/1e4 floor, PAUSED: 0}` from `quote.riskLevel`. In OPEN, `borrowPrice` = price and the level is NORMAL. Pending debt counts as debt (Q5). The market has no staleness logic of its own: it uses F04's `quote()` only.

**`liquidate(user, asset, maxRepay)`**
- OPEN or FROZEN: the normal path.
- RESUMING with `crossVenue ≠ 0`: reverts `UseOpeningCross()`.
- RESUMING with no venue: the normal path.
- After `crossEndsAt` the schedule says OPEN again, so the normal path is back.
- The HF uses `liquidationPrice` and normal debt only.
- Steps: check F5 and F20, run `core`, pull `repay` USDC, then:
  - reduce debt and collateral
  - send `toLiquidator` to the liquidator and `protocolFee` to `feeRecipient`
  - check for bad debt (F18: no collateral left and debt > 0 → `badDebt`)

**Cross hooks**
- `enlistToCross(user, asset)`:
  - only `crossVenue`, only in RESUMING, HF < 1, one lot per (user, asset)
  - runs `core` with `maxRepay = type(uint).max` at `liquidationPrice`
  - `debt −= repay`, `pending += repay`
  - sends `seized` to the venue and stores the lot `{closureId (from quote), repay, seized}`
  - then calls `crossVenue.onEnlist(user, asset, closureId, repay, seized)` (CEI)
- `settleFromCross(user, asset, usdcProceeds, collateralReturned)`:
  - only `crossVenue`; requires `collateralReturned ≤ lot.seized`
  - pulls both amounts from the venue
  - proceeds repay pending first; any extra goes to `surplusOf[user]`
  - collateral goes back to the position; unpaid pending goes back to `debt`
  - then the bad-debt check

**Views**
- `positionOf(user)`
- `borrowers()`: swap-and-pop; changes on borrow, a full repay, liquidation and bad debt
- `healthFactor(user)` (liquidation HF), `riskHealthFactor(user)`
- `collateralAssets()`, `lotOf(user, asset)`
- totals: `totalSupplied`, `totalWithdrawn`, `totalDebt`, `totalPending`, `badDebt`, `totalSurplus`

**Events**
`Supplied`, `Withdrawn`, `CollateralDeposited`, `CollateralWithdrawn`, `Borrowed`, `Repaid`, `Liquidated(user, asset, liquidator, repay, seized, toLiquidator, protocolFee, bonus, hf)`, `Enlisted`, `Settled`, `BadDebtRecorded(user, amount)`, `SurplusWithdrawn`, `CollateralListed`, `LiquidationConfigSet`, `StressMultiplierSet`, `CrossVenueSet`, `FeeRecipientSet`

**Errors**
`UseOpeningCross()`, `NotCrossVenue()`, `NotResuming()`, `NotLiquidatable(hf)`, `HealthFactorBelowOne(hf)`, `SelfLiquidation()`, `InvalidAmount()`, `InsufficientLiquidity()`, `NotListed(asset)`, `AlreadyListed(asset)`, `NoCollateral()`, `NoDebt()`, `AlreadyEnlisted()`, `NoLot()`, `BadSettlement()`, `BadDecimals(d)`

### Other new files
- `src/mocks/MockUSDC.sol`: OZ ERC20 with 6 decimals, `name()` = "Gapguard Test USDC", symbol "gtUSDC", and an open `mint(to, amount)`. NatSpec says it is a TEST TOKEN.
- `src/interfaces/ICrossVenue.sol`: `onEnlist(user, asset, closureId, repay, seized)`
- `src/interfaces/IGapguardMarket.sol`: the external API above, which F06 and F07 depend on
- `test/market/*.t.sol`, `test/market/utils/{MarketFixture, MockCrossVenue, AaveParams}.sol`. `AaveParams` reads TSLAc and AMZNc CF, bonus and fee from `research/spike/data/aave_reserves.csv` and converts them to BPS.
- `test/invariant/MarketInvariants.t.sol` and its handler
- `test/fork/AaveLiquidationParity.fork.t.sol`, `test/fork/ForkMechanics.fork.t.sol`, `test/fork/utils/AaveV4.sol` (minimal view interfaces taken from ISpoke and IHubBase at c1856d5)
- `test/vectors/liquidation.json`, `test/fixtures/aave_liquidations.json`
- `py/scripts/diag_aave_v4_source.py`, `diag_aave_liquidation.py`, `diag_aave_liquidations.py`. Each reuses the spike's `chain/rpc` cached layer and only reads.
- `docs/notes/aave-v4-liquidation.md`: §3 with links to the exact source lines (GitHub permalinks to `c1856d565a…#Lx-Ly`)

### Changed files
- `contracts/foundry.toml`:
  - default profile: read `../research/spike/data`, read-write `./test/vectors`, and `[profile.default.invariant] runs = 256, depth = 64`
  - fork profile: read `../research/spike/data`
- `CLAUDE.md` (repo map, commands, status), `docs/CONTEXT.md` (verified source facts F11, F18 and F21, plus the library address), `contracts/README.md` (F05 section and Deviations)

---

## 5. Tests

### L1: `test/market/LiquidationMath.t.sol` (unit and fuzz, offline)
- `test_bonus_maxAtAndBelowHfForMaxBonus`, `test_bonus_minJustBelowOne` (10550/9000 → 10495), `test_bonus_handInterpolated`
- `testFuzz_bonus_nonIncreasingInHf`, `testFuzz_bonus_withinMinMax`
- `test_hf_single_handComputed`, `test_hf_multi_handComputed`, `test_hf_noDebt_isMax`, `testFuzz_hf_floorAndMonotoneInPrice`
- `test_debtToTarget_handComputed`, `test_targetPath_reachesTarget`
- `testFuzz_targetPath_hfAfterInBand`. On the target path (no dust, no cap, cover not binding): `targetHF ≤ HF_after ≤ targetHF + Δ`, where Δ is the HF change from 1 debt unit plus 1 collateral unit, computed inside the test. The source never promises `HF_after ≤ target`; it rounds the debt up (Ceil). The dust and cap paths assert that the target is bypassed as LL L632–634 and L785 describe.
- `testFuzz_rounding_matchesSourceDirections`. Against exact 512-bit references: repay = ceil, seized = floor, fee = ceil, HF = floor. This means no rounding favours the borrower beyond what the source does.
- `test_dust_debtRemainder_liquidatesAll`, `test_dust_collRemainder_takesAllCollateral`, `test_mustNotLeaveDust_reverts`, `test_cap_collateralInsufficient`, `test_coverBinding`
- `test_feeSplit_handComputed`, `test_deficit_rule`, `test_validateConfig_mirrorsSource`
- `testFuzz_wrapperEqualsCoreAtIdentity`

### L2: `test/market/*.t.sol` (real BandRegistry, GapguardOracle and ReplayFeed; windows from `Schedule.load()`; bands through `onReport`, as in F04's tests)
- **Basics:** `test_supply_withdraw`, `test_withdraw_insufficientLiquidity_excludesSurplus`, `test_deposit_withdrawCollateral`, `test_borrow_hfCheck_reverts`, `test_repay_partial_full_onBehalf`, `test_borrowers_list`, `test_listCollateral_validation_fromCsv`
- **Risk mode, using F04's stale rule only:**
  - `test_open_borrowAtPrice`
  - `test_frozen_freshBand_borrowAtMinPriceLo` (price above lo and below lo)
  - `test_frozen_bandAgeExactlyMaxBandAge_stillFresh`
  - `test_frozen_bandAgeMaxPlusOne_paused_assetCountsZero` (and the quote shows `min(price, lo, fallbackLo)`)
  - `test_frozen_noBand_paused`, `test_resuming_noBand_paused`
  - `test_stress_modeFlag_multiplier80`, `test_stress_widthOverMax_multiplier`
  - `test_paused_repayAndDepositStillWork`, `test_paused_withdrawWithNoDebt_ok`
  - `test_riskMode_doesNotChangeLiquidationHf`
- **Liquidation:** `test_liquidate_open`, `test_liquidate_frozen_atFeedPrice`, `test_liquidate_resuming_useOpeningCross`, `test_liquidate_resuming_noVenue_normal`, `test_liquidate_afterCrossEndsAt_normal`, `test_liquidate_feeToRecipient`, `test_liquidate_selfReverts`, `test_liquidate_healthyReverts`, `test_badDebt_recorded`
- **Cross:** `test_enlist_onlyVenue_onlyResuming`, `test_enlist_movesSeized_marksPending_callsHook`, `test_enlist_twiceReverts`, `test_settle_fullFill_surplus`, `test_settle_partialFill_unpaidBackToDebt`, `test_settle_zeroFill_collateralBack`, `test_settle_badDebtWhenNoCollateral`, `test_settle_onlyVenue`, `test_withdrawSurplus`
- **Fuzz:**
  - `testFuzz_otherUsersBalancesUnchanged`: any action except liquidation or settlement leaves another user's collateral, supplied amount and surplus unchanged
  - `testFuzz_hfAtLeastOneAfterBorrowOrWithdraw`
- **Invariants** (`MarketInvariants`; the handler covers every action, price moves, warps across phases, bands, and a mock venue):
  - **I1:** `usdc.balanceOf(market) + totalDebt + totalPending + badDebt − totalSurplus == totalSupplied − totalWithdrawn`. Each action keeps this exact; I derived it per action. A direct USDC donation can only make the left side bigger, and the handler doesn't donate.
  - **I2:** for each asset, `token.balanceOf(market) == Σ collateral` and `token.balanceOf(venue) == Σ lot.seized`
  - **I3:** `borrowers()` = the users with `debt + pending > 0`
  - **I4:** `badDebt` never goes down
- **Vectors:** `test/market/LiquidationVectors.t.sol` has a fixed list of ≥ 40 cases:
  - single and multi collateral
  - every bonus region (≤ 0.90, interpolated, just below 1)
  - target path, debt dust, collateral dust, collateral cap, cover binding, `MustNotLeaveDust` (expected revert), deficit
- Values are decimal strings. With `GG_WRITE_VECTORS=1` the test writes `liquidation.json` through `vm.writeJson`. Without it, the test compares fresh results with the committed file, so a rerun changes no byte.

### L3: `test/fork/AaveLiquidationParity.fork.t.sol` (HARD GATE)
- **Tier A, real ground truth.** For each selected fixture tx:
  - `vm.createSelectFork(BASE_RPC_URL, txHash)`. This forks at the state just before the tx, after the earlier txs in that block, so a same-block oracle update is included. The test asserts the block matches the fixture.
  - Assert impl = `0x81a7…` and the library address = D1's.
  - Run `vm.transact(txHash)` with logs and state-diff recording on. This gives `user`, `debtToCover`, `collateralReserveId` and `receiveShares` (D3 b).
  - Library inputs are read before the tx from views: `getUserAccountData`, `getLiquidationConfig`, the user's `dynamicConfigKey` and `getDynamicReserveConfig`, `getUserSuppliedShares`, `drawnShares` (getUserPosition), `getUserPremiumDebtRay`, `hub.getAssetDrawnIndex`, `getAddedAssets` and `getAddedShares`, `getReservePrice`, decimals.
  - **Which txs run (rule fixed now):** the 2 lowest API HF (0.956, 0.963), the 5 largest debts, and, for each collateral reserve id not yet covered, its largest-debt tx. That is about 10 txs, and it covers the dust path (small positions) and the target path (for example $4,195 of debt).
- **Tier B, mocked depth, on real positions.** It reuses the pre-tx forks of the 3 largest-debt Tier A txs:
  - `vm.mockCall(source, latestAnswer())` (F21) sets a price that brings the HF to about 0.95, to about 0.85 (max bonus), and to a crash where collateral is worth less than debt (collateral cap and deficit). One extra case makes `debtToCover` binding: half of the debt to target.
  - The test asserts the HF region through the spoke.
  - A fresh liquidator gets USDC through `deal`, approves the spoke (USDC is pulled with the spoke as `msg.sender`, LL L507), and calls `spoke.liquidationCall(coll, 7, user, cover, false)`.
- **What is compared** (pre-registered: **exact, 0 wei, every field, no tolerance**):
  - HF against `getUserAccountData.healthFactor`
  - bonus against `spoke.getLiquidationBonus`
  - against the `LiquidationCall` event: `debtAmountRestored`, `drawnSharesLiquidated`, `premiumDelta.restoredPremiumRay`, `collateralSharesLiquidated`, `collateralSharesToLiquidator`, `collateralAmountRemoved`
  - the fee shares (difference)
  - the liquidator's USDC and collateral balance changes (when `receiveShares` is false)
  - the deficit flag against whether `ReportDeficit` was emitted
  - also the CSV parameters against the chain at each block
- **If any field differs:** stop, report the diff with every input, and wait. No tuning.
- **ForkMechanics:** the D3 checks, kept as a committed fork test.
- Command (unchanged): `cd contracts && set -a && . ../.env && set +a && FOUNDRY_PROFILE=fork forge test -vv`. Each fork is pinned to a block or tx, so Foundry's RPC cache serves reruns. Cost is about 1M CU on the first run out of 100M a month, and nothing on cache hits.

---

## 6. Commit sequence
Tests are written first in every step. Each commit holds the tests plus the code that makes them pass, so every commit builds. Every commit ends with:
`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. I never push, merge or switch to main.

1. `docs(f05): plan`. Adds `docs/specs/F05-plan.md`.
2. `docs(f05): Aave V4 liquidation maths from aave-v4@c1856d5, source and config diagnostics (D1, D2)`
3. `test(f05): Aave liquidation replay fixture from the F01 API cache, fork mechanics gate (D3)`
4. `feat(f05): LiquidationMath, a port of LiquidationLogic and SharesMath, with unit and fuzz tests`
5. `test(f05): Base fork parity against the live Aave V4 spoke (replayed and mocked liquidations)`. **HARD GATE: if it fails, stop here.**
6. `feat(f05): MockUSDC, ICrossVenue and IGapguardMarket`
7. `feat(f05): GapguardMarket supply, collateral, borrow and repay with HF checks`
8. `feat(f05): risk mode on borrow and withdraw checks (STRESS multiplier, PAUSED)`
9. `feat(f05): Aave-mirror liquidation, UseOpeningCross in RESUMING, bad debt`
10. `feat(f05): enlistToCross and settleFromCross with a mock venue`
11. `test(f05): market invariants and cross-user fuzz`
12. `test(f05): liquidation vectors for F08 (liquidation.json)`
13. `docs(f05): CLAUDE.md, CONTEXT, contracts README (F05 section, deviations)`

After you confirm the build: `/tmp/pr-f05.md`, not committed.

## Verification
- `forge build`, `forge test` (offline; includes the invariants and the vector check), `forge coverage --no-match-path "test/fork/**" --report summary`
- the fork command above (parity and mechanics)
- `GG_WRITE_VECTORS=1 forge test --match-contract LiquidationVectors` twice, then `git diff --exit-code test/vectors`
- the diagnostics D1–D3 exactly as written in §2
- `cd py && uv run pytest`, which stays green

---

## 7. Open questions for you
- **Q1 (C1, C2): replay fixture.** May I commit `test/fixtures/aave_liquidations.json` with tx hashes and blocks (no user addresses), built from the F01 API cache? Users and debtToCover would be decoded at run time from the replayed tx. *Recommendation: yes. It is the only free source of real ground truth with no log scans, and the snapshots have no addresses.*
- **Q2: Tier B.** For the mocked HF regions, should I use the real liquidated positions at their pre-tx state instead of the spec's "census borrower at a pinned block"? *Recommendation: yes, because of C1.*
- **Q3 (C3): USDC price.** Should the market value MockUSDC debt at a constant `1e8`? The library takes the debt price as an input, so parity is not affected. *Recommendation: yes, and record it as a deviation.*
- **Q4: liquidation fee in the cross path.** The spec doesn't say whether `enlistToCross` and `settleFromCross` charge the protocol fee. *Recommendation: the lot is the full `seized` amount (fee included), no fee is charged in F05's cross path, and F06 decides.*
- **Q5: pending debt.** How should enlisted (pending) debt count? *Recommendation: liquidation and enlist HF use normal debt and the collateral still in the market, which matches sequential Aave liquidations. Borrow and withdraw checks count pending as debt. `settleFromCross` works in any phase, so a late settlement is never blocked.*
- **Q6: `withdrawSurplus()`.** It isn't in spec L4, but the "withdrawable balance" needs it. *Recommendation: add it.*
- **Q7: $1,000 dust rule.** Mirrored exactly (D-013). On testnet, a position of 5 faucet TSLA (about $2,000) will usually be liquidated in full. *Recommendation: keep it and note it for F09.*
- **Q8: L1 probe location.** It would be Python (`py/scripts/diag_aave_liquidation.py`) rather than `contracts/script/diag/AaveLiquidationProbe.s.sol`. The spec allows this, and `forge script` is blocked in this session's auto mode. Is that OK?

---

## 8. Owner answers and amendments (2026-12-08)
Answers:
- **Q1** Yes. `test/fixtures/aave_liquidations.json` holds tx hashes, blocks, `to`, apiHF, collateralReserveId, apiDebt and a source header, with no user addresses. Tx hashes are public chain data, not the forbidden "address list". Recorded as a deviation.
- **Q2** Yes. Tier B uses the real liquidated positions at their pre-tx state.
- **Q3** Yes. The market values MockUSDC debt at a constant 1e8. The library keeps debtPrice as an input, and the fork test uses the real capped USDC price. Deviation; note the ~0.02 % gap for F08.
- **Q4** Yes. `lot.seized` = the full seized amount (fee included), and F05 charges no fee in the cross path. Amendment: the lot also stores `protocolFee` from `core()`, and `lotOf` returns it.
- **Q5** Yes, as recommended. The lot is deleted on settle, so the same (user, asset) can be enlisted again in a later closure (tested).
- **Q6** Yes, `withdrawSurplus()`.
- **Q7** Yes, the $1,000 dust rule is mirrored exactly. F09 note: 5 faucet TSLA ≈ $2,070, so every testnet liquidation is a full liquidation.
- **Q8** Yes, the probe stays in Python.

Amendments:
1. D1/D3 stop rule: if fewer than 5 Tier A txs remain after the impl check, stop and report.
2. Tier A also adds the smallest-debt tx. Each Tier A/B case logs its path (target, debt dust, collateral dust, cap, cover binding, deficit). The report lists real-data and mocked-only coverage per path.
3. D2: at block 65,944,386, for each reserve source, assert `latestAnswer() == latestRoundData().answer`. A mismatch goes under Deviations and is reported.
4. Hard gate: if D1 or parity fails, commit nothing for that step. Stop, report the diff with every input, and wait.
5. `nonReentrant` on every state-changing external function. `feeRecipient` and `crossVenue` can never be the market or address(0).
6. I1 stays exact under the handler. One unit test shows that a direct USDC donation makes the left side strictly greater and nothing breaks.
7. Coverage is reported for src/market/ and src/mocks/: 100 % of lines on LiquidationMath; any line below 95 % elsewhere is explained.
8. Commit 13 adds D-021 to DECISIONS (Q1–Q8 and amendments 3 and 4).
- After commit 5: stop and show the parity summary, then wait for a go before commit 6.
