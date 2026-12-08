// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";

/// External wrapper so reverts can be asserted.
contract LMHarness {
    function calculate(LM.CoreParams memory p) external pure returns (LM.Amounts memory) {
        return LM.calculate(p);
    }

    function validateLiquidationConfig(LM.LiquidationConfig memory c) external pure {
        LM.validateLiquidationConfig(c);
    }

    function validateCollateralConfig(uint256 cf, uint256 maxB, uint256 fee) external pure {
        LM.validateCollateralConfig(cf, maxB, fee);
    }

    function divUp(uint256 a, uint256 b) external pure returns (uint256) {
        return LM.divUp(a, b);
    }

    function mulDivUp(uint256 a, uint256 b, uint256 c) external pure returns (uint256) {
        return LM.mulDivUp(a, b, c);
    }

    function toValue(uint256 a, uint256 d, uint256 p) external pure returns (uint256) {
        return LM.toValue(a, d, p);
    }
}

/// F05 L1: LiquidationMath against hand-computed values and the source's rounding directions.
/// Expected values come from an independent exact-integer reimplementation of the F-table
/// (docs/notes/aave-v4-liquidation.md), written in Python from the aave-v4 source at commit c1856d5; each case lists its inputs.
/// Live config (D2, block 65,944,386): target 1.24e18, HF for max bonus 0.9e18, bonus factor 9000;
/// TSLAc CF 6500, max bonus 10550, fee 1000. USDC: 6 decimals, price 1e8 (identity mode, Q3).
contract LiquidationMathTest is Test {
    uint256 constant WAD = 1e18;
    uint256 constant RAY = 1e27;
    uint256 constant TARGET = 1.24e18;
    uint256 constant HF_MAX_B = 0.9e18;
    uint256 constant BF = 9000;
    uint256 constant CF = 6500;
    uint256 constant MAX_B = 10550;
    uint256 constant FEE = 1000;
    uint256 constant USD = 1e8; // 8-decimal price of $1

    LMHarness h;

    function setUp() public {
        h = new LMHarness();
    }

    function _cfg() internal pure returns (LM.LiquidationConfig memory) {
        return LM.LiquidationConfig(TARGET, HF_MAX_B, BF);
    }

    function _tsla(uint256 amount, uint256 priceUsd) internal pure returns (LM.MarketCollateral memory) {
        return LM.MarketCollateral(amount, priceUsd * USD, 18, CF, MAX_B, FEE);
    }

    function _one(LM.MarketCollateral memory c) internal pure returns (LM.MarketCollateral[] memory cs) {
        cs = new LM.MarketCollateral[](1);
        cs[0] = c;
    }

    function _liq(LM.MarketCollateral[] memory cs, uint256 i, uint256 debt, uint256 cover)
        internal
        pure
        returns (LM.Amounts memory a, LM.AccountData memory acct)
    {
        return LM.marketLiquidation(cs, i, debt, USD, 6, cover, _cfg());
    }

    // -------------------------------------------------------------------------------- bonus (F7)

    function test_bonus_maxAtAndBelowHfForMaxBonus() public pure {
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, HF_MAX_B, MAX_B), MAX_B);
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, 0.5e18, MAX_B), MAX_B);
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, 0, MAX_B), MAX_B);
    }

    /// minB = (550 * 9000 / 1e4) + 1e4 = 10495; at HF 1 - 1 wei the interpolation adds 55 * 1 / 1e17 = 0.
    function test_bonus_minJustBelowOne() public pure {
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, WAD - 1, MAX_B), 10495);
    }

    /// 0.95: 10495 + floor(55 * 0.05 / 0.1) = 10495 + 27; 0.9425: 10495 + floor(55 * 0.0575 / 0.1) = 10526.
    function test_bonus_handInterpolated() public pure {
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, 0.95e18, MAX_B), 10522);
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, 0.9425e18, MAX_B), 10526);
        assertEq(LM.liquidationBonus(HF_MAX_B, BF, 0.95e18, 10650), 10585 + 32); // SPCX: minB 10585, 65 * 0.5
    }

    function testFuzz_bonus_nonIncreasingInHf(uint256 a, uint256 b, uint256 maxB, uint256 bf) public pure {
        maxB = bound(maxB, 1e4, 2e4);
        bf = bound(bf, 0, 1e4);
        a = bound(a, 0, WAD - 1);
        b = bound(b, a, WAD - 1);
        assertGe(LM.liquidationBonus(HF_MAX_B, bf, a, maxB), LM.liquidationBonus(HF_MAX_B, bf, b, maxB));
    }

    function testFuzz_bonus_withinMinMax(uint256 hf, uint256 maxB, uint256 bf) public pure {
        maxB = bound(maxB, 1e4, 2e4);
        bf = bound(bf, 0, 1e4);
        hf = bound(hf, 0, WAD - 1);
        uint256 minB = (maxB - 1e4) * bf / 1e4 + 1e4;
        uint256 got = LM.liquidationBonus(HF_MAX_B, bf, hf, maxB);
        assertGe(got, minB);
        assertLe(got, maxB);
    }

    // -------------------------------------------------------------------------------- health factor (F1–F4)

    /// 10 TSLA at $400 ($4,000) against 2,000 USDC: 0.65 * 4000 / 2000 = 1.3.
    function test_hf_single_handComputed() public pure {
        LM.AccountData memory a = LM.marketAccountData(_one(_tsla(10e18, 400)), 2000e6, USD, 6);
        assertEq(a.healthFactor, 1.3e18);
        assertEq(a.totalCollateralValue, 4000e26);
        assertEq(a.totalDebtValueRay, 2000e26 * RAY);
        assertEq(a.activeCollateralCount, 1);
        assertEq(a.borrowCount, 1);
    }

    /// 10 TSLA at $400 (CF 0.65) + 5 AMZN at $200 (CF 0.73) + 1 unit of a CF-0 token, 2,500 USDC:
    /// (2600 + 730) / 2500 = 1.332; the CF-0 reserve is not active and adds no value.
    function test_hf_multi_handComputed() public pure {
        LM.MarketCollateral[] memory cs = new LM.MarketCollateral[](3);
        cs[0] = _tsla(10e18, 400);
        cs[1] = LM.MarketCollateral(5e18, 200 * USD, 18, 7300, 10550, 1000);
        cs[2] = LM.MarketCollateral(1e6, USD, 6, 0, 10550, 1000);
        LM.AccountData memory a = LM.marketAccountData(cs, 2500e6, USD, 6);
        assertEq(a.healthFactor, 1.332e18);
        assertEq(a.totalCollateralValue, 5000e26);
        assertEq(a.activeCollateralCount, 2);
    }

    function test_hf_noDebt_isMax() public pure {
        LM.AccountData memory a = LM.marketAccountData(_one(_tsla(10e18, 400)), 0, USD, 6);
        assertEq(a.healthFactor, type(uint256).max);
        assertEq(a.borrowCount, 0);
    }

    /// HF = floor(sum(cf * value) * 1e14 * RAY / debtValueRay), checked with 512-bit products; HF rises with price.
    function testFuzz_hf_floorAndMonotoneInPrice(uint256 amt, uint256 p1, uint256 p2, uint256 debt) public pure {
        amt = bound(amt, 1, 1e30);
        p1 = bound(p1, 1, 1e14);
        p2 = bound(p2, p1, 1e14);
        debt = bound(debt, 1, 1e18);
        LM.MarketCollateral[] memory cs = _one(LM.MarketCollateral(amt, p1, 18, CF, MAX_B, FEE));
        LM.AccountData memory a = LM.marketAccountData(cs, debt, USD, 6);
        uint256 num = CF * amt * p1 * 1e14; // bpsToWad(cf * value)
        // floor: hf * D <= num * RAY < (hf + 1) * D
        _assertFloor(a.healthFactor, num, RAY, a.totalDebtValueRay);
        cs[0].price = p2;
        assertGe(LM.marketAccountData(cs, debt, USD, 6).healthFactor, a.healthFactor);
    }

    // -------------------------------------------------------------------------------- liquidation paths (F8–F17)

    /// 100 TSLA at $290 against 20,000 USDC: HF 0.9425, bonus 10526, penalty 1.0526 * 0.65 = 0.68419;
    /// debtRayToTarget = ceil(2e56 * 1e6 * 0.2975e18 / (0.55581e18 * 1e26)).
    function test_debtToTarget_handComputed() public pure {
        assertEq(
            LM.debtToTargetHealthFactor(20000e26 * RAY, 1e6, USD, CF, 10526, 0.9425e18, TARGET),
            10705097065543980856767600438998938487
        );
    }

    function test_targetPath_reachesTarget() public pure {
        (LM.Amounts memory a, LM.AccountData memory acct) =
            _liq(_one(_tsla(100e18, 290)), 0, 20000e6, type(uint256).max);
        assertEq(acct.healthFactor, 0.9425e18);
        assertEq(a.liquidationBonus, 10526);
        assertEq(a.drawnSharesToLiquidate, 10705097066);
        assertEq(a.repay, 10705097066);
        assertEq(a.seized, 38855810936798620689);
        assertEq(a.toLiquidator, 38661642624498068964);
        assertEq(a.protocolFee, 194168312300551725);
        LM.AccountData memory after_ =
            LM.marketAccountData(_one(_tsla(100e18 - a.seized, 290)), 20000e6 - a.repay, USD, 6);
        assertGe(after_.healthFactor, TARGET);
        assertLt(after_.healthFactor, TARGET + 1e12);
    }

    /// On the target path (no dust, no cap, cover not binding) HF after lies in [target, target + delta], where delta
    /// is the HF change from one more debt unit plus one more collateral unit. The source never promises HF <= target:
    /// it rounds the debt up (Ceil), then the collateral down.
    function testFuzz_targetPath_hfAfterInBand(uint256 amt, uint256 price, uint256 debt) public pure {
        amt = bound(amt, 1e18, 1e24);
        price = bound(price, 10 * USD, 2000 * USD);
        uint256 collValue = amt * price / 1e8 / 1e12; // in USDC units
        // HF in (0.9, 1): debt between 0.65 and 0.72 of the collateral value
        debt = bound(debt, collValue * 65 / 100 + 1, collValue * 72 / 100);
        LM.MarketCollateral[] memory cs = _one(LM.MarketCollateral(amt, price, 18, CF, MAX_B, FEE));
        LM.AccountData memory acct = LM.marketAccountData(cs, debt, USD, 6);
        vm.assume(acct.healthFactor < WAD);
        (LM.Amounts memory a,) = LM.marketLiquidation(cs, 0, debt, USD, 6, type(uint256).max, _cfg());
        vm.assume(a.seized < amt && a.repay < debt); // target path: neither everything nor the cap
        vm.assume(LM.toValue((amt - a.seized), 18, price) >= 1000e26 && LM.toValue((debt - a.repay), 6, USD) >= 1000e26);
        cs[0].amount = amt - a.seized;
        uint256 hfAfter = LM.marketAccountData(cs, debt - a.repay, USD, 6).healthFactor;
        assertGe(hfAfter, TARGET, "reaches target");
        // delta: HF gain from one more repaid debt unit and one fewer seized collateral unit
        cs[0].amount = amt - a.seized + 1;
        uint256 hfPlus = LM.marketAccountData(cs, debt - a.repay - 1, USD, 6).healthFactor;
        cs[0].amount = amt - a.seized;
        uint256 hfMinus = LM.marketAccountData(cs, debt - a.repay + 1, USD, 6).healthFactor;
        assertLe(hfAfter, TARGET + (hfPlus - hfMinus) + 1, "within one unit of the target");
    }

    /// Repay = ceil, seized = floor, fee = ceil, debt-to-target = ceil, against 512-bit products. No rounding favours
    /// the borrower beyond what the source does.
    function testFuzz_rounding_matchesSourceDirections(uint256 amt, uint256 price, uint256 debt) public pure {
        amt = bound(amt, 1e18, 1e24);
        price = bound(price, 10 * USD, 2000 * USD);
        uint256 collValue = amt * price / 1e8 / 1e12;
        debt = bound(debt, collValue * 65 / 100 + 1, collValue * 99 / 100);
        LM.MarketCollateral[] memory cs = _one(LM.MarketCollateral(amt, price, 18, CF, MAX_B, FEE));
        LM.AccountData memory acct = LM.marketAccountData(cs, debt, USD, 6);
        vm.assume(acct.healthFactor < WAD);
        (LM.Amounts memory a,) = LM.marketLiquidation(cs, 0, debt, USD, 6, type(uint256).max, _cfg());
        uint256 b = a.liquidationBonus;
        // debt to target: ceil(D * 1e6 * (T - hf) / ((T - pen) * price * 1e18))
        uint256 pen = Math.ceilDiv(b * 1e14 * CF, 1e4);
        uint256 toT = LM.debtToTargetHealthFactor(acct.totalDebtValueRay, 1e6, USD, CF, b, acct.healthFactor, TARGET);
        _assertCeil(toT, acct.totalDebtValueRay, 1e6 * (TARGET - acct.healthFactor), (TARGET - pen) * USD * WAD);
        // seized is floor(repay * RAY * price_d * unit_c * b / (unit_d * price_c * 1e4 * RAY)) unless the cap path set it
        if (a.seized < amt) {
            _assertFloor(a.seized, a.repay * RAY, USD * 1e18 * b, 1e6 * price * 1e4 * RAY);
        }
        // fee shares = ceil(seized * fee * (b - 1e4) / (b * 1e4))
        _assertCeil(a.protocolFee, a.seized, FEE * (b - 1e4), b * 1e4);
        assertEq(a.seized, a.toLiquidator + a.protocolFee);
    }

    /// 10 TSLA at $290 against 2,000 USDC: to target ~1,070.51 USDC leaves ~$929 < $1,000, so all debt is taken.
    function test_dust_debtRemainder_liquidatesAll() public pure {
        (LM.Amounts memory a,) = _liq(_one(_tsla(10e18, 290)), 0, 2000e6, type(uint256).max);
        assertEq(a.repay, 2000e6);
        assertEq(a.drawnSharesToLiquidate, 2000e6);
        assertEq(a.seized, 7259310344827586206);
        assertEq(a.toLiquidator, 7223034482758620688);
        assertEq(a.protocolFee, 36275862068965518);
    }

    /// 14 TSLA at $290 + 40 AMZN at $200 (CF 0.73) against 8,500 USDC, liquidating TSLA: HF 0.99753, bonus 10496;
    /// to target would leave < $1,000 of TSLA, so all 14 TSLA go and the debt taken rises to match (ceil).
    function test_dust_collRemainder_takesAllCollateral() public pure {
        LM.MarketCollateral[] memory cs = new LM.MarketCollateral[](2);
        cs[0] = _tsla(14e18, 290);
        cs[1] = LM.MarketCollateral(40e18, 200 * USD, 18, 7300, 10550, 1000);
        (LM.Amounts memory a, LM.AccountData memory acct) = _liq(cs, 0, 8500e6, type(uint256).max);
        assertEq(acct.healthFactor, 997529411764705882);
        assertEq(a.liquidationBonus, 10496);
        assertEq(a.seized, 14e18);
        assertEq(a.repay, 3868140244);
        assertEq(a.toLiquidator, 13933841463414634146);
        assertEq(a.protocolFee, 66158536585365854);
    }

    /// Cover 1,500 USDC on the 2,000 USDC position: the debt-dust rule needs all 2,000.
    function test_mustNotLeaveDust_reverts() public {
        LM.MarketCollateral[] memory cs = _one(_tsla(10e18, 290));
        LM.AccountData memory acct = LM.marketAccountData(cs, 2000e6, USD, 6);
        vm.expectRevert(LM.MustNotLeaveDust.selector);
        h.calculate(_identityParams(cs[0], acct, 2000e6, 1500e6));
    }

    /// 100 TSLA at $150 against 20,000 USDC: HF 0.4875 (max bonus); the collateral is worth less than debt * bonus,
    /// so all of it goes and the debt taken is ceil(15,000 / 1.055) = 14,218.009479 USDC.
    function test_cap_collateralInsufficient() public pure {
        (LM.Amounts memory a, LM.AccountData memory acct) =
            _liq(_one(_tsla(100e18, 150)), 0, 20000e6, type(uint256).max);
        assertEq(acct.healthFactor, 0.4875e18);
        assertEq(a.liquidationBonus, MAX_B);
        assertEq(a.seized, 100e18);
        assertEq(a.repay, 14218009479);
        assertEq(a.toLiquidator, 99478672985781990521);
        assertEq(a.protocolFee, 521327014218009479);
    }

    /// All debt taken (HF 0.68575, max bonus): the collateral for it, floor(268,459.123646 * 1.055 / 303), lands 3 wei
    /// below the supplied 934.733912364785478550 TSLA. Those 3 wei are dust, but the collateral-dust rule needs
    /// drawn < drawnShares (LL L628), so they stay with the borrower.
    function test_allDebt_collateralJustBelowSupplied() public pure {
        (LM.Amounts memory a, LM.AccountData memory acct) =
            _liq(_one(_tsla(934733912364785478550, 303)), 0, 268459123646, type(uint256).max);
        assertEq(acct.healthFactor, 0.68575e18);
        assertEq(a.repay, 268459123646);
        assertEq(a.seized, 934733912364785478547);
        assertEq(a.toLiquidator, 929860891968570957094);
    }

    /// LL L659–679: in the cap path, ceil rounding takes drawn shares one past the position's debt; they are capped
    /// at the debt and the collateral recomputed. This needs hub shares worth less than one asset (A < S), a max
    /// bonus of exactly 1e4 and a remainder right at the $1,000 boundary: here dRay / RAY rounds up to
    /// 10,999,000,001 against 10,999,000,000 drawn shares. Cover 9,999 USDC then cannot pay the full debt, so the
    /// source reverts MustNotLeaveDust (independent reference: same outcome).
    function test_cap_drawnRoundedPastDebt_reverts() public {
        LM.CoreParams memory p = LM.CoreParams({
            collateralHub: LM.HubTotals(792095539332611073367, 1085357124237798128657),
            suppliedShares: 51613753613048310957,
            collateralAssetDecimals: 18,
            collateralAssetPrice: 292 * USD,
            drawnShares: 10999000000,
            premiumDebtRay: 0,
            drawnIndex: RAY,
            totalDebtValueRay: 1001099900000000000000000000000000000000000000000000000000000, // + another debt
            debtAssetDecimals: 6,
            debtAssetPrice: USD,
            debtToCover: 9999000000,
            collateralFactor: 4000,
            healthFactorForMaxBonus: HF_MAX_B,
            liquidationBonusFactor: BF,
            maxLiquidationBonus: 1e4,
            targetHealthFactor: TARGET,
            healthFactor: 439476619666029,
            liquidationFee: FEE
        });
        vm.expectRevert(LM.MustNotLeaveDust.selector);
        h.calculate(p);
    }

    /// Cover 5,000 USDC on the target-path position: drawn = cover; seized = floor(5000 * 1.0526 / 290).
    function test_coverBinding() public pure {
        (LM.Amounts memory a,) = _liq(_one(_tsla(100e18, 290)), 0, 20000e6, 5000e6);
        assertEq(a.repay, 5000e6);
        assertEq(a.seized, 18148275862068965517);
        assertEq(a.toLiquidator, 18057586206896551723);
        assertEq(a.protocolFee, 90689655172413794);
    }

    /// Fee = ceil(seized * 1000 * 526 / (10526 * 1e4)) on the target-path case.
    function test_feeSplit_handComputed() public pure {
        uint256 seized = 38855810936798620689;
        assertEq(LM.mulDivUp(seized, 1000 * 526, 10526 * 1e4), 194168312300551725);
        (LM.Amounts memory a,) = _liq(_one(_tsla(100e18, 290)), 0, 20000e6, type(uint256).max);
        assertEq(a.collateralSharesToLiquidate - a.collateralSharesToLiquidator, 194168312300551725);
    }

    /// No fee: the liquidator gets all of it (F17, sharesToLiquidator == sharesToLiquidate).
    function test_feeZero_allToLiquidator() public pure {
        LM.MarketCollateral memory c = _tsla(100e18, 290);
        c.liquidationFee = 0;
        (LM.Amounts memory a,) = _liq(_one(c), 0, 20000e6, type(uint256).max);
        assertEq(a.toLiquidator, a.seized);
        assertEq(a.protocolFee, 0);
    }

    /// One collateral share at bonus 20000 and a 100 % fee: fee shares = ceil(1 * 1e4 * 1e4 / (2e4 * 1e4)) = 1, so
    /// zero shares go to the liquidator and it gets nothing (F17: sharesToLiquidator == 0).
    function test_feeAll_nothingToLiquidator() public pure {
        LM.CoreParams memory p = _identityParams(_tsla(1, 1), LM.marketAccountData(_one(_tsla(1, 1)), 1, USD, 6), 1, 1);
        p.maxLiquidationBonus = 20000;
        p.collateralFactor = 4000; // valid: percentMulUp(20000, 4000) = 8000 < 1e4 (F20)
        LM.validateCollateralConfig(4000, 20000, 10000);
        p.healthFactor = 0;
        p.liquidationFee = 10000;
        p.collateralAssetPrice = 1;
        p.suppliedShares = 1;
        LM.Amounts memory a = LM.calculate(p);
        assertEq(a.collateralSharesToLiquidator, 0);
        assertEq(a.toLiquidator, 0);
        assertEq(a.protocolFee, a.seized);
    }

    function test_deficit_rule() public pure {
        // (collEmpty, debtEmpty, activeCollateralCount, borrowCount)
        assertTrue(LM.isDeficit(true, false, 1, 1)); // collateral gone, debt left
        assertFalse(LM.isDeficit(true, true, 1, 1)); // everything settled
        assertTrue(LM.isDeficit(true, true, 1, 2)); // other debt reserves left
        assertFalse(LM.isDeficit(true, false, 2, 1)); // other collateral left
        assertFalse(LM.isDeficit(false, false, 1, 1)); // collateral left
        assertTrue(LM.isDeficit(true, false, 0, 1));
    }

    function test_validateConfig_mirrorsSource() public {
        h.validateLiquidationConfig(_cfg());
        h.validateLiquidationConfig(LM.LiquidationConfig(1e18, 0, 1e4));
        vm.expectRevert(LM.InvalidLiquidationConfig.selector);
        h.validateLiquidationConfig(LM.LiquidationConfig(1e18 - 1, HF_MAX_B, BF));
        vm.expectRevert(LM.InvalidLiquidationConfig.selector);
        h.validateLiquidationConfig(LM.LiquidationConfig(TARGET, HF_MAX_B, 1e4 + 1));
        vm.expectRevert(LM.InvalidLiquidationConfig.selector);
        h.validateLiquidationConfig(LM.LiquidationConfig(TARGET, 1e18, BF));

        h.validateCollateralConfig(CF, MAX_B, FEE); // live TSLAc
        h.validateCollateralConfig(5500, 10650, 1000); // live SPCX
        h.validateCollateralConfig(0, 1e4, 1e4);
        vm.expectRevert(LM.InvalidCollateralConfig.selector);
        h.validateCollateralConfig(1e4, 1e4, 0);
        vm.expectRevert(LM.InvalidCollateralConfig.selector);
        h.validateCollateralConfig(CF, 1e4 - 1, 0);
        vm.expectRevert(LM.InvalidCollateralConfig.selector);
        h.validateCollateralConfig(9500, 10526, 0); // percentMulUp: ceil(10526 * 0.95) = ceil(9999.7) = 1e4
        h.validateCollateralConfig(9500, 10525, 0); // ceil(9998.75) = 9999 < 1e4
        vm.expectRevert(LM.InvalidCollateralConfig.selector);
        h.validateCollateralConfig(CF, MAX_B, 1e4 + 1);
    }

    /// Helper reverts the source has: divUp and mulDivUp by zero, toValue with decimals > 18.
    function test_helpers_revert() public {
        vm.expectRevert();
        h.divUp(1, 0);
        vm.expectRevert();
        h.mulDivUp(1, 1, 0);
        vm.expectRevert();
        h.toValue(1, 19, 1);
        assertEq(LM.rayMulUp(1, 1), 1);
        assertEq(LM.roundRayUp(1), RAY);
        assertEq(LM.fromRayUp(RAY + 1), 2);
        assertEq(LM.percentMulUp(1, 1), 1);
        assertEq(LM.percentMulDown(9999, 1), 0);
    }

    // -------------------------------------------------------------------------------- premium, index, hub shares

    /// Non-identity inputs as on the live spoke: hub totals A = 1,000e18, S = 990e18; 100e18 supplied shares of a
    /// $140 asset; 9,000e6 drawn shares at index 1.05 RAY; premium 300e6 RAY + 123,456,789; USDC price 0.99954738.
    function _general(uint256 cover) internal pure returns (LM.CoreParams memory p) {
        LM.HubTotals memory hub = LM.HubTotals(1000e18, 990e18);
        uint256 idx = 1.05e27;
        uint256 prem = 300e6 * RAY + 123456789;
        LM.CollateralValueIn[] memory cv = new LM.CollateralValueIn[](1);
        cv[0] = LM.CollateralValueIn(LM.previewRemoveByShares(hub, 100e18), 140 * USD, 18, CF);
        LM.DebtValueIn[] memory dv = new LM.DebtValueIn[](1);
        dv[0] = LM.DebtValueIn(9000e6 * idx + prem, 99954738, 6);
        LM.AccountData memory acct = LM.accountData(cv, dv);
        p = LM.CoreParams({
            collateralHub: hub,
            suppliedShares: 100e18,
            collateralAssetDecimals: 18,
            collateralAssetPrice: 140 * USD,
            drawnShares: 9000e6,
            premiumDebtRay: prem,
            drawnIndex: idx,
            totalDebtValueRay: acct.totalDebtValueRay,
            debtAssetDecimals: 6,
            debtAssetPrice: 99954738,
            debtToCover: cover,
            collateralFactor: CF,
            healthFactorForMaxBonus: HF_MAX_B,
            liquidationBonusFactor: BF,
            maxLiquidationBonus: MAX_B,
            targetHealthFactor: TARGET,
            healthFactor: acct.healthFactor,
            liquidationFee: FEE
        });
    }

    function test_general_premiumFirstThenDrawn() public pure {
        LM.CoreParams memory p = _general(type(uint256).max);
        assertEq(p.totalDebtValueRay, 974558695500000000000000000012340090998816282000000000000);
        assertEq(p.healthFactor, 943187848444905884);
        LM.Amounts memory a = LM.calculate(p);
        assertEq(a.liquidationBonus, 10526);
        assertEq(a.premiumDebtRayToLiquidate, p.premiumDebtRay);
        assertEq(a.drawnSharesToLiquidate, 4673017720);
        assertEq(a.repay, 5206668607);
        assertEq(a.collateralSharesToLiquidate, 38737701322959971723);
        assertEq(a.collateralSharesToLiquidator, 38544123222106115128);
        assertEq(a.seized, 39128991235313102355);
        assertEq(a.toLiquidator, 38933457800107186604);
    }

    /// Cover below the premium: only premium is taken, cover.toRay() of it (LL L752–755).
    function test_general_coverBelowPremium() public pure {
        LM.Amounts memory a = LM.calculate(_general(100e6));
        assertEq(a.drawnSharesToLiquidate, 0);
        assertEq(a.premiumDebtRayToLiquidate, 100e6 * RAY);
        assertEq(a.repay, 100e6);
        assertEq(a.collateralSharesToLiquidate, 744001668904371435);
        assertEq(a.seized, 751516837277142856);
        assertEq(a.toLiquidator, 747761394977999998);
    }

    /// Cover just above the premium: all premium, then floor((cover - ceil(premium)) * RAY / index) drawn shares.
    function test_general_coverJustAbovePremium() public pure {
        LM.Amounts memory a = LM.calculate(_general(301e6));
        assertEq(a.drawnSharesToLiquidate, 952380);
        assertEq(a.repay, 301e6);
        assertEq(a.collateralSharesToLiquidate, 2239445015962141333);
        assertEq(a.seized, 2262065672689031626);
    }

    /// Cap path where the collateral covers less than the premium: only premium is taken (LL L648–651).
    function test_general_capBelowPremium() public pure {
        LM.CoreParams memory p = _general(type(uint256).max);
        p.collateralAssetPrice = 150 * USD;
        p.suppliedShares = 2e18;
        LM.CollateralValueIn[] memory cv = new LM.CollateralValueIn[](1);
        cv[0] = LM.CollateralValueIn(LM.previewRemoveByShares(p.collateralHub, 2e18), 150 * USD, 18, CF);
        LM.DebtValueIn[] memory dv = new LM.DebtValueIn[](1);
        dv[0] = LM.DebtValueIn(9000e6 * p.drawnIndex + p.premiumDebtRay, 99954738, 6);
        p.healthFactor = LM.accountData(cv, dv).healthFactor;
        assertEq(p.healthFactor, 20211168180962268);
        LM.Amounts memory a = LM.calculate(p);
        assertEq(a.liquidationBonus, MAX_B);
        assertEq(a.collateralSharesToLiquidate, 2e18);
        assertEq(a.drawnSharesToLiquidate, 0);
        assertEq(a.premiumDebtRayToLiquidate, 287362581 * RAY);
        assertEq(a.repay, 287362581);
        assertEq(a.seized, 2020202020202020181);
        assertEq(a.toLiquidator, 2009670161328929080);
    }

    /// SharesMath with the 1e6 virtual offsets (F19).
    function test_shares_conversions() public pure {
        LM.HubTotals memory t = LM.HubTotals(1000e18, 990e18);
        assertEq(LM.previewRemoveByShares(t, 100e18), 101010101010101009080);
        assertEq(LM.previewAddByAssets(t, 101010101010101009080), 99999999999999999999);
        assertEq(LM.previewAddByShares(t, 100e18), 101010101010101009081);
        LM.HubTotals memory z = LM.HubTotals(0, 0);
        assertEq(LM.previewRemoveByShares(z, 123), 123);
        assertEq(LM.previewAddByAssets(z, 123), 123);
        assertEq(LM.previewAddByShares(z, 123), 123);
    }

    /// Identity mode: the market wrapper equals the core with drawnIndex RAY, premium 0 and any equal hub totals.
    function testFuzz_wrapperEqualsCoreAtIdentity(uint256 amt, uint256 price, uint256 debt, uint256 cover, uint256 tot)
        public
        view
    {
        amt = bound(amt, 1e15, 1e26);
        price = bound(price, 1 * USD, 5000 * USD);
        uint256 collValue = amt * price / 1e8 / 1e12;
        debt = bound(debt, collValue / 2 + 1, collValue * 2 + 2);
        cover = bound(cover, 1, type(uint256).max);
        tot = bound(tot, 0, 1e30);
        LM.MarketCollateral[] memory cs = _one(LM.MarketCollateral(amt, price, 18, CF, MAX_B, FEE));
        LM.AccountData memory acct = LM.marketAccountData(cs, debt, USD, 6);
        vm.assume(acct.healthFactor < WAD);
        LM.CoreParams memory p = _identityParams(cs[0], acct, debt, cover);
        p.collateralHub = LM.HubTotals(tot, tot);
        bool coreOk;
        LM.Amounts memory core;
        try h.calculate(p) returns (LM.Amounts memory r) {
            core = r;
            coreOk = true;
        } catch {}
        p.collateralHub = LM.HubTotals(0, 0);
        try h.calculate(p) returns (LM.Amounts memory w) {
            assertTrue(coreOk, "same outcome");
            assertEq(keccak256(abi.encode(w)), keccak256(abi.encode(core)), "same amounts");
            assertEq(w.collateralSharesToLiquidate, w.seized, "shares = assets");
        } catch {
            assertFalse(coreOk, "same outcome");
        }
    }

    // -------------------------------------------------------------------------------- helpers

    function _identityParams(LM.MarketCollateral memory c, LM.AccountData memory acct, uint256 debt, uint256 cover)
        internal
        pure
        returns (LM.CoreParams memory)
    {
        return LM.CoreParams({
            collateralHub: LM.HubTotals(0, 0),
            suppliedShares: c.amount,
            collateralAssetDecimals: c.decimals,
            collateralAssetPrice: c.price,
            drawnShares: debt,
            premiumDebtRay: 0,
            drawnIndex: RAY,
            totalDebtValueRay: acct.totalDebtValueRay,
            debtAssetDecimals: 6,
            debtAssetPrice: USD,
            debtToCover: cover,
            collateralFactor: c.collateralFactor,
            healthFactorForMaxBonus: HF_MAX_B,
            liquidationBonusFactor: BF,
            maxLiquidationBonus: c.maxLiquidationBonus,
            targetHealthFactor: TARGET,
            healthFactor: acct.healthFactor,
            liquidationFee: c.liquidationFee
        });
    }

    /// q == floor(a * b / d): q * d <= a * b < (q + 1) * d, in 512 bits.
    function _assertFloor(uint256 q, uint256 a, uint256 b, uint256 d) internal pure {
        (uint256 hi, uint256 lo) = Math.mul512(a, b);
        (uint256 qh, uint256 ql) = Math.mul512(q, d);
        assertTrue(qh < hi || (qh == hi && ql <= lo), "floor: q*d <= a*b");
        (qh, ql) = Math.mul512(q + 1, d);
        assertTrue(qh > hi || (qh == hi && ql > lo), "floor: a*b < (q+1)*d");
    }

    /// q == ceil(a * b / d): (q - 1) * d < a * b <= q * d, in 512 bits.
    function _assertCeil(uint256 q, uint256 a, uint256 b, uint256 d) internal pure {
        (uint256 hi, uint256 lo) = Math.mul512(a, b);
        (uint256 qh, uint256 ql) = Math.mul512(q, d);
        assertTrue(qh > hi || (qh == hi && ql >= lo), "ceil: a*b <= q*d");
        if (q > 0) {
            (qh, ql) = Math.mul512(q - 1, d);
            assertTrue(qh < hi || (qh == hi && ql < lo), "ceil: (q-1)*d < a*b");
        }
    }
}
