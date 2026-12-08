// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";

/// Which branch LiquidationMath.calculate took, for labelling only: it re-derives the branch conditions from the
/// inputs with the library's own helpers (LL L735-791 debt side, L612-681 collateral side). Same logic as the
/// classifier in test/fork/AaveLiquidationParity.fork.t.sol (kept there unchanged, as the gate ran it).
library LiquidationPath {
    struct DebtPath {
        uint256 dr;
        uint256 pr;
        bool cover;
        bool debtDust;
    }

    function path(LM.CoreParams memory p, LM.Amounts memory a) internal pure returns (string memory s) {
        DebtPath memory d = debtPath(p, a.liquidationBonus);
        uint256 s0 = LM.previewAddByAssets(
            p.collateralHub,
            Math.mulDiv(
                d.dr * p.drawnIndex + d.pr,
                p.debtAssetPrice * 10 ** p.collateralAssetDecimals * a.liquidationBonus,
                10 ** p.debtAssetDecimals * p.collateralAssetPrice * 1e4 * LM.RAY
            )
        );
        bool cap = s0 > p.suppliedShares;
        bool collDust = !cap && s0 < p.suppliedShares && d.dr < p.drawnShares
            && LM.toValue(
                    LM.previewRemoveByShares(p.collateralHub, p.suppliedShares - s0),
                    p.collateralAssetDecimals,
                    p.collateralAssetPrice
                ) < LM.DUST_LIQUIDATION_THRESHOLD;
        s = d.cover ? "cover" : "";
        if (d.debtDust) s = string.concat(s, bytes(s).length > 0 ? "+" : "", "debtDust");
        if (cap) s = string.concat(s, bytes(s).length > 0 ? "+" : "", "cap");
        if (collDust) s = string.concat(s, bytes(s).length > 0 ? "+" : "", "collDust");
        if (bytes(s).length == 0) s = "target";
    }

    function debtPath(LM.CoreParams memory p, uint256 bonus) internal pure returns (DebtPath memory d) {
        uint256 toT = LM.debtToTargetHealthFactor(
            p.totalDebtValueRay,
            10 ** p.debtAssetDecimals,
            p.debtAssetPrice,
            p.collateralFactor,
            bonus,
            p.healthFactor,
            p.targetHealthFactor
        );
        d.pr = Math.min(LM.roundRayUp(toT), p.premiumDebtRay);
        if (p.debtToCover < LM.fromRayUp(d.pr)) {
            d.pr = LM.toRay(p.debtToCover);
            d.cover = true;
        }
        if (d.pr == p.premiumDebtRay && d.pr < toT) {
            uint256 toTarget = LM.divUp(toT - d.pr, p.drawnIndex);
            uint256 toCover = Math.mulDiv(p.debtToCover - LM.fromRayUp(d.pr), LM.RAY, p.drawnIndex);
            d.dr = Math.min(Math.min(toTarget, toCover), p.drawnShares);
            if (toCover < toTarget && toCover < p.drawnShares) d.cover = true;
        }
        uint256 rem = (p.drawnShares - d.dr) * p.drawnIndex + p.premiumDebtRay - d.pr;
        d.debtDust = d.dr < p.drawnShares
            && LM.toValue(rem, p.debtAssetDecimals, p.debtAssetPrice) < LM.toRay(LM.DUST_LIQUIDATION_THRESHOLD);
        if (d.debtDust) {
            d.dr = p.drawnShares;
            d.pr = p.premiumDebtRay;
        }
    }

    function contains(string memory s, string memory w) internal pure returns (bool) {
        bytes memory a = bytes(s);
        bytes memory b = bytes(w);
        for (uint256 i; i + b.length <= a.length; ++i) {
            bool m = true;
            for (uint256 j; j < b.length && m; ++j) {
                m = a[i + j] == b[j];
            }
            if (m) return true;
        }
        return false;
    }
}
