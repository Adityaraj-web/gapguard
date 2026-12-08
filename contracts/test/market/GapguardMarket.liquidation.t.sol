// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";
import {Phase} from "../../src/lib/Types.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {MarketFixture} from "./utils/MarketFixture.sol";

/// Liquidation (F05 L4): the Aave-mirror path in OPEN and FROZEN at liquidationPrice; UseOpeningCross in RESUMING when
/// a venue is set; the normal path again after crossEndsAt; bad debt recorded, not socialised.
contract GapguardMarketLiquidationTest is MarketFixture {
    struct Expect {
        LM.Amounts a;
        LM.AccountData acct;
    }

    function setUp() public override {
        super.setUp();
        _deposit(alice, tsla, 10e18);
        _borrow(alice, _maxDebt(10e18, P_TSLA, 6500)); // HF exactly 1
        usdc.mint(liquidator, 10_000_000e6);
        vm.prank(liquidator);
        usdc.approve(address(market), type(uint256).max);
    }

    /// The library's result for `user` liquidating `asset` (the reference proven on the Base fork).
    function _expect(address user, MockStock asset, uint256 maxRepay) internal view returns (Expect memory e) {
        address[] memory assets = market.collateralAssets();
        LM.MarketCollateral[] memory colls = new LM.MarketCollateral[](assets.length);
        uint256 idx;
        for (uint256 i; i < assets.length; ++i) {
            if (assets[i] == address(asset)) idx = i;
            uint256 amt = market.collateralOf(user, assets[i]);
            if (amt == 0) continue;
            IGapguardMarket.CollateralConfig memory c = market.collateralConfig(assets[i]);
            colls[i] = LM.MarketCollateral(
                amt,
                oracle.liquidationPrice(assets[i]),
                c.decimals,
                c.collateralFactor,
                c.maxLiquidationBonus,
                c.liquidationFee
            );
        }
        (e.a, e.acct) = LM.marketLiquidation(colls, idx, market.debtOf(user), 1e8, 6, maxRepay, _cfg());
    }

    function _liquidateAndCheck(address user, MockStock asset, uint256 maxRepay) internal returns (Expect memory e) {
        e = _expect(user, asset, maxRepay);
        uint256 debt0 = market.debtOf(user);
        uint256 coll0 = market.collateralOf(user, address(asset));
        uint256 usdc0 = usdc.balanceOf(liquidator);
        uint256 fee0 = asset.balanceOf(feeRecipient);
        vm.expectEmit(address(market));
        emit IGapguardMarket.Liquidated(
            user,
            address(asset),
            liquidator,
            e.a.repay,
            e.a.seized,
            e.a.toLiquidator,
            e.a.protocolFee,
            e.a.liquidationBonus,
            e.acct.healthFactor
        );
        vm.prank(liquidator);
        (uint256 r, uint256 s, uint256 f) = market.liquidate(user, address(asset), maxRepay);
        assertEq(r, e.a.repay);
        assertEq(s, e.a.seized);
        assertEq(f, e.a.protocolFee);
        assertEq(usdc0 - usdc.balanceOf(liquidator), e.a.repay, "liquidator pays repay");
        assertEq(asset.balanceOf(liquidator), e.a.toLiquidator, "liquidator receives toLiquidator");
        assertEq(asset.balanceOf(feeRecipient) - fee0, e.a.protocolFee, "fee to recipient");
        assertEq(e.a.toLiquidator + e.a.protocolFee, e.a.seized);
        assertEq(coll0 - market.collateralOf(user, address(asset)), e.a.seized);
        if (market.badDebt() == 0) assertEq(debt0 - market.debtOf(user), e.a.repay);
    }

    // ------------------------------------------------------------------ OPEN and FROZEN

    function test_liquidate_open() public {
        _priceTsla(P_TSLA * 95 / 100);
        Expect memory e = _liquidateAndCheck(alice, tsla, type(uint256).max);
        assertLt(e.acct.healthFactor, 1e18);
        assertGt(e.a.liquidationBonus, 10_000);
        assertEq(market.totalDebt(), market.debtOf(alice));
        assertEq(market.totalCollateral(address(tsla)), market.collateralOf(alice, address(tsla)));
    }

    function test_liquidate_frozen_atFeedPrice() public {
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 0);
        // HF at the feed price is 1: not liquidatable, though borrowPrice (lo) is lower
        assertEq(market.healthFactor(alice), 1e18);
        vm.prank(liquidator);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.NotLiquidatable.selector, uint256(1e18)));
        market.liquidate(alice, address(tsla), type(uint256).max);
        _priceTsla(P_TSLA - 1e8);
        _liquidateAndCheck(alice, tsla, type(uint256).max);
    }

    function test_liquidate_coverBinding() public {
        _priceTsla(P_TSLA * 95 / 100);
        Expect memory e = _liquidateAndCheck(alice, tsla, 100e6);
        assertEq(e.a.repay, 100e6);
    }

    function test_liquidate_maxBonusRegion() public {
        _priceTsla(P_TSLA * 85 / 100);
        Expect memory e = _liquidateAndCheck(alice, tsla, type(uint256).max);
        assertLe(e.acct.healthFactor, 0.9e18);
        assertEq(e.a.liquidationBonus, 10_550);
    }

    /// bob: 4 TSLA, debt ~$1,055. At 95% the debt to target is ~$550, leaving ~$505 < $1,000: debt dust, so the
    /// whole debt must be covered (F11, F14).
    function _smallPosition() internal returns (uint256 debt) {
        _deposit(bob, tsla, 4e18);
        debt = _maxDebt(4e18, P_TSLA, 6500);
        _borrow(bob, debt);
        _priceTsla(P_TSLA * 95 / 100);
    }

    function test_liquidate_mustNotLeaveDust() public {
        uint256 debt = _smallPosition();
        vm.prank(liquidator);
        vm.expectRevert(LM.MustNotLeaveDust.selector);
        market.liquidate(bob, address(tsla), debt - 1);
    }

    function test_liquidate_multiCollateral_noBadDebt() public {
        _deposit(bob, tsla, 10e18);
        _deposit(bob, amzn, 1e18);
        _borrow(bob, _maxDebt(10e18, P_TSLA, 6500) + _maxDebt(1e18, P_AMZN, 7300));
        _priceTsla(P_TSLA / 10); // TSLA crash: its collateral is taken in full, AMZN remains
        _liquidateAndCheck(bob, tsla, type(uint256).max);
        assertEq(market.collateralOf(bob, address(tsla)), 0);
        assertEq(market.badDebt(), 0);
        assertGt(market.debtOf(bob), 0);
    }

    // ------------------------------------------------------------------ phases and the cross

    function test_liquidate_resuming_useOpeningCross() public {
        market.setCrossVenue(makeAddr("venue"));
        vm.warp(w.resumeAt);
        assertEq(uint8(oracle.phase()), uint8(Phase.RESUMING));
        _priceTsla(P_TSLA / 2);
        vm.prank(liquidator);
        vm.expectRevert(IGapguardMarket.UseOpeningCross.selector);
        market.liquidate(alice, address(tsla), type(uint256).max);
    }

    function test_liquidate_resuming_noVenue_normal() public {
        vm.warp(w.resumeAt);
        _priceTsla(P_TSLA * 95 / 100);
        _liquidateAndCheck(alice, tsla, type(uint256).max);
    }

    function test_liquidate_afterCrossEndsAt_normal() public {
        market.setCrossVenue(makeAddr("venue"));
        vm.warp(w.crossEndsAt);
        assertEq(uint8(oracle.phase()), uint8(Phase.OPEN));
        _priceTsla(P_TSLA * 95 / 100);
        _liquidateAndCheck(alice, tsla, type(uint256).max);
    }

    // ------------------------------------------------------------------ checks

    function test_liquidate_checks() public {
        _priceTsla(P_TSLA * 95 / 100);
        vm.prank(alice);
        vm.expectRevert(IGapguardMarket.SelfLiquidation.selector);
        market.liquidate(alice, address(tsla), 1);
        vm.startPrank(liquidator);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.liquidate(alice, address(tsla), 0);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.NotListed.selector, address(usdc)));
        market.liquidate(alice, address(usdc), 1);
        vm.expectRevert(IGapguardMarket.NoCollateral.selector);
        market.liquidate(alice, address(amzn), 1);
        vm.stopPrank();
        _deposit(bob, tsla, 1e18);
        vm.prank(liquidator);
        vm.expectRevert(IGapguardMarket.NoDebt.selector);
        market.liquidate(bob, address(tsla), 1);
    }

    function test_liquidate_healthyReverts() public {
        uint256 hf = market.healthFactor(alice);
        vm.prank(liquidator);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.NotLiquidatable.selector, hf));
        market.liquidate(alice, address(tsla), type(uint256).max);
    }

    // ------------------------------------------------------------------ bad debt

    function test_badDebt_recorded() public {
        _priceTsla(P_TSLA / 10);
        Expect memory e = _expect(alice, tsla, type(uint256).max);
        assertEq(e.a.seized, 10e18, "cap: all collateral");
        uint256 left = market.debtOf(alice) - e.a.repay;
        assertGt(left, 0);
        vm.expectEmit(address(market));
        emit IGapguardMarket.BadDebtRecorded(alice, left);
        _liquidateAndCheck(alice, tsla, type(uint256).max);
        assertEq(market.badDebt(), left);
        assertEq(market.debtOf(alice), 0);
        assertEq(market.totalDebt(), 0);
        assertEq(market.borrowers().length, 0);
    }

    function test_targetPath_keepsBorrower() public {
        _priceTsla(P_TSLA * 95 / 100);
        Expect memory e = _liquidateAndCheck(alice, tsla, type(uint256).max);
        assertLt(e.a.repay, _maxDebt(10e18, P_TSLA, 6500)); // target path: $1,375.89 of $2,638.25
        assertGe(market.healthFactor(alice), 1.24e18); // at or above target
        assertEq(market.borrowers().length, 1);
    }

    function test_debtDust_fullLiquidation_removesBorrower() public {
        uint256 debt = _smallPosition();
        Expect memory e = _liquidateAndCheck(bob, tsla, type(uint256).max);
        assertEq(e.a.repay, debt);
        assertEq(market.debtOf(bob), 0);
        address[] memory b = market.borrowers();
        assertEq(b.length, 1);
        assertEq(b[0], alice);
    }
}
