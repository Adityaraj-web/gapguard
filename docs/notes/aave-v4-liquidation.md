# Aave V4 liquidation maths (F05 L1)

Source: `aave/aave-v4` at commit [`c1856d565a7b63b7c7e75a2797064eb981af15f4`](https://github.com/aave/aave-v4/tree/c1856d565a7b63b7c7e75a2797064eb981af15f4) (2026-11-11). Read 2026-12-08. Every formula below links to the exact lines. Nothing here comes from docs, blog posts or memory. `LiquidationMath.sol` ports these lines one to one, and `test/fork/AaveLiquidationParity.fork.t.sol` checks the port against the live spoke.

[LL]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/libraries/LiquidationLogic.sol
[SP]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/Spoke.sol
[SU]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/libraries/SpokeUtils.sol
[SM]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/hub/libraries/SharesMath.sol
[HUB]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/hub/Hub.sol
[AL]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/hub/libraries/AssetLogic.sol
[AO]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/AaveOracle.sol
[PM]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/libraries/math/PercentageMath.sol
[WR]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/libraries/math/WadRayMath.sol
[MU]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/libraries/math/MathUtils.sol

## Verification: source = chain (gate D1, 2026-12-08, `py/scripts/diag_aave_v4_source.py`)
| Contract | Address on Base | How it was verified |
|---|---|---|
| Spoke proxy "Coinbase Stocks" | `0x17905Db0e4A3514467539956c084180616AE7B8D` | EIP-1967 slot → impl below at blocks 51,778,182 (first fixture liquidation), 65,944,386 and 67,319,320 (last) |
| SpokeInstance (impl) | `0x81A73c282faa932DE3B2541CEe19549f4BF13b19` | Sourcify `match` (solc 0.8.28, viaIR, runs 750, cancun, bytecodeHash none) |
| LiquidationLogic (external linked library, `spoke.getLiquidationLogic()`) | `0x88dF535473C5adf1f57789734A05E555F7Deb8DB` | Sourcify `match` (runtime and creation) |
| AaveOracle (`spoke.ORACLE()`) | `0xaBaf048fD7675Ea34a84332371ffd5D55E322A47` | Sourcify `match` |
| Hub proxy | `0xa4d5947Eb727A052bae69C593FfC84247EC9864E` | Sourcify `match` as TransparentUpgradeableProxy |
| HubInstance (impl) | `0xF912A34a97e78EB2B68C602701aAf06226e0D2F6` | **Not on Sourcify (404). Verified by local recompile** (owner-approved, D-021): byte-identical runtime, see below |

The 12 formula files (Spoke, LiquidationLogic, SpokeUtils, UserPositionUtils, AaveOracle, MathUtils, PercentageMath, WadRayMath, OZ Math, Hub, AssetLogic, SharesMath) are byte-identical to GitHub at c1856d5 (keccak per file). The first nine were compared against the Sourcify sources; the three hub files are the ones the recompile used. The impl, library, oracle and hub impl are the same at all three blocks.

**Hub recompile (pre-registered method, owner, 2026-12-08).**
1. On-chain CBOR tail of `0xF912…`: `a164736f6c634300081c` = `{solc: 0.8.28}`, with no ipfs or bzzr hash. So `bytecode_hash = "none"`, and a "metadata hash match" cannot exist.
2. Settings. The repo's `foundry.toml` `compilation_restrictions` give `src/hub/instances/HubInstance.sol` `via_ir = true, optimizer_runs = 22_300`. The globals are solc 0.8.28, evm `cancun`, `bytecode_hash = "none"`. The same file gives SpokeInstance 750 runs, which is exactly what Sourcify shows for the verified spoke, so the two sources agree.
3. Compiled with the official `solc-linux-amd64-v0.8.28+commit.7893614a` (sha256 `9a0fb7e0…6f25`, checked against binaries.soliditylang.org `list.json`). Standard JSON, the 31 source files reachable from HubInstance, viaIR, runs 22300, cancun, `metadata {appendCBOR: true, bytecodeHash: none}`. Wall time 3.2 s, peak RSS 92 MB.
4. Result: **STRONG PASS.** The runtime is 24,353 bytes and identical to `eth_getCode` at all three blocks, CBOR tail included. There are no immutables and no link references, so nothing was masked. Settings set (a) (runs 750) was not needed.

Reproduce: fetch aave-v4 at c1856d5 into a scratch directory (never into this repo), build the standard-JSON input as above, then run `uv run python scripts/diag_aave_v4_source.py --hub-local-runtime <runtime.hex>`.

## Live configuration (gate D2, block 65,944,386, `py/scripts/diag_aave_liquidation.py`)
- `getLiquidationConfig()`: targetHealthFactor `1.24e18`, healthFactorForMaxBonus `0.9e18`, liquidationBonusFactor `9000`.
- Reserves (all on dynamic config key 0):

  | Reserve | CF | maxLiquidationBonus | liquidationFee |
  |---|---|---|---|
  | AAPLc | 7800 | 10550 | 1000 |
  | AMZNc | 7300 | 10550 | 1000 |
  | GOOGLc | 7600 | 10550 | 1000 |
  | METAc | 6500 | 10550 | 1000 |
  | MSFTc | 7900 | 10550 | 1000 |
  | NVDAc | 7000 | 10550 | 1000 |
  | TSLAc | 6500 | 10550 | 1000 |
  | SPCXc | 5500 | 10650 | 1000 |
  | USDC | 0 | 10000 | 0 |

  All values equal `research/spike/data/aave_reserves.csv` and CONTEXT.
- Prices: `AaveOracle._getSourcePrice` reads **`latestAnswer()`** ([AO] L80–88). For the 8 stock sources `latestAnswer() == latestRoundData().answer == getReservePrice` (amendment 3: PASS). USDC ("Capped USDC/USD") has only `latestAnswer`: 0.99954738 at this block.
- `hub.getAssetDrawnIndex(7)` (USDC) = 1.005574825620192939921417903e27.

## Fork mechanics (gate D3, 2026-12-08, `contracts/test/fork/ForkMechanics.fork.t.sol`, `contracts/script/fork_parity.sh`)
**Why per-case CLI forks.** The Coinbase c-tokens (`0xB200…`) have the one-byte code `0xEF`, a Base-native token and
not EVM bytecode. Foundry 1.8.7 runs them only with `--network base` and only on a CLI fork
(`--fork-url … --fork-block-number …`). On a `vm.createSelectFork` fork, even with `--network base`, any call into
them fails with `OpcodeNotFound`. The first D3 design (`createSelectFork(url, txHash)`) therefore failed for every
liquidation that moves c-tokens. Anvil behaves the same way: `--network base` runs them, `--network ethereum` does not.

**Design (owner approval of the D3 redesign).**
- One forge invocation per case, on a CLI fork at block N−1 with `--network base`.
- The test sets the block env to N (`roll`, `warp`, `fee`, `coinbase`, `prevrandao` from the header in the fixture).
- It replays every earlier tx of block N in order. Only type-0x7e deposit (system) txs are skipped; each case file
  lists them under `skipped`.
- It then transacts the case.

**Checks.**
- (a) Fork position, chain id 8453, spoke impl, block env.
- (b) The inner `spoke.liquidationCall` calldata is captured and `LiquidationCall` is emitted.
- (c) `deal` works on USDC.
- (d) A mocked `latestAnswer` reaches AaveOracle.
- (e) Peak RSS.
- (f) A c-token's `balanceOf` and `transfer` run.
- (g) Every earlier tx's success or revert matches its receipt.
- (h) `keccak256(abi.encode(topics, data))` of each replayed `LiquidationCall` equals the receipt's.
- Fixtures store only the (h) hash, because the topics hold the borrower address (owner decision Q1). A grep for all
  10 borrowers decoded at run time finds 0 matches in the committed fixtures.

**Selection** (pre-registered: plan §5 L3 and amendment 2): 11 Tier A cases, plus D3's first direct and first
bot-routed tx. The list is in `test/fixtures/aave_liquidations.json` under `.selection`.

**Result at commit 3.** 12 of 13 cases passed (a)–(h); `0x469c7aa5` was excluded (below). **After the halt fix
(commit `920d93e`): 13 of 13.**
- The D3 direct tx `0xc19f69a6` (318 earlier txs, 48 of them reverted on chain) and the bot-routed tx `0xeae4…a035`
  both pass (b).
- Gate run at commit 3 (`script/fork_parity.sh`, warm cache): 12 of 12 cases, plus F04's fork test; exit 0; peak RSS
  154 MB (under 3 GB); 3 min. The first cold run took 18.6 min. The current figures are under "Parity result" below.

**`0x469c7aa5…7295`: excluded at commit 3, restored by the halt fix.** It is the only Tier A case for collateral
reserve 1.
- Earlier tx #116 of block 53,257,370 is `0x6f1218a7b0c0232e587d9feef7b4e98f54325d936b126cd1dd474d4736a1040a`. It is a
  type-0 ERC-20 `transfer` to `0x4409D339…A368`, a normal EVM token.
- **On chain:** gas limit 42,000, gasUsed 42,000, status 0, no logs, so out of gas.
  `debug_traceTransaction` is not on the Alchemy free tier, so I have no on-chain revert reason.
- **In the replay:** the transfer frame got 20,368 gas (42,000 − 21,632 intrinsic) and ended `[OutOfGas]`, so the
  replay matches the chain. This is **not a gas-metering difference**.
- **Cause of the commit-3 mismatch:** the state diff (`AccountAccess.reverted`, Foundry 1.8.7) marks frames that end in
  REVERT but not halts. The frame and its storage writes were recorded with `reverted = false`.
- **Fix (owner fix commit, 2026-12-08).** A tx failed if its top frame reverted *or* halted. A halt is read from
  `vm.lastCallGas()` after `vm.transact`: the frame had execution gas (`gasLimit > 0`) and ended with
  `gasRemaining == 0`. Debug-trace recording (`isOutOfGas`) was the other option, but it needs `-vvv`.
  - The owner's first form, "gas used == gas limit", read 5 plain transfers in this block as failed. Each had a gas
    limit of exactly 21,000, so the frame had 0 gas. Hence the `gasLimit > 0` condition.
  - `lastCallGas` records calls, not creates. After a contract-creation tx it still holds the test's previous call:
    `0xa2e94fe0…` in block 52,916,796 showed a 9.08e18 frame for a 3,000,000-gas tx, and the gas diagnostic underflowed
    on case `0xbb555aeb`. A frame larger than the tx's gas limit is therefore not used. For such txs only the revert
    check applies, and the count is logged per case.
  - **Remaining blind spots:**
    - A create that halts is not detected.
    - A call that succeeds after spending exactly all of a non-zero frame would read as failed. That is a false
      mismatch, never a silent pass.
  - **Regression tests:**
    - `test_case_D3_detectorHaltRegression`: the state diff alone does not flag `0x6f1218a7`; its frame is 20,368 gas
      and ends with 0 remaining.
    - `test_case_D3_detectorHaltReadsFailed`: `replayOne` reads it as failed, with replay gasUsed = 42,000. #5, a
      21,000-gas transfer, reads as success.
    - `test_case_D3_detectorRegression` (`0xc19f69a6`): #0 is a known success, #9 a known REVERT.
- **Diagnostic only, not a pass rule:** the replay's gasUsed against the receipt's, per case, is in the gate log.
- **Outcome:** (g) 0 mismatches over 366 earlier txs (23 failed, as on chain), (h) equal, Tier A parity 22/22 on the
  debt-dust path. Moved from `selection.tierAExcluded` to `selection.tierARestored`, with its history.

**Revert detector, first version.** It took the lowest-depth access record. That record is the cheatcode address
itself (kind Extcodesize), so it read real reverts as successes. It now takes the first Call or Create, off the
cheatcode address, at the lowest depth.

**Memory.** Each earlier tx is replayed in an external self-call (`replayOne`). With 318 decoded state diffs in one
frame, the test hit `MemoryOOG` at the 2^30 test gas limit.

**One `to` is an EOA.** One address, used by 5 txs including `0x469c`, has EIP-7702 delegation code (`0xef0100…`,
23 bytes). It is a liquidator's own account, not a borrower. The fixture stores `to` only for contracts. An EOA `to`
is stored as `toKind` (`eoa7702` or `eoa`) plus `toHash` = keccak(address) (owner fix item 5).

## Parity result (gate L3, HARD GATE; `script/fork_parity.sh`)
Exact, 0 wei, on every compared field; no tolerance, nothing tuned.
- **Tier A** (11 real liquidations, replayed): 22 fields each (spoke HF, collateral and debt values, counts, hub
  previewRemoveByShares, bonus, outcome, the 7 `LiquidationCall` fields, fee shares, the collateral and USDC transfers,
  deficit, and the CSV's CF, bonus and fee): **242/242**.
- **Tier B** (the 3 largest-debt Tier A positions, all collateral prices mocked by one common factor to HF ~0.95,
  ~0.85, ~0.3, and cover at half the debt to target; fresh liquidator): 19 fields each, **228/228**. Plus the
  pre-registered dust scenarios on `0xd9a8d2f5`: mustNotLeaveDust (cover = full debt − 1) **19/19**, but it does not
  revert (the position is collateral-capped at real prices); collDust is unreachable on that position (no factor
  0.995^i, i ≤ 1379). Both are left to the L1 unit tests (owner-accepted).
- After every Tier B scenario no mocked price remains (`vm.revertToState` does not undo mocks; checked, and a control
  test pins the Foundry behaviour).

**Path coverage, real (Tier A) vs mocked (Tier B):**

| Path | Real | Mocked |
|---|---|---|
| target | 1 | 4 |
| debt dust | 7 | 2 |
| cap | 5 | 7 |
| cover binding | 3 | 3 |
| deficit | 0 | 2 |
| max bonus (HF ≤ 0.9) | 0 | 6 |
| premium debt > 0 | 1 | 0 |
| MustNotLeaveDust revert | 0 | 0 (unreachable; L1 only) |
| collateral dust | 0 | 0 (unreachable; L1 only) |

Collateral reserves with a real (Tier A) case: 0 AAPLc (2), 1 AMZNc (1: `0x469c7aa5`, restored by the halt fix; before
it, reserve 1 had none), 2 GOOGLc (1), 4 MSFTc (3), 5 NVDAc (2), 6 TSLAc (1), 8 SPCXc (1). Reserve 3 (METAc) has
none.

**Gas.** Replay gasUsed vs the receipts is a diagnostic only: 969 of 997 earlier txs equal, 27 differ, 1 contract
creation has no frame gas. `fork_parity.sh` prints one `GASDIFF` line per differing tx (with whether it touched a
c-token); all 27 are in the appendix. F08 must compare state and logs, never gas (CONTEXT).

## Units
| Quantity | Unit |
|---|---|
| Prices | 8 decimals |
| Value | 1e26 = $1 ([SU] L28–40) |
| Health factor | WAD |
| CF, bonus factor, liquidation fee | BPS (1e4 = 100 %) |
| Bonus | BPS above 1e4 (10550 = +5.5 %) |
| Debt | asset units × RAY (`drawnShares * drawnIndex + premiumDebtRay`) |

## Formulas
| # | Quantity | Formula (exact) | Rounding | Source |
|---|---|---|---|---|
| F1 | Value | `amount * price * 10^(18 − decimals)` | exact | [SU L34–40][SU] |
| F2 | Collateral value | `toValue(hub.previewRemoveByShares(suppliedShares))`, only if CF > 0 and shares > 0; counted in `activeCollateralCount` | floor (against the user) | [SP L728–751][SP] |
| F3 | Debt value | `totalDebtValueRay = Σ toValue(drawnShares * drawnIndex + premiumDebtRay)` | exact | [SP L754–766][SP] |
| F4 | Health factor | `mulDiv((Σ CF * collValue).bpsToWad(), RAY, totalDebtValueRay, Floor)`; no debt → `type(uint256).max` | floor | [SP L769–781][SP] |
| F5 | Liquidatable | `HF < 1e18` | – | [LL L544–547, L182][LL] |
| F6 | Borrow and withdraw check | `HF ≥ 1e18` after the action (CF is borrow limit and liquidation threshold) | – | [SP L686–696, L263–265, L296][SP] |
| F7 | Bonus | `hf ≤ hfForMaxBonus` → `maxB`; else `minB = (maxB − 1e4).percentMulDown(bonusFactor) + 1e4`, `minB + (maxB − minB).mulDivDown(1e18 − hf, 1e18 − hfForMaxBonus)` | floor, floor | [LL L312–333][LL] |
| F8 | Debt to target (asset units × RAY) | `penalty = bonus.bpsToWad().percentMulUp(CF)`; `mulDiv(totalDebtValueRay, debtUnit * (targetHF − hf), (targetHF − penalty) * debtPrice.toWad(), Ceil)` | ceil | [LL L795–813][LL] |
| F9 | Premium first | `prem = debtRayToTarget.roundRayUp().min(premiumDebtRay)`; if `debtToCover < prem.fromRayUp()` then `prem = debtToCover.toRay()` | up | [LL L750–755][LL] |
| F10 | Drawn shares | if `prem == premiumDebtRay && prem < debtRayToTarget`: `min((debtRayToTarget − prem).divUp(index), mulDiv(debtToCover − prem.fromRayUp(), RAY, index, Floor), drawnShares)`, else 0 | ceil / floor | [LL L757–773][LL] |
| F11 | Debt dust | `drawn < drawnShares && toValue((drawnShares − drawn) * index + premiumDebtRay − prem) < 1000e26 * RAY` → take all drawn shares and all premium (target bypassed). **$1,000.** | – | [LL L775–788, L185][LL] |
| F12 | Collateral shares to liquidate | `coll = mulDiv(drawn * index + prem, debtPrice * collUnit * bonus, debtUnit * collPrice * 1e4 * RAY, Floor)`; `shares = hub.previewAddByAssets(coll)` | floor, floor | [LL L707–729][LL] |
| F13 | Collateral dust and cap | if `shares < supplied`: `collDust = toValue(previewRemoveByShares(supplied − shares)) < 1000e26`. If `shares > supplied` or (`collDust` and `drawn < drawnShares`): `shares = supplied`; `debtRay = mulDiv(previewAddByShares(supplied), collPrice * debtUnit * 1e4 * RAY, debtPrice * collUnit * bonus, Ceil)`. If `debtRay ≤ premiumDebtRay`: `prem = debtRay.roundRayUp().min(premiumDebtRay)`, `drawn = 0`. Else `prem = premiumDebtRay`, `drawn = (debtRay − prem).divUp(index)`; if `drawn > drawnShares`: `drawn = drawnShares`, `shares = F12(drawn, prem).min(supplied)` | ceil, up | [LL L612–681][LL] |
| F14 | Must not leave dust | `require(debtToCover ≥ drawn.rayMulUp(index) + prem.fromRayUp())` else `MustNotLeaveDust()` | up | [LL L684–688][LL] |
| F15 | Fee split | `toLiquidator = shares − shares.mulDivUp(fee * (bonus − 1e4), bonus * 1e4)`; `feeShares = shares − toLiquidator` (paid to the hub) | fee up (against the liquidator) | [LL L690–694, L479–482][LL] |
| F16 | Debt repaid | `drawn.rayMulUp(index) + prem.fromRayUp()`, pulled from the liquidator with `msg.sender` = spoke | up | [LL L505–511][LL] |
| F17 | Collateral out | `amountRemoved = previewRemoveByShares(shares)`; the liquidator gets `previewRemoveByShares(toLiquidator)` if `toLiquidator < shares`, else `amountRemoved` | floor | [LL L455–477][LL] |
| F18 | Deficit | `collEmpty && activeCollateralCount ≤ 1 && (!debtEmpty \|\| borrowCount > 1)` → `ReportDeficit` on every debt reserve | – | [LL L816–826][LL]; [SP L375–383][SP] |
| F19 | Shares | `toSharesDown/Up(a) = mulDiv(a, S + 1e6, A + 1e6, Floor/Ceil)`; `toAssetsDown/Up(s) = mulDiv(s, A + 1e6, S + 1e6, …)`; previewAddByAssets = sharesDown, previewAddByShares = assetsUp, previewRemoveByShares = assetsDown (A = totalAddedAssets, S = addedShares) | as named | [SM L13–62][SM]; [HUB L456–473][HUB]; [AL L99–128][AL] |
| F20 | Validation | user ≠ liquidator; debtToCover > 0; supplied > 0; drawn > 0; CF > 0 and collateral enabled. Config: `targetHF ≥ 1e18`, `bonusFactor ≤ 1e4`, `hfForMaxBonus < 1e18`. Reserve: `CF < 1e4`, `maxB ≥ 1e4`, `maxB.percentMulUp(CF) < 1e4`, `fee ≤ 1e4` | – | [LL L534–551][LL]; [SP L109–118, L921–930][SP] |
| F21 | Price | `source.latestAnswer()`, required > 0 | – | [AO L80–88][AO] |

Helpers:
- [PM] `percentMulDown` L15, `percentMulUp` L32
- [WR] `rayMulUp` L88, `toWad` L132, `toRay` L146, `fromRayUp` L167, `bpsToWad` L177, `roundRayUp` L205
- [MU] `divUp` L86, `mulDivDown` L98, `mulDivUp` L114
- `Math.mulDiv` is OpenZeppelin's (vendored copy verified above)

**No close factor.** Only the target HF, the $1,000 dust rule (F11, F13) and the collateral cap (F13) limit a liquidation.

## How Gapguard uses it
`GapguardMarket` has no interest and no hub shares. It calls the port in identity mode:
- `drawnIndex = RAY`, `premiumDebtRay = 0`, hub totals `A = S = 0`, so every F19 conversion is `x * 1e6 / 1e6 = x`
- USDC debt is priced at a constant `1e8` (D-021; Aave uses the capped USDC/USD feed: 0.99979 at block 67,002,122 (snapshot JSON) and 0.99954738 at block 65,944,386 (D2), so about 0.02–0.05 % apart; noted for F08)

The fork test runs the same core with the real index, premium, hub totals and USDC price.

The F08 vectors (`contracts/test/vectors/liquidation.json`, 155 cases) use the same identity mode. Paths: target 38,
debt dust 23, cap 15 (12 with deficit), collateral dust 2, cover binding 50, MustNotLeaveDust 27; bonus regions max 57,
interpolated 77, near one 21. A binding cover that forces the collateral-dust branch reverts MustNotLeaveDust: the
branch takes the whole collateral and recomputes the repay above the cover (F13, F14), which two crafted cases pin.

## Appendix: replay gas differences (diagnostic only)
The 27 earlier txs (same block, before the liquidation) whose Anvil replay gasUsed differs from the Base receipt, from
the final `script/fork_parity.sh` run of 2026-12-08 (`GASDIFF` lines). Block and receipt gas come from the committed
`contracts/test/fixtures/aave_cases/<tx>.json` (receipt gas cross-checked: equal for all 27). Diff = replay − receipt.
"Touches c-token" means the replay called an address whose code is the one byte `0xEF`.

Summary: c-token txs 17 (min −125,000, median +100, max +300); other txs 10 (min −894,147, median −858.5, max +74,200).
Large differences on non-c-token txs may mean a different execution path for unrelated txs; F08 must verify the state
of the positions it uses, not assume whole-block fidelity.

| Tx hash | Block | Receipt gas | Replay gas | Diff | Touches c-token |
|---|---|---|---|---|---|
| `0x3116fa29be21a9c59fb08d69a964e4ebc46b7b8aea8f20565ff34a9cef52d0a1` | 51,778,182 | 957,754 | 955,154 | -2,600 | yes |
| `0x609e189d7adfe15ab7e483f352a00697266c601bbf31657bc310b121396d6b3e` | 51,778,182 | 33,290 | 32,323 | -967 | no |
| `0xb53856d77c91e76627603356ad2e4368896125f077d90a67623f0fb18724093b` | 51,778,182 | 789,066 | 664,066 | -125,000 | yes |
| `0x154bc8e2c6b132440ad58260cb7cfb2734f513a0effc1efcadefba204a2fd6dc` | 52,037,586 | 22,250 | 21,500 | -750 | no |
| `0xd3aefe3589501feb09ad02c48ec22443f6614813f70063feb713e39d55bd0012` | 52,916,796 | 175,842 | 175,942 | +100 | yes |
| `0xe77ecdffa1d5c1a255a4a094baf8e543a4acb522f7e2633505abbd9989831da1` | 52,916,796 | 481,651 | 385,321 | -96,330 | no |
| `0x1491f03390011d981e3f96ed9885be2de28e1d96482a4568121083ae4fb21c58` | 53,257,370 | 508,143 | 508,343 | +200 | yes |
| `0x21409e52d1e4accad358301a631ff0227a55ba789d128d254dc92f14a0cb93fb` | 53,257,370 | 1,097,093 | 202,946 | -894,147 | no |
| `0x2e1c46e56b990d21a5187542f34b1d94f387347c8d7ed226d3067b83ab289cf7` | 53,257,370 | 243,711 | 243,811 | +100 | yes |
| `0xb3c6f82c6f911dc33c25f988d7f935fe5c36d51121e8010063e7d235272bef21` | 53,257,370 | 347,427 | 347,627 | +200 | yes |
| `0xb5c2357cd6f4d94df8297974cb5958358d52ce38888fed68ce877ac732ac4d29` | 53,257,370 | 365,459 | 365,559 | +100 | yes |
| `0xccfb8a2cfca9258e518a380f50e3b8815209745f0574edd250667d2272c0c4b7` | 53,257,370 | 1,282,177 | 1,282,417 | +240 | yes |
| `0xd1cda9690850adc6ee248afba0ca86a0a767b6ac947113691ca101609264f216` | 53,257,370 | 274,010 | 274,110 | +100 | yes |
| `0xdabbaa99c3cacc5ab66671eff5d9a6dd5f1e704631e3e2b5fc2197e719757e60` | 53,257,370 | 359,272 | 359,472 | +200 | yes |
| `0xe16e75ddd4f4b77b75e2bb634c5b57e577427ecf8a764c2064ca0b0b8d8daba7` | 53,257,370 | 274,047 | 274,147 | +100 | yes |
| `0xecdb114a757157bc6323d4e8164b30c992c8c0543600b68ca09d6515c04a60a0` | 53,257,370 | 487,768 | 488,068 | +300 | yes |
| `0xf947d0e9245f8d7de04241449432ed7e2d72c64e80e47789018b9873eee7b8e8` | 53,257,370 | 1,144,795 | 1,218,995 | +74,200 | no |
| `0xffb6389d0e7b0082e0f8648efb36af146c5362bd860023bf89f02ff8d0990049` | 53,257,370 | 245,607 | 245,707 | +100 | yes |
| `0xc936ce08b93b3103aa6199dd8b3cdd748d7005ea7cb54d86c8952be0282e913c` | 62,133,755 | 365,616 | 365,816 | +200 | yes |
| `0x1c88550ca42d87704222e45475f243e0b5e30740babdc9698c207376010a9af9` | 65,597,308 | 22,880 | 22,146 | -734 | no |
| `0x39c565ae686dfcbd1cb471ec1d4b60824677f0a776879ee672c9d173005f1eec` | 65,597,308 | 22,880 | 22,146 | -734 | no |
| `0xc88df8c2e2447c7969cc51d748bb860bed5625a2f398147731479666aa4af2a6` | 65,597,308 | 32,780 | 26,386 | -6,394 | no |
| `0xd31c2d1875e513431663b8e5d8e1fc925afc359a0ce84637613e59a79956dfb9` | 65,597,308 | 22,880 | 22,146 | -734 | no |
| `0xedfbccecba3f26852463f0ed39bf9130f6c835a79a0b314747e843c6ab05acaf` | 65,597,308 | 384,616 | 384,716 | +100 | yes |
| `0xcb63bb47eb2ebb89c8966cd019800f03373c058927240fc12f12aa8597b9bc85` | 67,319,320 | 376,912 | 377,012 | +100 | yes |
| `0xf5126c0e3bfe635b8dd92898d1031c5e07cd5724b05c13023c65f6058f591c6b` | 67,319,320 | 27,400 | 23,560 | -3,840 | no |
| `0xf87a2b3fe4eb6442f0f0e52832c3b43d71e7219663bb16c2df784faef1f03c33` | 67,319,320 | 357,204 | 357,304 | +100 | yes |
