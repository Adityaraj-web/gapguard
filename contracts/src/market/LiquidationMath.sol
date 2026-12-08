// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";

/// @title LiquidationMath
/// @notice A line-by-line port of Aave V4's liquidation maths at aave/aave-v4 commit
/// c1856d565a7b63b7c7e75a2797064eb981af15f4 (the code live on the Base "Coinbase Stocks" spoke; gate D1 in
/// docs/notes/aave-v4-liquidation.md). Formula ids F1–F21 refer to the table in that file. Source files:
/// LL = src/spoke/libraries/LiquidationLogic.sol, SP = src/spoke/Spoke.sol, SU = src/spoke/libraries/SpokeUtils.sol,
/// SM = src/hub/libraries/SharesMath.sol, WRM = src/libraries/math/WadRayMath.sol,
/// PM = src/libraries/math/PercentageMath.sol, MU = src/libraries/math/MathUtils.sol.
/// The Aave helpers revert with empty data on overflow; here checked arithmetic reverts with a Panic instead. Results
/// are the same wherever Aave does not revert.
/// @dev Units: prices 8 decimals; Value 1e26 = $1 (amount * price * 10^(18 - decimals)); HF in WAD; CF, bonus, fee
/// and bonus factor in BPS (bonus above 10_000); debt in asset units scaled by RAY.
library LiquidationMath {
    uint256 internal constant WAD = 1e18;
    uint256 internal constant RAY = 1e27;
    uint256 internal constant PERCENTAGE_FACTOR = 1e4;
    uint256 internal constant WAD_DECIMALS = 18;
    /// LL L182 (HEALTH_FACTOR_LIQUIDATION_THRESHOLD)
    uint256 internal constant HEALTH_FACTOR_LIQUIDATION_THRESHOLD = 1e18;
    /// LL L185 (DUST_LIQUIDATION_THRESHOLD): $1,000 in Value units
    uint256 internal constant DUST_LIQUIDATION_THRESHOLD = 1000e26;
    /// SM: VIRTUAL_ASSETS = VIRTUAL_SHARES = 1e6
    uint256 internal constant VIRTUAL_ASSETS = 1e6;
    uint256 internal constant VIRTUAL_SHARES = 1e6;

    error MustNotLeaveDust();
    error InvalidLiquidationConfig();
    error InvalidCollateralConfig();

    /// SP getLiquidationConfig
    struct LiquidationConfig {
        uint256 targetHealthFactor; // WAD, >= 1e18
        uint256 healthFactorForMaxBonus; // WAD, < 1e18
        uint256 liquidationBonusFactor; // BPS, <= 1e4
    }

    /// A hub asset's added totals, for the SharesMath conversions (F19). Gapguard's market uses (0, 0): identity.
    struct HubTotals {
        uint256 addedAssets;
        uint256 addedShares;
    }

    /// One collateral reserve in a health-factor sum (F2). `assets` is the already-converted
    /// previewRemoveByShares(suppliedShares); a reserve counts only when cf > 0 and assets > 0 (SP L733–736: the
    /// source checks shares > 0, and shares > 0 implies assets > 0 under the hub's virtual offsets).
    struct CollateralValueIn {
        uint256 assets;
        uint256 price;
        uint256 decimals;
        uint256 collateralFactor;
    }

    /// One debt reserve in a health-factor sum (F3): debtRay = drawnShares * drawnIndex + premiumDebtRay.
    struct DebtValueIn {
        uint256 debtRay;
        uint256 price;
        uint256 decimals;
    }

    struct AccountData {
        uint256 healthFactor;
        uint256 totalCollateralValue;
        uint256 totalDebtValueRay;
        uint256 activeCollateralCount;
        uint256 borrowCount;
    }

    /// LL CalculateLiquidationAmountsParams (L152–172), with the collateral hub replaced by its totals.
    struct CoreParams {
        HubTotals collateralHub;
        uint256 suppliedShares;
        uint256 collateralAssetDecimals;
        uint256 collateralAssetPrice;
        uint256 drawnShares;
        uint256 premiumDebtRay;
        uint256 drawnIndex;
        uint256 totalDebtValueRay;
        uint256 debtAssetDecimals;
        uint256 debtAssetPrice;
        uint256 debtToCover;
        uint256 collateralFactor;
        uint256 healthFactorForMaxBonus;
        uint256 liquidationBonusFactor;
        uint256 maxLiquidationBonus;
        uint256 targetHealthFactor;
        uint256 healthFactor;
        uint256 liquidationFee;
    }

    /// LL LiquidationAmounts (L174–179) plus the asset amounts the spoke derives from them (F15–F17).
    struct Amounts {
        uint256 liquidationBonus;
        uint256 collateralSharesToLiquidate;
        uint256 collateralSharesToLiquidator;
        uint256 drawnSharesToLiquidate;
        uint256 premiumDebtRayToLiquidate;
        /// F16: debt asset pulled from the liquidator = drawn.rayMulUp(index) + premium.fromRayUp()
        uint256 repay;
        /// F17: collateral assets taken from the borrower = previewRemoveByShares(collateralSharesToLiquidate)
        uint256 seized;
        /// F17: collateral assets sent to a liquidator who does not take shares (0 when sharesToLiquidator == 0)
        uint256 toLiquidator;
        /// seized - toLiquidator: the protocol fee in collateral assets (exact in identity mode)
        uint256 protocolFee;
    }

    // ------------------------------------------------------------------------------------------------------------
    // Helpers (WRM, PM, MU, SU, SM)
    // ------------------------------------------------------------------------------------------------------------

    /// PM.percentMulDown L15
    function percentMulDown(uint256 value, uint256 percentage) internal pure returns (uint256) {
        return value * percentage / PERCENTAGE_FACTOR;
    }

    /// PM.percentMulUp L32
    function percentMulUp(uint256 value, uint256 percentage) internal pure returns (uint256) {
        return Math.ceilDiv(value * percentage, PERCENTAGE_FACTOR);
    }

    /// WRM.rayMulUp L88
    function rayMulUp(uint256 a, uint256 b) internal pure returns (uint256) {
        return Math.ceilDiv(a * b, RAY);
    }

    /// WRM.toWad L132
    function toWad(uint256 a) internal pure returns (uint256) {
        return a * WAD;
    }

    /// WRM.toRay L146
    function toRay(uint256 a) internal pure returns (uint256) {
        return a * RAY;
    }

    /// WRM.fromRayUp L167
    function fromRayUp(uint256 a) internal pure returns (uint256) {
        return Math.ceilDiv(a, RAY);
    }

    /// WRM.bpsToWad L177
    function bpsToWad(uint256 a) internal pure returns (uint256) {
        return a * (WAD / PERCENTAGE_FACTOR);
    }

    /// WRM.roundRayUp L205
    function roundRayUp(uint256 a) internal pure returns (uint256) {
        return Math.ceilDiv(a, RAY) * RAY;
    }

    /// MU.divUp L86 (reverts on b == 0)
    function divUp(uint256 a, uint256 b) internal pure returns (uint256) {
        if (b == 0) revert();
        return Math.ceilDiv(a, b);
    }

    /// MU.mulDivDown L98 (a * b must not overflow)
    function mulDivDown(uint256 a, uint256 b, uint256 c) internal pure returns (uint256) {
        return a * b / c;
    }

    /// MU.mulDivUp L114 (a * b must not overflow)
    function mulDivUp(uint256 a, uint256 b, uint256 c) internal pure returns (uint256) {
        if (c == 0) revert();
        return Math.ceilDiv(a * b, c);
    }

    /// F1, SU.toValue L34–40: reverts if decimals > 18
    function toValue(uint256 amount, uint256 decimals, uint256 price) internal pure returns (uint256) {
        return amount * price * 10 ** (WAD_DECIMALS - decimals);
    }

    /// F19, SM L17–62; Hub.previewAddByAssets = sharesDown, previewAddByShares = assetsUp,
    /// previewRemoveByShares = assetsDown (Hub.sol L456–473, AssetLogic L99–128).
    function previewAddByAssets(HubTotals memory h, uint256 assets) internal pure returns (uint256) {
        return Math.mulDiv(assets, h.addedShares + VIRTUAL_SHARES, h.addedAssets + VIRTUAL_ASSETS, Math.Rounding.Floor);
    }

    function previewAddByShares(HubTotals memory h, uint256 shares) internal pure returns (uint256) {
        return Math.mulDiv(shares, h.addedAssets + VIRTUAL_ASSETS, h.addedShares + VIRTUAL_SHARES, Math.Rounding.Ceil);
    }

    function previewRemoveByShares(HubTotals memory h, uint256 shares) internal pure returns (uint256) {
        return Math.mulDiv(shares, h.addedAssets + VIRTUAL_ASSETS, h.addedShares + VIRTUAL_SHARES, Math.Rounding.Floor);
    }

    // ------------------------------------------------------------------------------------------------------------
    // Health factor (F2–F4, SP._processUserAccountData L706–781)
    // ------------------------------------------------------------------------------------------------------------

    function accountData(CollateralValueIn[] memory colls, DebtValueIn[] memory debts)
        internal
        pure
        returns (AccountData memory a)
    {
        uint256 weighted; // SP avgCollateralFactor before normalisation: sum(cf * value), Value x BPS
        for (uint256 i; i < colls.length; ++i) {
            CollateralValueIn memory c = colls[i];
            if (c.collateralFactor > 0 && c.assets > 0) {
                uint256 v = toValue(c.assets, c.decimals, c.price);
                a.totalCollateralValue += v;
                weighted += c.collateralFactor * v;
                ++a.activeCollateralCount;
            }
        }
        for (uint256 i; i < debts.length; ++i) {
            DebtValueIn memory d = debts[i];
            if (d.debtRay > 0) {
                a.totalDebtValueRay += toValue(d.debtRay, d.decimals, d.price);
                ++a.borrowCount;
            }
        }
        a.healthFactor = a.totalDebtValueRay > 0
            ? Math.mulDiv(bpsToWad(weighted), RAY, a.totalDebtValueRay, Math.Rounding.Floor)
            : type(uint256).max;
    }

    // ------------------------------------------------------------------------------------------------------------
    // Bonus (F7, LL.calculateLiquidationBonus L312–333)
    // ------------------------------------------------------------------------------------------------------------

    function liquidationBonus(
        uint256 healthFactorForMaxBonus,
        uint256 liquidationBonusFactor,
        uint256 healthFactor,
        uint256 maxLiquidationBonus
    ) internal pure returns (uint256) {
        if (healthFactor <= healthFactorForMaxBonus) return maxLiquidationBonus;
        uint256 minLiquidationBonus =
            percentMulDown(maxLiquidationBonus - PERCENTAGE_FACTOR, liquidationBonusFactor) + PERCENTAGE_FACTOR;
        return minLiquidationBonus
            + mulDivDown(
            maxLiquidationBonus - minLiquidationBonus,
            HEALTH_FACTOR_LIQUIDATION_THRESHOLD - healthFactor,
            HEALTH_FACTOR_LIQUIDATION_THRESHOLD - healthFactorForMaxBonus
        );
    }

    // ------------------------------------------------------------------------------------------------------------
    // Liquidation amounts (F8–F15, LL._calculateLiquidationAmounts L563–699 and its callees)
    // ------------------------------------------------------------------------------------------------------------

    /// F8, LL._calculateDebtToTargetHealthFactor L795–813
    function debtToTargetHealthFactor(
        uint256 totalDebtValueRay,
        uint256 debtAssetUnit,
        uint256 debtAssetPrice,
        uint256 collateralFactor,
        uint256 bonus,
        uint256 healthFactor,
        uint256 targetHealthFactor
    ) internal pure returns (uint256) {
        uint256 liquidationPenalty = percentMulUp(bpsToWad(bonus), collateralFactor);
        return Math.mulDiv(
            totalDebtValueRay,
            debtAssetUnit * (targetHealthFactor - healthFactor),
            (targetHealthFactor - liquidationPenalty) * toWad(debtAssetPrice),
            Math.Rounding.Ceil
        );
    }

    /// F9–F11, LL._calculateDebtToLiquidate L735–791
    function _debtToLiquidate(CoreParams memory p, uint256 debtAssetUnit, uint256 bonus)
        private
        pure
        returns (uint256 drawnSharesToLiquidate, uint256 premiumDebtRayToLiquidate)
    {
        uint256 debtRayToTarget = debtToTargetHealthFactor(
            p.totalDebtValueRay,
            debtAssetUnit,
            p.debtAssetPrice,
            p.collateralFactor,
            bonus,
            p.healthFactor,
            p.targetHealthFactor
        );

        premiumDebtRayToLiquidate = Math.min(roundRayUp(debtRayToTarget), p.premiumDebtRay);
        if (p.debtToCover < fromRayUp(premiumDebtRayToLiquidate)) {
            premiumDebtRayToLiquidate = toRay(p.debtToCover);
        }

        if (premiumDebtRayToLiquidate == p.premiumDebtRay && premiumDebtRayToLiquidate < debtRayToTarget) {
            uint256 drawnSharesToTarget = divUp(debtRayToTarget - premiumDebtRayToLiquidate, p.drawnIndex);
            uint256 drawnSharesToCover = Math.mulDiv(
                p.debtToCover - fromRayUp(premiumDebtRayToLiquidate), RAY, p.drawnIndex, Math.Rounding.Floor
            );
            drawnSharesToLiquidate = Math.min(Math.min(drawnSharesToTarget, drawnSharesToCover), p.drawnShares);
        }

        uint256 debtRayRemaining =
            (p.drawnShares - drawnSharesToLiquidate) * p.drawnIndex + p.premiumDebtRay - premiumDebtRayToLiquidate;

        bool leavesDebtDust = drawnSharesToLiquidate < p.drawnShares
            && toValue(debtRayRemaining, p.debtAssetDecimals, p.debtAssetPrice) < toRay(DUST_LIQUIDATION_THRESHOLD);
        if (leavesDebtDust) {
            drawnSharesToLiquidate = p.drawnShares;
            premiumDebtRayToLiquidate = p.premiumDebtRay;
        }
    }

    /// F12, LL._calculateCollateralToLiquidate L707–729
    function _collateralToLiquidate(
        CoreParams memory p,
        uint256 collateralAssetUnit,
        uint256 debtAssetUnit,
        uint256 drawnSharesToLiquidate,
        uint256 premiumDebtRayToLiquidate,
        uint256 bonus
    ) private pure returns (uint256) {
        uint256 debtRayToLiquidate = drawnSharesToLiquidate * p.drawnIndex + premiumDebtRayToLiquidate;
        uint256 collateralToLiquidate = Math.mulDiv(
            debtRayToLiquidate,
            p.debtAssetPrice * collateralAssetUnit * bonus,
            debtAssetUnit * p.collateralAssetPrice * PERCENTAGE_FACTOR * RAY,
            Math.Rounding.Floor
        );
        return previewAddByAssets(p.collateralHub, collateralToLiquidate);
    }

    /// F9–F17: LL._calculateLiquidationAmounts L563–699, then the asset amounts of _liquidateDebt (L505–511) and
    /// _liquidateCollateral (L455–477). Reverts MustNotLeaveDust (F14). Does not check F5/F20 preconditions.
    function calculate(CoreParams memory p) internal pure returns (Amounts memory a) {
        uint256 collateralAssetUnit = 10 ** p.collateralAssetDecimals;
        uint256 debtAssetUnit = 10 ** p.debtAssetDecimals;

        uint256 bonus = liquidationBonus(
            p.healthFactorForMaxBonus, p.liquidationBonusFactor, p.healthFactor, p.maxLiquidationBonus
        );
        a.liquidationBonus = bonus;

        (uint256 drawnSharesToLiquidate, uint256 premiumDebtRayToLiquidate) = _debtToLiquidate(p, debtAssetUnit, bonus);

        uint256 collateralSharesToLiquidate = _collateralToLiquidate(
            p, collateralAssetUnit, debtAssetUnit, drawnSharesToLiquidate, premiumDebtRayToLiquidate, bonus
        );

        // F13, LL L612–681
        bool leavesCollateralDust;
        if (collateralSharesToLiquidate < p.suppliedShares) {
            uint256 collateralRemaining =
                previewRemoveByShares(p.collateralHub, p.suppliedShares - collateralSharesToLiquidate);
            leavesCollateralDust = toValue(collateralRemaining, p.collateralAssetDecimals, p.collateralAssetPrice)
                < DUST_LIQUIDATION_THRESHOLD;
        }

        if (
            collateralSharesToLiquidate > p.suppliedShares
                || (leavesCollateralDust && drawnSharesToLiquidate < p.drawnShares)
        ) {
            collateralSharesToLiquidate = p.suppliedShares;
            uint256 debtRayToLiquidate = Math.mulDiv(
                previewAddByShares(p.collateralHub, collateralSharesToLiquidate),
                p.collateralAssetPrice * debtAssetUnit * PERCENTAGE_FACTOR * RAY,
                p.debtAssetPrice * collateralAssetUnit * bonus,
                Math.Rounding.Ceil
            );
            if (debtRayToLiquidate <= p.premiumDebtRay) {
                premiumDebtRayToLiquidate = Math.min(roundRayUp(debtRayToLiquidate), p.premiumDebtRay);
                drawnSharesToLiquidate = 0;
            } else {
                premiumDebtRayToLiquidate = p.premiumDebtRay;
                drawnSharesToLiquidate = divUp(debtRayToLiquidate - premiumDebtRayToLiquidate, p.drawnIndex);
                if (drawnSharesToLiquidate > p.drawnShares) {
                    drawnSharesToLiquidate = p.drawnShares;
                    collateralSharesToLiquidate = Math.min(
                        _collateralToLiquidate(
                            p,
                            collateralAssetUnit,
                            debtAssetUnit,
                            drawnSharesToLiquidate,
                            premiumDebtRayToLiquidate,
                            bonus
                        ),
                        p.suppliedShares
                    );
                }
            }
        }

        // F14, LL L684–688
        uint256 repay = rayMulUp(drawnSharesToLiquidate, p.drawnIndex) + fromRayUp(premiumDebtRayToLiquidate);
        if (p.debtToCover < repay) revert MustNotLeaveDust();

        // F15, LL L690–694
        uint256 collateralSharesToLiquidator = collateralSharesToLiquidate
            - mulDivUp(
                collateralSharesToLiquidate, p.liquidationFee * (bonus - PERCENTAGE_FACTOR), bonus * PERCENTAGE_FACTOR
            );

        a.collateralSharesToLiquidate = collateralSharesToLiquidate;
        a.collateralSharesToLiquidator = collateralSharesToLiquidator;
        a.drawnSharesToLiquidate = drawnSharesToLiquidate;
        a.premiumDebtRayToLiquidate = premiumDebtRayToLiquidate;
        a.repay = repay; // F16
        // F17
        a.seized = previewRemoveByShares(p.collateralHub, collateralSharesToLiquidate);
        if (collateralSharesToLiquidator > 0) {
            a.toLiquidator = collateralSharesToLiquidator < collateralSharesToLiquidate
                ? previewRemoveByShares(p.collateralHub, collateralSharesToLiquidator)
                : a.seized;
        }
        a.protocolFee = a.seized - a.toLiquidator;
    }

    /// F18, LL._evaluateDeficit L816–826
    function isDeficit(
        bool isCollateralPositionEmpty,
        bool isDebtPositionEmpty,
        uint256 activeCollateralCount,
        uint256 borrowCount
    ) internal pure returns (bool) {
        if (!isCollateralPositionEmpty || activeCollateralCount > 1) return false;
        return !isDebtPositionEmpty || borrowCount > 1;
    }

    // ------------------------------------------------------------------------------------------------------------
    // Config checks (F20)
    // ------------------------------------------------------------------------------------------------------------

    /// SP.updateLiquidationConfig L109–118
    function validateLiquidationConfig(LiquidationConfig memory c) internal pure {
        if (
            c.targetHealthFactor < HEALTH_FACTOR_LIQUIDATION_THRESHOLD || c.liquidationBonusFactor > PERCENTAGE_FACTOR
                || c.healthFactorForMaxBonus >= HEALTH_FACTOR_LIQUIDATION_THRESHOLD
        ) revert InvalidLiquidationConfig();
    }

    /// SP._validateDynamicReserveConfig L921–930
    function validateCollateralConfig(uint256 collateralFactor, uint256 maxLiquidationBonus, uint256 liquidationFee)
        internal
        pure
    {
        if (
            collateralFactor >= PERCENTAGE_FACTOR || maxLiquidationBonus < PERCENTAGE_FACTOR
                || percentMulUp(maxLiquidationBonus, collateralFactor) >= PERCENTAGE_FACTOR
                || liquidationFee > PERCENTAGE_FACTOR
        ) revert InvalidCollateralConfig();
    }

    // ------------------------------------------------------------------------------------------------------------
    // Market wrapper: identity mode (no interest, no hub shares, no premium)
    // ------------------------------------------------------------------------------------------------------------

    /// One collateral of a Gapguard market position.
    struct MarketCollateral {
        uint256 amount;
        uint256 price;
        uint256 decimals;
        uint256 collateralFactor;
        uint256 maxLiquidationBonus;
        uint256 liquidationFee;
    }

    /// The core in identity mode: drawnIndex = RAY, premiumDebtRay = 0, hub totals (0, 0), so shares = assets and
    /// drawn shares = debt units. `debt` is in debt-asset units. Returns the amounts and the position's account data.
    function marketLiquidation(
        MarketCollateral[] memory colls,
        uint256 collateralIndex,
        uint256 debt,
        uint256 debtPrice,
        uint256 debtDecimals,
        uint256 maxRepay,
        LiquidationConfig memory cfg
    ) internal pure returns (Amounts memory a, AccountData memory acct) {
        acct = marketAccountData(colls, debt, debtPrice, debtDecimals);
        MarketCollateral memory c = colls[collateralIndex];
        a = calculate(
            CoreParams({
                collateralHub: HubTotals(0, 0),
                suppliedShares: c.amount,
                collateralAssetDecimals: c.decimals,
                collateralAssetPrice: c.price,
                drawnShares: debt,
                premiumDebtRay: 0,
                drawnIndex: RAY,
                totalDebtValueRay: acct.totalDebtValueRay,
                debtAssetDecimals: debtDecimals,
                debtAssetPrice: debtPrice,
                debtToCover: maxRepay,
                collateralFactor: c.collateralFactor,
                healthFactorForMaxBonus: cfg.healthFactorForMaxBonus,
                liquidationBonusFactor: cfg.liquidationBonusFactor,
                maxLiquidationBonus: c.maxLiquidationBonus,
                targetHealthFactor: cfg.targetHealthFactor,
                healthFactor: acct.healthFactor,
                liquidationFee: c.liquidationFee
            })
        );
    }

    /// F2–F4 in identity mode: debtRay = debt * RAY.
    function marketAccountData(MarketCollateral[] memory colls, uint256 debt, uint256 debtPrice, uint256 debtDecimals)
        internal
        pure
        returns (AccountData memory)
    {
        CollateralValueIn[] memory cv = new CollateralValueIn[](colls.length);
        for (uint256 i; i < colls.length; ++i) {
            cv[i] = CollateralValueIn(colls[i].amount, colls[i].price, colls[i].decimals, colls[i].collateralFactor);
        }
        DebtValueIn[] memory dv = new DebtValueIn[](1);
        dv[0] = DebtValueIn(debt * RAY, debtPrice, debtDecimals);
        return accountData(cv, dv);
    }
}
