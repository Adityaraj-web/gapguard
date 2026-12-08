// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {Phase, Quote, RiskLevel} from "../../src/lib/Types.sol";
import {MarketFixture} from "./utils/MarketFixture.sol";

/// Risk mode on borrow and withdraw checks (F05 L4): FROZEN/RESUMING use borrowPrice = min(price, lo) (F04's stale
/// rule: min(price, lo, fallbackLo)); STRESS counts the asset's CF at stressCfMultiplierBps; PAUSED counts it as 0.
/// None of it changes the liquidation HF (D-013).
contract GapguardMarketRiskTest is MarketFixture {
    uint256 constant AMT = 10e18;

    function setUp() public override {
        super.setUp();
        _deposit(alice, tsla, AMT);
    }

    function _expectBorrowLimit(uint256 max) internal {
        uint256 snap = vm.snapshotState();
        vm.prank(alice);
        vm.expectRevert();
        market.borrow(max + 1);
        _borrow(alice, max);
        assertGe(market.riskHealthFactor(alice), 1e18);
        vm.revertToState(snap);
    }

    function test_open_borrowAtPrice() public {
        assertEq(uint8(oracle.phase()), uint8(Phase.OPEN));
        _expectBorrowLimit(_maxDebt(AMT, P_TSLA, 6500));
    }

    function test_frozen_freshBand_borrowAtMinPriceLo() public {
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 0);
        // price above lo: lo binds
        _expectBorrowLimit(_maxDebt(AMT, LO, 6500));
        // price below lo: the price binds
        _priceTsla(LO - 1e8);
        _expectBorrowLimit(_maxDebt(AMT, LO - 1e8, 6500));
    }

    function test_frozen_bandAgeExactlyMaxBandAge_stillFresh() public {
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 0);
        vm.warp(block.timestamp + reg.maxBandAge());
        Quote memory q = oracle.quote(address(tsla));
        assertFalse(q.stale);
        assertEq(uint8(q.riskLevel), uint8(RiskLevel.NORMAL));
        _expectBorrowLimit(_maxDebt(AMT, LO, 6500));
    }

    function test_frozen_bandAgeMaxPlusOne_paused_assetCountsZero() public {
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 0);
        vm.warp(block.timestamp + reg.maxBandAge() + 1);
        Quote memory q = oracle.quote(address(tsla));
        assertTrue(q.stale);
        assertEq(uint8(q.riskLevel), uint8(RiskLevel.PAUSED));
        assertEq(q.borrowPrice, FB); // min(price, lo, fallbackLo)
        assertEq(market.riskHealthFactor(alice), type(uint256).max); // no debt yet
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.HealthFactorBelowOne.selector, uint256(0)));
        market.borrow(1);
    }

    function test_frozen_noBand_paused() public {
        vm.warp(w.freezeStart);
        assertEq(uint8(oracle.riskLevel(address(tsla))), uint8(RiskLevel.PAUSED));
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.HealthFactorBelowOne.selector, uint256(0)));
        market.borrow(1);
    }

    function test_resuming_noBand_paused() public {
        vm.warp(w.resumeAt);
        assertEq(uint8(oracle.phase()), uint8(Phase.RESUMING));
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.HealthFactorBelowOne.selector, uint256(0)));
        market.borrow(1);
    }

    function test_paused_otherAssetStillCounts() public {
        _deposit(alice, amzn, AMT);
        vm.warp(w.freezeStart);
        _band(address(amzn), P_AMZN, P_AMZN - 10e8, P_AMZN + 10e8, P_AMZN - 20e8, 0); // TSLA has no band: PAUSED
        _expectBorrowLimit(_maxDebt(AMT, P_AMZN - 10e8, 7300));
    }

    function test_stress_modeFlag_multiplier80() public {
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 1);
        assertEq(uint8(oracle.riskLevel(address(tsla))), uint8(RiskLevel.STRESS));
        _expectBorrowLimit(_maxDebt(AMT, LO, 6500 * 8000 / 10_000)); // 5,200 bps
        market.setStressCfMultiplierBps(5000);
        _expectBorrowLimit(_maxDebt(AMT, LO, 3250));
    }

    function test_stress_widthOverMax_multiplier() public {
        vm.warp(w.freezeStart);
        // (hi - lo) / anchor = 25% > maxWidthBps 20% (F04)
        uint256 hi = LO + P_TSLA / 4;
        _band(address(tsla), P_TSLA, LO, hi, FB, 0);
        assertEq(uint8(oracle.riskLevel(address(tsla))), uint8(RiskLevel.STRESS));
        _expectBorrowLimit(_maxDebt(AMT, LO, 5200));
    }

    function test_stress_withdrawCheckUsesMultiplier() public {
        _borrow(alice, _maxDebt(5e18, LO, 5200));
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 1);
        vm.prank(alice);
        vm.expectRevert(); // 1e12 wei (~$0.0004) is past the rounding slack of a 1-unit debt limit; 1 wei is not
        market.withdrawCollateral(address(tsla), 5e18 + 1e12);
        vm.prank(alice);
        market.withdrawCollateral(address(tsla), 5e18);
    }

    function test_paused_repayAndDepositStillWork() public {
        _borrow(alice, 1_000e6);
        vm.warp(w.freezeStart); // no band: PAUSED
        assertEq(uint8(oracle.riskLevel(address(tsla))), uint8(RiskLevel.PAUSED));
        assertEq(market.riskHealthFactor(alice), 0);
        vm.startPrank(alice);
        usdc.approve(address(market), type(uint256).max);
        market.repay(400e6, alice);
        vm.stopPrank();
        _deposit(alice, tsla, 1e18);
        assertEq(market.debtOf(alice), 600e6);
        assertEq(market.collateralOf(alice, address(tsla)), AMT + 1e18);
        // but no withdrawal while debt remains
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.HealthFactorBelowOne.selector, uint256(0)));
        market.withdrawCollateral(address(tsla), 1);
    }

    function test_paused_withdrawWithNoDebt_ok() public {
        vm.warp(w.freezeStart);
        vm.prank(alice);
        market.withdrawCollateral(address(tsla), AMT);
        assertEq(tsla.balanceOf(alice), AMT);
    }

    function test_riskMode_doesNotChangeLiquidationHf() public {
        _borrow(alice, 1_000e6);
        uint256 hfOpen = market.healthFactor(alice);
        vm.warp(w.freezeStart);
        assertEq(market.healthFactor(alice), hfOpen); // PAUSED (no band)
        _band(address(tsla), P_TSLA, LO, HI, FB, 1); // STRESS
        assertEq(market.healthFactor(alice), hfOpen);
        assertLt(market.riskHealthFactor(alice), hfOpen);
        vm.warp(w.resumeAt);
        assertEq(market.healthFactor(alice), hfOpen);
    }
}
