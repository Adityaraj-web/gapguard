// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {OpeningCross} from "../../src/cross/OpeningCross.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {IBandRegistry} from "../../src/interfaces/IBandRegistry.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {IGapguardOracle} from "../../src/interfaces/IGapguardOracle.sol";
import {MockUSDC} from "../../src/mocks/MockUSDC.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {CrossFixture} from "./utils/CrossFixture.sol";
import {HookUSDC} from "./utils/HookUSDC.sol";
import {MockStock} from "../mocks/MockStock.sol";

/// OpeningCross bids, timing, access, enlisting (with the reopen gate), clearing, settlement, claims and dust
/// (docs/specs/F06-plan.md §3, §8). Real F04/F05 contracts; closure CID from py/schedule.
contract OpeningCrossTest is CrossFixture {
    address t;

    function setUp() public override {
        super.setUp();
        t = address(tsla);
        _position(alice, tsla, 100e18, 9_900); // HF just above 1: liquidatable after a 10% drop
        _position(bob, tsla, 50e18, 9_900);
        _position(carol, tsla, 10e18, 5_000); // healthy after the drop
    }

    // ------------------------------------------------------------------ opening and bids

    function test_bid_beforeFreeze_noWindow() public {
        usdc.mint(bidder1, 100e6);
        vm.prank(bidder1);
        vm.expectRevert(IOpeningCross.NoWindow.selector);
        cross.bid(t, 400e8, 100e6);
    }

    function test_bid_noBand_reverts() public {
        vm.warp(w.freezeStart);
        vm.prank(bidder1);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.NoBand.selector, t, CID));
        cross.bid(t, 400e8, 100e6);
    }

    function test_open_snapshot() public {
        _freezeWithBand();
        uint256 id = _bid(bidder1, t, 10, 1_000e6);
        IOpeningCross.Cross memory c = _cx(t);
        assertTrue(c.opened);
        assertEq(c.closureId, CID);
        assertEq(c.lo, LO);
        assertEq(c.anchor, P_TSLA);
        assertEq(c.maxBonus, pT.maxLiquidationBonus);
        assertEq(c.floor, CM.floorPrice(LO, pT.maxLiquidationBonus));
        assertEq(c.tickSize, P_TSLA * 10 / 10_000);
        assertEq(c.k, 1e20);
        assertEq(c.clearAt, w.crossEndsAt - 600);
        assertEq(c.resumeAt, w.resumeAt);
        assertEq(c.activeBids, 1);
        assertEq(cross.bidOf(id).tick, 10);
        assertEq(cross.tickBudget(cross.crossIdOf(CID, t), 10), 1_000e6);
    }

    function test_bid_belowFloor_reverts() public {
        _freezeWithBand();
        uint256 floor = _priceFor(t, 0);
        usdc.mint(bidder1, 100e6);
        vm.startPrank(bidder1);
        usdc.approve(address(cross), 100e6);
        vm.expectRevert(abi.encodeWithSelector(CM.BelowFloor.selector, floor - 1, floor));
        cross.bid(t, floor - 1, 100e6);
        vm.expectRevert(abi.encodeWithSelector(CM.OffTick.selector, floor + 1));
        cross.bid(t, floor + 1, 100e6);
        vm.stopPrank();
    }

    function test_bid_aboveTop_clamped() public {
        _freezeWithBand();
        usdc.mint(bidder1, 100e6);
        vm.startPrank(bidder1);
        usdc.approve(address(cross), 100e6);
        uint256 id = cross.bid(t, 1e18, 100e6);
        vm.stopPrank();
        assertEq(cross.bidOf(id).tick, 511);
    }

    function test_bid_minBudget_and_cap() public {
        _freezeWithBand();
        uint256 p0 = _priceFor(t, 0);
        usdc.mint(bidder1, 10e6);
        vm.startPrank(bidder1);
        usdc.approve(address(cross), 10e6);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.BudgetTooSmall.selector, 10e6 - 1, 10e6));
        cross.bid(t, p0, 10e6 - 1);
        vm.stopPrank();

        cross.setCaps(2, 64); // before the cross opens: snapshotted at open
        _bid(bidder1, t, 0, 10e6);
        uint256 id2 = _bid(bidder2, t, 1, 10e6);
        uint256 p2 = _priceFor(t, 2);
        usdc.mint(bidder3, 10e6);
        vm.startPrank(bidder3);
        usdc.approve(address(cross), 10e6);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.BidCapReached.selector, 2));
        cross.bid(t, p2, 10e6);
        vm.stopPrank();
        vm.prank(bidder2);
        cross.withdraw(id2); // a withdrawn bid frees its slot
        _bid(bidder3, t, 2, 10e6);
    }

    function test_params_snapshotPerCross() public {
        _freezeWithBand();
        _bid(bidder1, t, 0, 10e6);
        IOpeningCross.Cross memory before = _cx(t);
        cross.setTickBps(25);
        cross.setCaps(1, 1);
        cross.setMinBidBudget(1_000e6);
        cross.setSettleBuffer(1800);
        IOpeningCross.Cross memory afterC = _cx(t);
        assertEq(afterC.tickSize, before.tickSize);
        assertEq(afterC.maxBids, 256);
        assertEq(afterC.maxLots, 64);
        assertEq(afterC.minBidBudget, 10e6);
        assertEq(afterC.clearAt, before.clearAt);
        // the AMZN cross opens later with the new parameters
        _bid(bidder1, address(amzn), 0, 1_000e6);
        assertEq(_cx(address(amzn)).tickSize, P_AMZN * 25 / 10_000);
        assertEq(_cx(address(amzn)).clearAt, w.crossEndsAt - 1800);
    }

    function test_firstBandFixesFloor() public {
        _freezeWithBand();
        vm.warp(w.freezeStart + 3600);
        _band(t, P_TSLA, LO - 2_000_000_000, HI, FB, 0); // a later, lower band before the cross opens
        _bid(bidder1, t, 0, 10e6);
        assertEq(_cx(t).lo, LO); // the first band, not the latest
        vm.warp(w.freezeStart + 7200);
        _band(t, P_TSLA, LO + 1_000_000_000, HI, FB, 0);
        assertEq(_cx(t).floor, CM.floorPrice(LO, pT.maxLiquidationBonus));
    }

    function test_setters_onlyOwner_andBounds() public {
        vm.startPrank(bidder1);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, bidder1));
        cross.setTickBps(5);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, bidder1));
        cross.setCaps(1, 1);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, bidder1));
        cross.setFeeRecipient(bidder1);
        vm.stopPrank();
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.setTickBps(0);
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.setCaps(257, 1);
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.setCaps(1, 65);
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.setSettleBuffer(0);
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.setMinBidBudget(0);
        vm.expectRevert(IOpeningCross.ZeroAddress.selector);
        cross.setFeeRecipient(address(0));
    }

    function test_constructor_zeroAddresses() public {
        vm.expectRevert(IOpeningCross.ZeroAddress.selector);
        new OpeningCross(
            IGapguardMarket(address(0)), IBandRegistry(address(reg)), IGapguardOracle(address(oracle)), usdc, dustBin
        );
        vm.expectRevert(IOpeningCross.ZeroAddress.selector);
        new OpeningCross(
            IGapguardMarket(address(market)), IBandRegistry(address(reg)), IGapguardOracle(address(oracle)), usdc, address(0)
        );
    }

    // ------------------------------------------------------------------ withdraw and top-up

    function test_withdraw_frozen_ok() public {
        _freezeWithBand();
        uint256 id = _bid(bidder1, t, 5, 500e6);
        bytes32 cid = cross.crossIdOf(CID, t);
        vm.prank(bidder1);
        cross.withdraw(id);
        assertEq(usdc.balanceOf(bidder1), 500e6);
        assertEq(cross.tickBudget(cid, 5), 0);
        assertEq(cross.tickBidCount(cid, 5), 0);
        (uint256 b0,) = cross.bitmapOf(cid);
        assertEq(b0, 0);
        assertEq(cross.bidOf(id).status, 2);
        vm.prank(bidder1);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.BadBidStatus.selector, uint8(2)));
        cross.withdraw(id);
    }

    function test_withdraw_resuming_reverts() public {
        _freezeWithBand();
        uint256 id = _bid(bidder1, t, 5, 500e6);
        vm.prank(bidder2);
        vm.expectRevert(IOpeningCross.NotBidder.selector);
        cross.withdraw(id);
        vm.warp(w.resumeAt);
        vm.prank(bidder1);
        vm.expectRevert(IOpeningCross.WithdrawClosed.selector);
        cross.withdraw(id);
    }

    function test_topUp_rules() public {
        _freezeWithBand();
        uint256 id = _bid(bidder1, t, 5, 500e6);
        usdc.mint(bidder1, 300e6);
        vm.startPrank(bidder1);
        usdc.approve(address(cross), 300e6);
        cross.topUp(id, 100e6);
        vm.warp(w.resumeAt + 60); // RESUMING: top-ups still allowed
        cross.topUp(id, 100e6);
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.topUp(id, 0);
        vm.warp(_clearAt());
        vm.expectRevert(IOpeningCross.BiddingClosed.selector);
        cross.topUp(id, 100e6);
        vm.stopPrank();
        assertEq(cross.bidOf(id).budget, 700e6);
        assertEq(cross.tickBudget(cross.crossIdOf(CID, t), 5), 700e6);
        vm.prank(bidder2);
        vm.expectRevert(IOpeningCross.NotBidder.selector);
        cross.topUp(id, 1);
    }

    function test_bid_resuming_ok_afterClearAt_closed() public {
        _freezeWithBand();
        vm.warp(w.resumeAt + 10);
        _bid(bidder1, t, 5, 500e6);
        vm.warp(_clearAt());
        usdc.mint(bidder2, 500e6);
        vm.startPrank(bidder2);
        usdc.approve(address(cross), 500e6);
        uint256 price = _priceFor(t, 5);
        vm.expectRevert(IOpeningCross.BiddingClosed.selector);
        cross.bid(t, price, 500e6);
        vm.stopPrank();
    }

    // ------------------------------------------------------------------ enlisting and the reopen gate (A1)

    function test_enlist_outsideResuming_reverts() public {
        _freezeWithBand();
        vm.expectRevert(IOpeningCross.EnlistClosed.selector);
        cross.enlist(alice, t);
    }

    function test_enlist_atResumeAt_preResumeFeed_reverts() public {
        _freezeWithBand();
        vm.warp(w.resumeAt);
        (, uint256 u) = cross.reopened(t, w.resumeAt);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.PriceNotReopened.selector, t, u, w.resumeAt));
        cross.enlist(alice, t);
    }

    function test_enlist_afterReopen_works() public {
        _freezeWithBand();
        _reopen(9_000);
        IGapguardMarket.Lot memory expected;
        cross.enlist(alice, t);
        expected = market.lotOf(alice, t);
        assertEq(expected.venue, address(cross));
        IOpeningCross.Lot memory lot = cross.lotAt(t, CID, 0);
        assertEq(lot.user, alice);
        assertEq(lot.seized, expected.seized);
        assertEq(lot.repay, expected.repay);
        assertEq(lot.cumSeized, expected.seized);
        assertEq(_cx(t).supply, expected.seized);
        assertEq(tsla.balanceOf(address(cross)), expected.seized);
    }

    function test_enlist_afterClearAt_reverts() public {
        _freezeWithBand();
        _reopen(9_000);
        vm.warp(_clearAt());
        vm.expectRevert(IOpeningCross.EnlistClosed.selector);
        cross.enlist(alice, t);
    }

    function test_enlist_healthy_reverts_twice_reverts() public {
        _freezeWithBand();
        _reopen(9_000);
        vm.expectPartialRevert(IGapguardMarket.NotLiquidatable.selector);
        cross.enlist(carol, t);
        cross.enlist(alice, t);
        vm.expectRevert(IGapguardMarket.AlreadyEnlisted.selector);
        cross.enlist(alice, t);
    }

    function test_enlist_lotCap() public {
        cross.setCaps(256, 1);
        _freezeWithBand();
        _reopen(9_000);
        cross.enlist(alice, t);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.LotCapReached.selector, 1));
        cross.enlist(bob, t);
    }

    function test_enlistMany_skipsIneligible() public {
        _freezeWithBand();
        _reopen(9_000);
        address[] memory us = new address[](5);
        us[0] = alice;
        us[1] = carol; // healthy
        us[2] = dave; // no position
        us[3] = alice; // already enlisted by then
        us[4] = bob;
        bytes32 id = cross.crossIdOf(CID, t);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, carol, 6);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, dave, 4);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, alice, 3);
        (uint256 n, uint256 skipped) = cross.enlistMany(us, t);
        assertEq(n, 2);
        assertEq(skipped, 3);
        assertEq(cross.lotCount(t, CID), 2);
    }

    function test_enlistMany_beforeReopen_skipsPriceNotReopened() public {
        _freezeWithBand();
        vm.warp(w.resumeAt + 5);
        address[] memory us = new address[](2);
        us[0] = alice;
        us[1] = bob;
        bytes32 id = cross.crossIdOf(CID, t);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, alice, 1);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, bob, 1);
        (uint256 n, uint256 skipped) = cross.enlistMany(us, t);
        assertEq(n, 0);
        assertEq(skipped, 2);
    }

    function test_enlistMany_noDebtAndLotCap() public {
        cross.setCaps(256, 1);
        _deposit(dave, tsla, 1e18); // collateral, no debt
        _freezeWithBand();
        _reopen(9_000);
        address[] memory us = new address[](3);
        us[0] = dave;
        us[1] = alice;
        us[2] = bob;
        bytes32 id = cross.crossIdOf(CID, t);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, dave, 5);
        vm.expectEmit(address(cross));
        emit IOpeningCross.EnlistSkipped(id, bob, 2);
        cross.enlistMany(us, t);
    }

    function test_enlistMany_batchBounds() public {
        _freezeWithBand();
        _reopen(9_000);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.BadBatch.selector, 33));
        cross.enlistMany(new address[](33), t);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.BadBatch.selector, 0));
        cross.enlistMany(new address[](0), t);
    }

    function test_onEnlist_onlyMarket() public {
        vm.expectRevert(IOpeningCross.NotMarket.selector);
        cross.onEnlist(alice, t, CID, 1, 1);
        vm.prank(address(market));
        vm.expectRevert(IOpeningCross.UnexpectedEnlist.selector);
        cross.onEnlist(alice, t, CID, 1, 1);
    }

    // ------------------------------------------------------------------ clearing, settlement, claims, dust

    function _bookAndLots() internal returns (uint256 first, uint256 last) {
        _freezeWithBand();
        first = _bid(bidder1, t, 20, 20_000e6);
        _bid(bidder2, t, 10, 15_000e6);
        last = _bid(bidder3, t, 0, 5_000e6);
        _reopen(9_000);
        cross.enlist(alice, t);
        cross.enlist(bob, t);
    }

    function test_clear_beforeClearAt_reverts_twice_reverts() public {
        _bookAndLots();
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.ClearTooEarly.selector, _clearAt()));
        cross.clear(t);
        vm.warp(_clearAt());
        cross.clear(t);
        vm.expectRevert(IOpeningCross.AlreadyCleared.selector);
        cross.clear(t);
    }

    function test_clear_noCross_reverts() public {
        vm.warp(w.freezeStart);
        vm.expectRevert(IOpeningCross.CrossNotOpen.selector);
        cross.clear(t);
    }

    function test_clear_recordsReserveAndOraclePrice() public {
        _bookAndLots();
        vm.warp(_clearAt());
        cross.clear(t);
        IOpeningCross.Cross memory c = _cx(t);
        uint256 p = P_TSLA * 9_000 / 10_000;
        assertEq(c.oraclePrice, p);
        assertEq(c.reserve, CM.reservePrice(c.floor, p, c.maxBonus));
        assertGe(c.result.price, c.reserve);
        assertTrue(c.result.mode >= CM.MODE_PRO_RATA && c.result.mode <= CM.MODE_UNDER);
    }

    function test_staleBandAtClear_stillClears() public {
        _bookAndLots();
        vm.warp(_clearAt());
        assertTrue(reg.isStale(t)); // the freeze band is ~2 days old
        cross.clear(t);
        assertEq(_cx(t).floor, CM.floorPrice(LO, pT.maxLiquidationBonus));
        assertGt(_cx(t).result.sold, 0);
    }

    function test_settleLots_idempotentBatches_andClaimOnce() public {
        (uint256 first, uint256 last) = _bookAndLots();
        vm.expectRevert(IOpeningCross.NotSettleable.selector);
        cross.settleLots(t, CID, 0, 10);
        vm.expectRevert(IOpeningCross.NotSettleable.selector);
        cross.claim(first);
        vm.warp(_clearAt());
        cross.clear(t);
        assertEq(cross.settleLots(t, CID, 1, 1), 1);
        assertEq(cross.settleLots(t, CID, 0, type(uint256).max), 1); // lot 1 skipped
        assertEq(cross.settleLots(t, CID, 0, 2), 0);
        assertEq(market.openLots(), 0);
        cross.claim(first);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.BadBidStatus.selector, uint8(3)));
        cross.claim(first);
        _claimAll(first, last);
        assertEq(_cx(t).unclaimedBids, 0);
    }

    function test_sweepDust_onlyWhenComplete() public {
        (uint256 first, uint256 last) = _bookAndLots();
        vm.warp(_clearAt());
        cross.clear(t);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.OutstandingClaims.selector, 3, 2));
        cross.sweepDust(t, CID);
        cross.settleLots(t, CID, 0, 2);
        _claimAll(first, last);
        IOpeningCross.Cross memory c = _cx(t);
        uint256 u = c.claimedSpent - c.paidToLots;
        uint256 q = c.supply - c.returnedToLots - c.claimedCollateral;
        assertEq(usdc.balanceOf(address(cross)), u);
        assertEq(tsla.balanceOf(address(cross)), q);
        cross.sweepDust(t, CID);
        assertEq(usdc.balanceOf(address(cross)), 0);
        assertEq(tsla.balanceOf(address(cross)), 0);
        assertEq(usdc.balanceOf(dustBin), u);
        assertEq(tsla.balanceOf(dustBin), q);
        vm.expectRevert(IOpeningCross.NotSettleable.selector);
        cross.sweepDust(t, CID);
    }

    function test_clear_afterCrossEndsAt_expired() public {
        (uint256 first, uint256 last) = _bookAndLots();
        uint256 seizedA = cross.lotAt(t, CID, 0).seized;
        uint256 collA = market.collateralOf(alice, t);
        vm.warp(w.crossEndsAt);
        vm.expectRevert(IOpeningCross.NoWindow.selector);
        cross.clear(t);
        assertEq(_cx(t).result.mode, CM.MODE_EXPIRED); // view
        cross.settleLots(t, CID, 0, 2);
        assertEq(market.collateralOf(alice, t), collA + seizedA);
        assertEq(market.pendingOf(alice), 0);
        _claimAll(first, last);
        assertEq(usdc.balanceOf(bidder1), 20_000e6);
        assertEq(usdc.balanceOf(bidder2), 15_000e6);
        assertEq(usdc.balanceOf(bidder3), 5_000e6);
        assertEq(tsla.balanceOf(address(cross)), 0);
        // the normal path is back
        usdc.mint(liquidator, 1_000_000e6);
        vm.startPrank(liquidator);
        usdc.approve(address(market), type(uint256).max);
        market.liquidate(alice, t, type(uint256).max);
        vm.stopPrank();
    }

    function test_notReopened_backdatedRound_sellsNothing() public {
        (uint256 first, uint256 last) = _bookAndLots(); // lots enlisted after a real reopen
        uint256 seizedA = cross.lotAt(t, CID, 0).seized;
        uint256 seizedB = cross.lotAt(t, CID, 1).seized;
        uint256 collA = market.collateralOf(alice, t);
        uint256 collB = market.collateralOf(bob, t);
        uint256 debtA = market.debtOf(alice);
        uint256 repayA = cross.lotAt(t, CID, 0).repay;
        vm.warp(_clearAt());
        feedTsla.pushAt(int256(P_TSLA * 9_000 / 10_000), w.resumeAt - 1); // backdated round
        cross.clear(t);
        IOpeningCross.Cross memory c = _cx(t);
        assertEq(c.result.mode, CM.MODE_NOT_REOPENED);
        assertEq(c.result.sold, 0);
        assertEq(c.oraclePrice, 0);
        cross.settleLots(t, CID, 0, 2);
        assertEq(market.collateralOf(alice, t), collA + seizedA);
        assertEq(market.collateralOf(bob, t), collB + seizedB);
        assertEq(market.debtOf(alice), debtA + repayA);
        _claimAll(first, last);
        assertEq(usdc.balanceOf(bidder1), 20_000e6);
        assertEq(usdc.balanceOf(bidder2), 15_000e6);
        assertEq(usdc.balanceOf(bidder3), 5_000e6);
        vm.warp(w.crossEndsAt);
        _priceTsla(P_TSLA * 9_000 / 10_000);
        usdc.mint(liquidator, 1_000_000e6);
        vm.startPrank(liquidator);
        usdc.approve(address(market), type(uint256).max);
        (uint256 repaid,,) = market.liquidate(alice, t, type(uint256).max);
        vm.stopPrank();
        assertGt(repaid, 0);
    }

    function test_noSupply_allRefunded() public {
        _freezeWithBand();
        uint256 id = _bid(bidder1, t, 3, 1_000e6);
        vm.warp(_clearAt());
        cross.clear(t);
        assertEq(_cx(t).result.mode, CM.MODE_NO_SUPPLY);
        cross.claim(id);
        assertEq(usdc.balanceOf(bidder1), 1_000e6);
    }

    // ------------------------------------------------------------------ reentrancy

    function test_reentrancy_tokenCallbackBlocked() public {
        HookUSDC h = new HookUSDC();
        OpeningCross x = new OpeningCross(
            IGapguardMarket(address(market)), IBandRegistry(address(reg)), IGapguardOracle(address(oracle)), IERC20(address(h)), dustBin
        );
        _freezeWithBand();
        h.mint(bidder1, 1_000e6);
        vm.startPrank(bidder1);
        h.approve(address(x), 1_000e6);
        uint256 id = x.bid(t, _priceFor(t, 0), 1_000e6);
        vm.stopPrank();
        h.arm(address(x), address(x), abi.encodeCall(OpeningCross.withdraw, (id)));
        vm.prank(bidder1);
        vm.expectRevert(ReentrancyGuard.ReentrancyGuardReentrantCall.selector);
        x.withdraw(id);
    }

    // ------------------------------------------------------------------ remaining paths (coverage pass)

    function test_bid_notAsset_reverts() public {
        vm.warp(w.freezeStart);
        _band(t, P_TSLA, LO, HI, FB, 0);
        address stranger = makeAddr("notAnAsset");
        usdc.mint(bidder1, 100e6);
        vm.startPrank(bidder1);
        usdc.approve(address(cross), type(uint256).max);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.NotAsset.selector, stranger));
        cross.bid(stranger, 1e8, 100e6);
        vm.stopPrank();
        // a registry asset the market has not listed
        MockStock unlisted = new MockStock("UNL", 18);
        reg.addAsset(address(unlisted));
        vm.prank(bidder1);
        vm.expectRevert(abi.encodeWithSelector(IOpeningCross.NotAsset.selector, address(unlisted)));
        cross.bid(address(unlisted), 1e8, 100e6);
    }

    /// A settle buffer as long as the window's cross would put clearAt at or before resumeAt: the cross refuses to open.
    function test_open_settleBufferTooLong_reverts() public {
        cross.setSettleBuffer(uint64(w.crossEndsAt - w.resumeAt));
        _freezeWithBand();
        uint256 p = _priceFor(t, 10);
        usdc.mint(bidder1, 100e6);
        vm.startPrank(bidder1);
        usdc.approve(address(cross), type(uint256).max);
        vm.expectRevert(IOpeningCross.BadParams.selector);
        cross.bid(t, p, 100e6);
        vm.stopPrank();
    }

    function test_setFeeRecipient_routesDust() public {
        address bin2 = makeAddr("dustBin2");
        cross.setFeeRecipient(bin2);
        assertEq(cross.feeRecipient(), bin2);
    }

    function test_settleLots_and_previewLot_beforeClear() public {
        vm.expectRevert(IOpeningCross.CrossNotOpen.selector);
        cross.settleLots(t, CID, 0, 1);
        _bookAndLots();
        (uint256 sold, uint256 proceeds, uint256 returned) = cross.previewLot(t, CID, 0);
        assertEq(sold + proceeds + returned, 0);
        vm.expectRevert(IOpeningCross.NotSettleable.selector);
        cross.settleLots(t, CID, 0, 1);
    }

    /// Several odd budgets on one pro-rata tick leave USDC and collateral rounding dust; sweepDust moves both, exactly,
    /// to the current feeRecipient.
    function test_sweepDust_nonZeroDust() public {
        _freezeWithBand();
        uint256 first = _bid(bidder1, t, 30, 30_000_000_007);
        _bid(bidder2, t, 30, 25_000_000_013);
        _bid(bidder3, t, 30, 17_000_000_019);
        uint256 last = _bid(dave, t, 30, 11_000_000_023);
        _reopen(9_000);
        cross.enlist(alice, t);
        cross.enlist(bob, t);
        vm.warp(_clearAt());
        cross.clear(t);
        assertEq(_cx(t).result.mode, CM.MODE_PRO_RATA);
        cross.settleLots(t, CID, 0, 2);
        _claimAll(first, last);
        IOpeningCross.Cross memory c = _cx(t);
        uint256 u = c.claimedSpent - c.paidToLots;
        uint256 q = c.supply - c.returnedToLots - c.claimedCollateral;
        assertGt(u, 0);
        assertGt(q, 0);
        assertLe(u, 4 + 1);
        assertLe(q, 4 + 1);
        address bin2 = makeAddr("dustBin2");
        cross.setFeeRecipient(bin2);
        cross.sweepDust(t, CID);
        assertEq(usdc.balanceOf(bin2), u);
        assertEq(tsla.balanceOf(bin2), q);
        assertEq(usdc.balanceOf(address(cross)), 0);
        assertEq(tsla.balanceOf(address(cross)), 0);
    }
}
