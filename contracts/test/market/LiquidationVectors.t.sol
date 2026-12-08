// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";
import {LiquidationPath} from "../utils/LiquidationPath.sol";
import {AaveParams} from "./utils/AaveParams.sol";

contract VectorCaller {
    function run(
        LM.MarketCollateral[] memory c,
        uint256 idx,
        uint256 debt,
        uint256 maxRepay,
        LM.LiquidationConfig memory cfg
    ) external pure returns (LM.Amounts memory a, LM.AccountData memory acct) {
        return LM.marketLiquidation(c, idx, debt, 1e8, 6, maxRepay, cfg);
    }
}

/// Liquidation vectors for F08 (F05 L5): GapguardMarket's liquidation (LiquidationMath in identity mode: no hub
/// shares, drawn index RAY, premium 0, MockUSDC at 1e8 and 6 decimals), written to test/vectors/liquidation.json.
/// - GG_WRITE_VECTORS=1: (re)write the file. Otherwise: rebuild in memory and require byte equality with the file.
/// - Cases: a grid (3 Base assets x 8 HF levels x 3 sizes x 2 cover modes) plus crafted collateral-dust,
///   MustNotLeaveDust, multi-collateral and deficit cases. Every value is a decimal string.
/// - test_coverage asserts that every path and bonus region appears.
contract LiquidationVectorsTest is Test {
    string constant PATH = "test/vectors/liquidation.json";

    struct Spec {
        string id;
        LM.MarketCollateral[] colls;
        uint256 idx;
        uint256 debt;
        uint256 maxRepay;
    }

    struct Out {
        bool reverts;
        LM.Amounts a;
        LM.AccountData acct;
        string path;
        string region;
        bool deficit;
    }

    VectorCaller caller;
    LM.LiquidationConfig cfg;
    LM.MarketCollateral[3] assets;
    string[3] names;

    function setUp() public {
        caller = new VectorCaller();
        cfg = LM.LiquidationConfig(AaveParams.TARGET_HF, AaveParams.HF_FOR_MAX_BONUS, AaveParams.BONUS_FACTOR);
        names = ["TSLAc", "AMZNc", "SPCXc"];
        uint256[3] memory dec = [uint256(18), 18, 8]; // TSLA/AMZN: RH testnet faucet tokens (18); SPCXc: Base (8)
        uint256[3] memory px = [uint256(40_588_400_000), 25_590_000_000, 13_518_600_000]; // F03 vector; CSV prices
        for (uint256 i; i < 3; ++i) {
            AaveParams.Reserve memory r = AaveParams.reserve(names[i]);
            assets[i] =
                LM.MarketCollateral(0, px[i], dec[i], r.collateralFactor, r.maxLiquidationBonus, r.liquidationFee);
        }
    }

    // ------------------------------------------------------------------ cases

    /// Collateral amount worth `usd` dollars of asset k.
    function _amount(uint256 k, uint256 usd) internal view returns (uint256) {
        return usd * 1e8 * 10 ** assets[k].decimals / assets[k].price;
    }

    function _one(uint256 k, uint256 amount) internal view returns (LM.MarketCollateral[] memory c) {
        c = new LM.MarketCollateral[](1);
        c[0] = assets[k];
        c[0].amount = amount;
    }

    /// Debt (USDC units) for HF ~ hf (WAD) on collaterals c: sum(amount * price * 10^(18-dec) * cf) / (1e6 * hf).
    function _debtFor(LM.MarketCollateral[] memory c, uint256 hf) internal pure returns (uint256 d) {
        uint256 w;
        for (uint256 i; i < c.length; ++i) {
            w += c[i].amount * c[i].price * 10 ** (18 - c[i].decimals) * c[i].collateralFactor;
        }
        d = w / (hf * 1e6);
    }

    function _specs() internal view returns (Spec[] memory s) {
        s = new Spec[](160);
        uint256 n;
        uint256[8] memory hfs = [uint256(0.999e18), 0.98e18, 0.95e18, 0.92e18, 0.9e18, 0.85e18, 0.7e18, 0.5e18];
        string[8] memory hfn = ["0.999", "0.98", "0.95", "0.92", "0.90", "0.85", "0.70", "0.50"];
        uint256[3] memory usd = [uint256(1_500), 6_000, 150_000];
        string[3] memory sz = ["small", "medium", "large"];
        for (uint256 k; k < 3; ++k) {
            for (uint256 h; h < 8; ++h) {
                for (uint256 z; z < 3; ++z) {
                    LM.MarketCollateral[] memory c = _one(k, _amount(k, usd[z]));
                    uint256 d = _debtFor(c, hfs[h]);
                    string memory base = string.concat(names[k], "-hf", hfn[h], "-", sz[z]);
                    s[n++] = Spec(string.concat(base, "-full"), c, 0, d, type(uint256).max);
                    s[n++] = Spec(string.concat(base, "-cover30pct"), c, 0, d, d * 30 / 100);
                }
            }
        }
        // crafted: the collateral-dust branch under a binding cover: the branch takes the whole collateral and
        // recomputes the repay from it (above the cover), so F14 reverts MustNotLeaveDust
        {
            LM.MarketCollateral[] memory c = _one(0, _amount(0, 3_000));
            s[n++] = Spec("crafted-collDust-underCover-mustNotLeaveDust-TSLAc", c, 0, 3_000e6, 1_950e6);
            LM.MarketCollateral[] memory c2 = _one(2, _amount(2, 3_000));
            s[n++] = Spec("crafted-collDust-underCover-mustNotLeaveDust-SPCXc", c2, 0, 2_800e6, 1_900e6);
        }
        // crafted: collateral dust with full cover: a small leg ($1,500) next to a second leg that keeps HF ~0.999;
        // the target-path seizure (~$1,010) would leave < $1,000 of the small leg while >= $1,000 of debt remains
        {
            LM.MarketCollateral[] memory c = new LM.MarketCollateral[](2);
            c[0] = assets[0];
            c[0].amount = _amount(0, 1_500);
            c[1] = assets[1];
            c[1].amount = _amount(1, 1_675);
            s[n++] = Spec("crafted-collDust-TSLAc-leg", c, 0, _debtFor(c, 0.999e18), type(uint256).max);
            LM.MarketCollateral[] memory c2 = new LM.MarketCollateral[](2);
            c2[0] = assets[2];
            c2[0].amount = _amount(2, 1_400);
            c2[1] = assets[1];
            c2[1].amount = _amount(1, 1_900);
            s[n++] = Spec("crafted-collDust-SPCXc-leg", c2, 0, _debtFor(c2, 0.995e18), type(uint256).max);
        }
        // crafted: MustNotLeaveDust (debt-dust position, cover = full debt - 1)
        {
            LM.MarketCollateral[] memory c = _one(0, _amount(0, 1_500));
            uint256 d = _debtFor(c, 0.95e18);
            s[n++] = Spec("crafted-mustNotLeaveDust-TSLAc", c, 0, d, d - 1);
            LM.MarketCollateral[] memory c2 = _one(1, _amount(1, 1_200));
            uint256 d2 = _debtFor(c2, 0.99e18);
            s[n++] = Spec("crafted-mustNotLeaveDust-AMZNc", c2, 0, d2, d2 - 1);
        }
        // crafted: multi-collateral (TSLA + AMZN), liquidating each; a crash on one leg (no deficit: the other leg
        // remains) and a crash on both (deficit when the last collateral is emptied)
        {
            LM.MarketCollateral[] memory c = new LM.MarketCollateral[](2);
            c[0] = assets[0];
            c[0].amount = _amount(0, 20_000);
            c[1] = assets[1];
            c[1].amount = _amount(1, 10_000);
            uint256 d = _debtFor(c, 0.95e18);
            s[n++] = Spec("multi-hf0.95-liquidate-TSLAc", c, 0, d, type(uint256).max);
            s[n++] = Spec("multi-hf0.95-liquidate-AMZNc", c, 1, d, type(uint256).max);
            uint256 d2 = _debtFor(c, 0.6e18);
            s[n++] = Spec("multi-hf0.60-liquidate-AMZNc-cap", c, 1, d2, type(uint256).max);
            LM.MarketCollateral[] memory c3 = new LM.MarketCollateral[](2);
            c3[0] = assets[0];
            c3[0].amount = _amount(0, 50_000);
            c3[1] = assets[1];
            c3[1].amount = _amount(1, 500);
            s[n++] = Spec("multi-hf0.98-smallLeg-AMZNc", c3, 1, _debtFor(c3, 0.98e18), type(uint256).max);
            s[n++] = Spec("multi-hf0.98-bigLeg-TSLAc-cover", c3, 0, _debtFor(c3, 0.98e18), 2_000e6);
        }
        assembly {
            mstore(s, n)
        }
    }

    // ------------------------------------------------------------------ compute

    function _out(Spec memory sp) internal view returns (Out memory o) {
        try caller.run(sp.colls, sp.idx, sp.debt, sp.maxRepay, cfg) returns (
            LM.Amounts memory a, LM.AccountData memory acct
        ) {
            o.a = a;
            o.acct = acct;
            o.path = LiquidationPath.path(_core(sp, acct), a);
            o.deficit = LM.isDeficit(
                a.collateralSharesToLiquidate == sp.colls[sp.idx].amount,
                a.drawnSharesToLiquidate == sp.debt,
                acct.activeCollateralCount,
                acct.borrowCount
            );
        } catch (bytes memory err) {
            require(bytes4(err) == LM.MustNotLeaveDust.selector, "unexpected revert");
            o.reverts = true;
            o.path = "MustNotLeaveDust";
            o.acct = LM.marketAccountData(sp.colls, sp.debt, 1e8, 6);
        }
        require(o.acct.healthFactor < 1e18, string.concat(sp.id, ": not liquidatable"));
        o.region = o.acct.healthFactor <= cfg.healthFactorForMaxBonus
            ? "maxBonus"
            : o.acct.healthFactor >= 0.99e18 ? "nearOne" : "interpolated";
    }

    /// The CoreParams marketLiquidation builds (identity mode), for the path label.
    function _core(Spec memory sp, LM.AccountData memory acct) internal view returns (LM.CoreParams memory) {
        LM.MarketCollateral memory c = sp.colls[sp.idx];
        return LM.CoreParams({
            collateralHub: LM.HubTotals(0, 0),
            suppliedShares: c.amount,
            collateralAssetDecimals: c.decimals,
            collateralAssetPrice: c.price,
            drawnShares: sp.debt,
            premiumDebtRay: 0,
            drawnIndex: LM.RAY,
            totalDebtValueRay: acct.totalDebtValueRay,
            debtAssetDecimals: 6,
            debtAssetPrice: 1e8,
            debtToCover: sp.maxRepay,
            collateralFactor: c.collateralFactor,
            healthFactorForMaxBonus: cfg.healthFactorForMaxBonus,
            liquidationBonusFactor: cfg.liquidationBonusFactor,
            maxLiquidationBonus: c.maxLiquidationBonus,
            targetHealthFactor: cfg.targetHealthFactor,
            healthFactor: acct.healthFactor,
            liquidationFee: c.liquidationFee
        });
    }

    // ------------------------------------------------------------------ JSON

    function _q(string memory k, string memory v) internal pure returns (string memory) {
        return string.concat('"', k, '": "', v, '"');
    }

    function _u(string memory k, uint256 v) internal pure returns (string memory) {
        return _q(k, vm.toString(v));
    }

    function _b(string memory k, bool v) internal pure returns (string memory) {
        return string.concat('"', k, '": ', v ? "true" : "false");
    }

    function _collJson(LM.MarketCollateral memory c) internal pure returns (string memory) {
        return string.concat(
            "{",
            _u("amount", c.amount),
            ", ",
            _u("price", c.price),
            ", ",
            _u("decimals", c.decimals),
            ", ",
            _u("collateralFactor", c.collateralFactor),
            ", ",
            _u("maxLiquidationBonus", c.maxLiquidationBonus),
            ", ",
            _u("liquidationFee", c.liquidationFee),
            "}"
        );
    }

    function _inputs(Spec memory sp) internal pure returns (string memory j) {
        j = '"inputs": {"collaterals": [';
        for (uint256 i; i < sp.colls.length; ++i) {
            j = string.concat(j, i > 0 ? ", " : "", _collJson(sp.colls[i]));
        }
        j = string.concat(
            j,
            "], ",
            _u("collateralIndex", sp.idx),
            ", ",
            _u("debt", sp.debt),
            ", ",
            _u("debtPrice", 1e8),
            ", ",
            _u("debtDecimals", 6),
            ", ",
            _u("maxRepay", sp.maxRepay),
            "}"
        );
    }

    function _expected(Out memory o) internal pure returns (string memory) {
        string memory acct = string.concat(
            _u("healthFactor", o.acct.healthFactor),
            ", ",
            _u("totalCollateralValue", o.acct.totalCollateralValue),
            ", ",
            _u("totalDebtValueRay", o.acct.totalDebtValueRay),
            ", ",
            _u("activeCollateralCount", o.acct.activeCollateralCount)
        );
        if (o.reverts) {
            return
                string.concat(
                    '"expected": {', _b("reverts", true), ", ", _q("error", "MustNotLeaveDust"), ", ", acct, "}"
                );
        }
        return string.concat(
            '"expected": {',
            _b("reverts", false),
            ", ",
            acct,
            ", ",
            _u("liquidationBonus", o.a.liquidationBonus),
            ", ",
            _u("repay", o.a.repay),
            ", ",
            _u("seized", o.a.seized),
            ", ",
            _u("toLiquidator", o.a.toLiquidator),
            ", ",
            _u("protocolFee", o.a.protocolFee),
            ", ",
            _b("deficit", o.deficit),
            "}"
        );
    }

    function _build() internal view returns (string memory j, string[] memory paths, string[] memory regions) {
        Spec[] memory s = _specs();
        paths = new string[](s.length);
        regions = new string[](s.length);
        j = string.concat(
            "{\n",
            _q(
                "source",
                "contracts/test/market/LiquidationVectors.t.sol (GG_WRITE_VECTORS=1 forge test --match-contract LiquidationVectors)"
            ),
            ",\n",
            _q(
                "library",
                "contracts/src/market/LiquidationMath.sol marketLiquidation (identity mode: hub totals 0/0, drawnIndex RAY, premium 0)"
            ),
            ",\n",
            _q(
                "units",
                "prices 8 decimals; debt and repay in MockUSDC units (6 decimals) at debtPrice 1e8; collateral amounts in token units; bps for factors; healthFactor WAD; values 1e26 = $1, debt value ray-scaled"
            ),
            ",\n",
            _q(
                "config",
                "targetHealthFactor 1240000000000000000, healthFactorForMaxBonus 900000000000000000, liquidationBonusFactor 9000"
            ),
            ",\n",
            _u("count", s.length),
            ',\n"cases": [\n'
        );
        for (uint256 i; i < s.length; ++i) {
            Out memory o = _out(s[i]);
            paths[i] = string.concat(o.path, o.deficit ? "+deficit" : "");
            regions[i] = o.region;
            j = string.concat(
                j,
                "{",
                _q("id", s[i].id),
                ", ",
                _q("path", paths[i]),
                ", ",
                _q("bonusRegion", o.region),
                ", ",
                _inputs(s[i]),
                ", ",
                _expected(o),
                i + 1 < s.length ? "},\n" : "}\n"
            );
        }
        j = string.concat(j, "]\n}\n");
    }

    // ------------------------------------------------------------------ tests

    function test_vectors_matchFile() public {
        (string memory j,,) = _build();
        if (vm.envOr("GG_WRITE_VECTORS", false)) {
            vm.writeFile(PATH, j);
            return;
        }
        assertEq(vm.readFile(PATH), j, "liquidation.json is out of date: rerun with GG_WRITE_VECTORS=1");
    }

    function test_coverage() public view {
        (, string[] memory paths, string[] memory regions) = _build();
        assertGe(paths.length, 40, "at least 40 cases (F05 L5)");
        string[7] memory need = ["target", "debtDust", "cap", "collDust", "cover", "MustNotLeaveDust", "deficit"];
        for (uint256 k; k < need.length; ++k) {
            uint256 c;
            for (uint256 i; i < paths.length; ++i) {
                if (LiquidationPath.contains(paths[i], need[k])) ++c;
            }
            assertGt(c, 0, string.concat("path not covered: ", need[k]));
        }
        string[3] memory reg = ["maxBonus", "interpolated", "nearOne"];
        for (uint256 k; k < 3; ++k) {
            uint256 c;
            for (uint256 i; i < regions.length; ++i) {
                if (keccak256(bytes(regions[i])) == keccak256(bytes(reg[k]))) ++c;
            }
            assertGt(c, 0, string.concat("bonus region not covered: ", reg[k]));
        }
    }
}
