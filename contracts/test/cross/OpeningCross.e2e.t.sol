// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {CrossKeeper} from "../../src/cross/CrossKeeper.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {Reports} from "../utils/Reports.sol";
import {CrossFixture} from "./utils/CrossFixture.sol";

/// End to end on F04/F05's real contracts (BandRegistry bands via onReport, GapguardOracle, ReplayFeed,
/// GapguardMarket) with OpeningCross as the venue and CrossKeeper reports: freeze → bids → RESUMING → enlist (after
/// the feed reopens) → clear → settle → claims → after crossEndsAt the normal liquidation path.
contract OpeningCrossE2ETest is CrossFixture {
    CrossKeeper keeper;
    address t;
    address liquidatorX = makeAddr("liquidatorX");

    function setUp() public override {
        super.setUp();
        keeper = new CrossKeeper(forwarder, SEL, IOpeningCross(address(cross)));
        t = address(tsla);
    }

    // ------------------------------------------------------------------ helpers

    function _keeperEnlist(address asset, address[] memory us) internal {
        vm.prank(forwarder);
        keeper.onReport("", Reports.envelope(2, SEL, uint64(block.timestamp), abi.encode(asset, us)));
    }

    function _keeperClear(address asset) internal {
        vm.prank(forwarder);
        keeper.onReport("", Reports.envelope(3, SEL, uint64(block.timestamp), abi.encode(asset, CID)));
    }

    function _three(address a, address b, address c) internal pure returns (address[] memory us) {
        us = new address[](3);
        us[0] = a;
        us[1] = b;
        us[2] = c;
    }

    /// The Aave-mirror amounts for `user`'s `asset` at the current liquidation price (what enlist/liquidate must use).
    function _aave(address user, address asset) internal view returns (LM.Amounts memory a) {
        address[] memory assets = market.collateralAssets();
        LM.MarketCollateral[] memory c = new LM.MarketCollateral[](assets.length);
        uint256 idx;
        for (uint256 i; i < assets.length; ++i) {
            if (assets[i] == asset) idx = i;
            uint256 amt = market.collateralOf(user, assets[i]);
            if (amt == 0) continue;
            IGapguardMarket.CollateralConfig memory cfg = market.collateralConfig(assets[i]);
            c[i] = LM.MarketCollateral(
                amt, oracle.liquidationPrice(assets[i]), cfg.decimals, cfg.collateralFactor, cfg.maxLiquidationBonus, cfg.liquidationFee
            );
        }
        (a,) = LM.marketLiquidation(c, idx, market.debtOf(user), 1e8, 6, type(uint256).max, _cfg());
    }

    /// A2: per lot, proceeds >= sold·reserve/k − 1, and reserve >= P·10,000/maxBonus.
    function _checkNeverWorse(address asset) internal view {
        IOpeningCross.Cross memory c = cross.crossOf(asset, CID);
        if (c.oraclePrice != 0) {
            assertGe(c.reserve, Math.mulDiv(c.oraclePrice, 10_000, c.maxBonus, Math.Rounding.Ceil));
            assertGe(c.reserve, c.floor);
        }
        uint256 n = cross.lotCount(asset, CID);
        for (uint256 i; i < n; ++i) {
            (uint256 sold, uint256 proceeds, uint256 returned) = cross.previewLot(asset, CID, i);
            assertEq(sold + returned, cross.lotAt(asset, CID, i).seized);
            if (sold > 0) assertGe(proceeds + 1, Math.mulDiv(sold, c.reserve, c.k));
        }
    }

    /// After every lot is settled and every bid claimed: the cross holds exactly the dust, which sweepDust empties.
    function _drainAndSweep(address asset, uint256 firstBid, uint256 lastBid) internal {
        cross.settleLots(asset, CID, 0, 64);
        _claimAll(firstBid, lastBid);
        IOpeningCross.Cross memory c = cross.crossOf(asset, CID);
        assertEq(c.unclaimedBids, 0);
        assertEq(c.unsettledLots, 0);
        uint256 du = c.claimedSpent - c.paidToLots;
        uint256 dq = c.supply - c.returnedToLots - c.claimedCollateral;
        assertEq(MockStock(asset).balanceOf(address(cross)), dq);
        assertLe(du, lastBid - firstBid + 1);
        assertLe(dq, lastBid - firstBid + 1);
        cross.sweepDust(asset, CID);
        assertEq(MockStock(asset).balanceOf(address(cross)), 0);
    }

    function _liquidateMax(address user, address asset) internal returns (uint256 repaid, uint256 seized) {
        usdc.mint(liquidatorX, 10_000_000e6);
        vm.startPrank(liquidatorX);
        usdc.approve(address(market), type(uint256).max);
        (repaid, seized,) = market.liquidate(user, asset, type(uint256).max);
        vm.stopPrank();
    }

    // ------------------------------------------------------------------ scenarios

    function test_e2e_oversubscribed_surplus() public {
        uint256 debtA = _position(alice, tsla, 100e18, 9_900);
        _position(bob, tsla, 50e18, 9_900);
        _position(carol, tsla, 10e18, 5_000);

        _freezeWithBand();
        uint256 b1 = _bid(bidder1, t, 70, 20_000e6);
        _bid(bidder2, t, 64, 1_000_000e6);
        uint256 b3 = _bid(bidder3, t, 10, 50_000e6);
        uint256 wd = _bid(dave, t, 80, 5_000e6);
        vm.prank(dave);
        cross.withdraw(wd);

        // RESUMING, the feed has not reopened yet: the keeper's ENLIST report skips everyone (PriceNotReopened)
        vm.warp(w.resumeAt + 5);
        _keeperEnlist(t, _three(alice, bob, carol));
        assertEq(cross.lotCount(t, CID), 0);
        usdc.mint(liquidatorX, 1e12);
        vm.prank(liquidatorX);
        vm.expectRevert(IGapguardMarket.UseOpeningCross.selector);
        market.liquidate(alice, t, type(uint256).max);

        _reopen(9_000);
        LM.Amounts memory expA = _aave(alice, t);
        vm.warp(block.timestamp + 60);
        _keeperEnlist(t, _three(alice, bob, carol));
        assertEq(cross.lotCount(t, CID), 2); // carol skipped (healthy)
        assertEq(cross.lotAt(t, CID, 0).seized, expA.seized); // the Aave-mirror seize amount
        assertEq(cross.lotAt(t, CID, 0).repay, expA.repay);
        assertEq(market.pendingOf(alice), expA.repay);

        // bids lock at resumeAt, more bids are still welcome
        vm.prank(bidder1);
        vm.expectRevert(IOpeningCross.WithdrawClosed.selector);
        cross.withdraw(b1);
        uint256 b5 = _bid(bidder1, t, 66, 1_000e6);

        vm.warp(_clearAt());
        assertTrue(reg.isStale(t));
        _keeperClear(t);
        IOpeningCross.Cross memory c = _cx(t);
        assertEq(c.result.mode, CM.MODE_PRO_RATA);
        assertEq(c.result.price, _tickPrice(t, 64));
        assertEq(c.result.sold, c.supply);
        assertEq(c.unsettledLots, 0);
        _checkNeverWorse(t);

        // surplus reached the borrowers and the debt left is the debt not in the lot
        assertGt(market.surplusOf(alice), 0);
        assertEq(market.debtOf(alice), debtA - expA.repay);
        assertEq(market.pendingOf(alice), 0);
        uint256 s = market.surplusOf(alice);
        vm.prank(alice);
        market.withdrawSurplus();
        assertEq(usdc.balanceOf(alice), debtA + s);

        // claims: bidder3 (below the clearing tick) refunded in full
        cross.claim(b3);
        assertEq(usdc.balanceOf(bidder3), 50_000e6);
        _drainAndSweep(t, b1, b5);

        // after crossEndsAt the normal path is back for whatever is still liquidatable
        vm.warp(w.crossEndsAt);
        if (market.healthFactor(alice) < 1e18) _liquidateMax(alice, t);
    }

    function test_e2e_undersubscribed_partialReturn_thenFallback() public {
        _position(alice, tsla, 100e18, 9_900);
        _freezeWithBand();
        uint256 b1 = _bid(bidder1, t, 40, 2_000e6);
        _reopen(9_000);
        cross.enlist(alice, t);
        uint256 seized = cross.lotAt(t, CID, 0).seized;
        uint256 coll0 = market.collateralOf(alice, t);
        vm.warp(_clearAt());
        cross.clear(t);
        IOpeningCross.Cross memory c = _cx(t);
        assertEq(c.result.mode, CM.MODE_UNDER);
        assertEq(c.result.price, c.reserve);
        _checkNeverWorse(t);
        (uint256 sold,, uint256 returned) = cross.previewLot(t, CID, 0);
        assertGt(returned, 0);
        _drainAndSweep(t, b1, b1);
        assertEq(market.collateralOf(alice, t), coll0 + returned);
        assertEq(sold + returned, seized);
        vm.warp(w.crossEndsAt);
        assertLt(market.healthFactor(alice), 1e18);
        LM.Amounts memory exp = _aave(alice, t);
        (uint256 repaid, uint256 seized2) = _liquidateMax(alice, t);
        assertEq(repaid, exp.repay);
        assertEq(seized2, exp.seized);
    }

    function test_e2e_noBids_allReturned_fallbackAfterCrossEndsAt() public {
        _position(alice, tsla, 100e18, 9_900);
        _freezeWithBand();
        _reopen(9_000);
        cross.enlist(alice, t);
        uint256 coll0 = market.collateralOf(alice, t);
        uint256 seized = cross.lotAt(t, CID, 0).seized;
        vm.warp(_clearAt());
        _keeperClear(t);
        assertEq(_cx(t).result.mode, CM.MODE_NO_DEMAND);
        assertEq(market.collateralOf(alice, t), coll0 + seized);
        usdc.mint(liquidatorX, 1e12);
        vm.prank(liquidatorX);
        vm.expectRevert(IGapguardMarket.UseOpeningCross.selector); // still RESUMING
        market.liquidate(alice, t, type(uint256).max);
        vm.warp(w.crossEndsAt);
        LM.Amounts memory exp = _aave(alice, t);
        (uint256 repaid,) = _liquidateMax(alice, t);
        assertEq(repaid, exp.repay);
        cross.sweepDust(t, CID);
    }

    function test_e2e_lowPrice_partialRepay_unpaidBackToDebt() public {
        uint256 debtA = _position(alice, tsla, 100e18, 9_900);
        _freezeWithBand();
        _reopen(9_300); // P/maxBonus above the floor: the reserve binds
        cross.enlist(alice, t);
        IOpeningCross.Lot memory lot = cross.lotAt(t, CID, 0);
        IOpeningCross.Cross memory c0 = _cx(t);
        uint256 p = oracle.liquidationPrice(t);
        uint256 reserve = CM.reservePrice(c0.floor, p, c0.maxBonus);
        assertGt(reserve, c0.floor);
        uint256 minTick = CM.minTickFor(c0.floor, c0.tickSize, reserve);
        // exactly enough budget for the whole lot just above the reserve
        uint256 budget = Math.mulDiv(lot.seized, reserve * 10_001 / 10_000, c0.k, Math.Rounding.Ceil);
        uint256 b1 = _bid(bidder1, t, minTick + 1, budget);
        vm.warp(_clearAt());
        cross.clear(t);
        IOpeningCross.Cross memory c = _cx(t);
        assertEq(c.result.mode, CM.MODE_EXACT);
        assertEq(c.reserve, reserve);
        assertGe(c.result.price, reserve);
        _checkNeverWorse(t);
        (, uint256 proceeds,) = cross.previewLot(t, CID, 0);
        assertLt(proceeds, lot.repay); // sold below repay/seized: partial repayment
        cross.settleLots(t, CID, 0, 1);
        assertEq(market.debtOf(alice), debtA - lot.repay + (lot.repay - proceeds));
        assertEq(market.surplusOf(alice), 0);
        _drainAndSweep(t, b1, b1);
    }

    /// A2: thin demand only below the reserve: nothing sells, the collateral returns, and after crossEndsAt the normal
    /// liquidation gives exactly LiquidationMath's result at that block.
    function test_e2e_thinDemandBelowReserve_returns_thenAaveResult() public {
        _position(alice, tsla, 100e18, 9_900);
        _freezeWithBand();
        uint256 b1 = _bid(bidder1, t, 0, 100_000e6); // at the floor
        uint256 b2 = _bid(bidder2, t, 3, 100_000e6);
        _reopen(9_300);
        cross.enlist(alice, t);
        uint256 coll0 = market.collateralOf(alice, t);
        uint256 seized = cross.lotAt(t, CID, 0).seized;
        vm.warp(_clearAt());
        cross.clear(t);
        IOpeningCross.Cross memory c = _cx(t);
        assertGt(CM.minTickFor(c.floor, c.tickSize, c.reserve), 3);
        assertEq(c.result.mode, CM.MODE_NO_DEMAND);
        _drainAndSweep(t, b1, b2);
        assertEq(usdc.balanceOf(bidder1), 100_000e6);
        assertEq(usdc.balanceOf(bidder2), 100_000e6);
        assertEq(market.collateralOf(alice, t), coll0 + seized);
        vm.warp(w.crossEndsAt);
        LM.Amounts memory exp = _aave(alice, t);
        uint256 debtBefore = market.debtOf(alice);
        (uint256 repaid, uint256 seized2) = _liquidateMax(alice, t);
        assertEq(repaid, exp.repay);
        assertEq(seized2, exp.seized);
        assertEq(market.debtOf(alice), debtBefore - exp.repay);
        assertEq(tsla.balanceOf(liquidatorX), exp.toLiquidator);
    }

    function test_e2e_noBandWindow_liquidationWaitsForCrossEndsAt() public {
        _position(alice, tsla, 100e18, 9_900);
        vm.warp(w.freezeStart);
        // no band for TSLA in this window
        vm.warp(w.resumeAt + 30);
        _priceTsla(P_TSLA * 9_000 / 10_000);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.NoBand.selector, t, CID));
        cross.enlist(alice, t);
        usdc.mint(liquidatorX, 1e12);
        vm.prank(liquidatorX);
        vm.expectRevert(IGapguardMarket.UseOpeningCross.selector);
        market.liquidate(alice, t, type(uint256).max);
        vm.warp(w.crossEndsAt);
        LM.Amounts memory exp = _aave(alice, t);
        (uint256 repaid,) = _liquidateMax(alice, t);
        assertEq(repaid, exp.repay);
    }

    function test_e2e_twoAssets_multiLotBorrower() public {
        // dave: a little TSLA and more AMZN, both drop 20%; alice: TSLA only
        _deposit(dave, tsla, 5e18);
        _deposit(dave, amzn, 100e18);
        uint256 capD = _maxDebt(5e18, P_TSLA, pT.collateralFactor) + _maxDebt(100e18, P_AMZN, pA.collateralFactor);
        _borrow(dave, capD * 9_900 / 10_000);
        _position(alice, tsla, 100e18, 9_900);
        _freezeWithBand();
        uint256 b1 = _bid(bidder1, t, 40, 1_000_000e6);
        uint256 b2 = _bid(bidder2, address(amzn), 40, 1_000_000e6);
        vm.warp(w.resumeAt + 30);
        _priceTsla(P_TSLA * 8_000 / 10_000);
        _priceAmzn(P_AMZN * 8_000 / 10_000);
        cross.enlist(dave, t);
        assertLt(market.healthFactor(dave), 1e18); // TSLA lot was collateral-capped
        cross.enlist(dave, address(amzn));
        cross.enlist(alice, t);
        assertEq(cross.lotCount(t, CID), 2);
        assertEq(cross.lotCount(address(amzn), CID), 1);
        vm.warp(_clearAt());
        _keeperClear(t);
        _keeperClear(address(amzn));
        _checkNeverWorse(t);
        _checkNeverWorse(address(amzn));
        assertEq(market.lotOf(dave, t).venue, address(0));
        assertEq(market.lotOf(dave, address(amzn)).venue, address(0));
        assertEq(market.pendingOf(dave), 0);
        assertEq(market.openLots(), 0);
        _drainAndSweep(t, b1, b1);
        _drainAndSweep(address(amzn), b2, b2);
    }

    function test_e2e_notReopened_backdatedRound_fallback() public {
        _position(alice, tsla, 100e18, 9_900);
        _freezeWithBand();
        uint256 b1 = _bid(bidder1, t, 40, 100_000e6);
        _reopen(9_000);
        cross.enlist(alice, t);
        uint256 seized = cross.lotAt(t, CID, 0).seized;
        uint256 coll0 = market.collateralOf(alice, t);
        vm.warp(_clearAt());
        feedTsla.pushAt(int256(P_TSLA * 9_000 / 10_000), w.resumeAt - 1);
        _keeperClear(t);
        assertEq(_cx(t).result.mode, CM.MODE_NOT_REOPENED);
        assertEq(market.collateralOf(alice, t), coll0 + seized);
        _drainAndSweep(t, b1, b1);
        assertEq(usdc.balanceOf(bidder1), 100_000e6);
        vm.warp(w.crossEndsAt);
        _priceTsla(P_TSLA * 9_000 / 10_000);
        LM.Amounts memory exp = _aave(alice, t);
        (uint256 repaid,) = _liquidateMax(alice, t);
        assertEq(repaid, exp.repay);
    }
}
