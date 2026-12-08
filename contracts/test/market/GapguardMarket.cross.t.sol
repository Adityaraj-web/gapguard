// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";
import {Phase, Window} from "../../src/lib/Types.sol";
import {MarketFixture} from "./utils/MarketFixture.sol";
import {MockCrossVenue} from "./utils/MockCrossVenue.sol";
import {Schedule} from "../utils/Schedule.sol";

/// The cross hooks (F05 L4, Q4, Q5, owner amendment on venue replacement): enlistToCross moves the full seized amount
/// (fee included) to the venue and marks the repay as pending; settleFromCross pays pending first, credits surplus,
/// returns collateral and puts unpaid pending back as debt.
contract GapguardMarketCrossTest is MarketFixture {
    MockCrossVenue venue;
    address buyer = makeAddr("buyer");
    uint256 debt0;

    function setUp() public override {
        super.setUp();
        venue = new MockCrossVenue(IGapguardMarket(address(market)), usdc);
        market.setCrossVenue(address(venue));
        _deposit(alice, tsla, 10e18);
        debt0 = _maxDebt(10e18, P_TSLA, 6500);
        _borrow(alice, debt0);
    }

    function _resumeAndDrop() internal {
        vm.warp(w.resumeAt);
        _priceTsla(P_TSLA * 95 / 100);
    }

    /// The library's result at liquidationPrice with maxRepay = max (what enlistToCross must store).
    function _expect() internal view returns (LM.Amounts memory a) {
        LM.MarketCollateral[] memory c = new LM.MarketCollateral[](2);
        c[0] = LM.MarketCollateral(
            market.collateralOf(alice, address(tsla)),
            oracle.liquidationPrice(address(tsla)),
            18,
            pT.collateralFactor,
            pT.maxLiquidationBonus,
            pT.liquidationFee
        );
        (a,) = LM.marketLiquidation(c, 0, market.debtOf(alice), 1e8, 6, type(uint256).max, _cfg());
    }

    // ------------------------------------------------------------------ enlist

    function test_enlist_onlyVenue_onlyResuming() public {
        vm.expectRevert(IGapguardMarket.NotCrossVenue.selector);
        market.enlistToCross(alice, address(tsla));
        _priceTsla(P_TSLA * 95 / 100);
        vm.expectRevert(IGapguardMarket.NotResuming.selector); // OPEN
        venue.enlist(alice, address(tsla));
        vm.warp(w.freezeStart);
        vm.expectRevert(IGapguardMarket.NotResuming.selector); // FROZEN
        venue.enlist(alice, address(tsla));
        vm.warp(w.crossEndsAt);
        vm.expectRevert(IGapguardMarket.NotResuming.selector); // OPEN again
        venue.enlist(alice, address(tsla));
        vm.warp(w.resumeAt);
        venue.enlist(alice, address(tsla));
    }

    function test_enlist_healthyReverts() public {
        vm.warp(w.resumeAt);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.NotLiquidatable.selector, uint256(1e18)));
        venue.enlist(alice, address(tsla));
    }

    function test_enlist_movesSeized_marksPending_callsHook() public {
        _resumeAndDrop();
        assertEq(uint8(oracle.phase()), uint8(Phase.RESUMING));
        LM.Amounts memory a = _expect();
        vm.expectEmit(address(market));
        emit IGapguardMarket.Enlisted(
            alice, address(tsla), CID, a.repay, a.seized, a.protocolFee, market.healthFactor(alice)
        );
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        assertEq(lot.venue, address(venue));
        assertEq(lot.closureId, CID);
        assertEq(lot.repay, a.repay);
        assertEq(lot.seized, a.seized); // fee included (Q4)
        assertEq(lot.protocolFee, a.protocolFee);
        assertGt(lot.protocolFee, 0);
        IGapguardMarket.Lot memory stored = market.lotOf(alice, address(tsla));
        assertEq(stored.seized, a.seized);
        assertEq(tsla.balanceOf(address(venue)), a.seized);
        assertEq(tsla.balanceOf(feeRecipient), 0); // no fee charged in the cross path (Q4)
        assertEq(market.collateralOf(alice, address(tsla)), 10e18 - a.seized);
        assertEq(market.debtOf(alice), debt0 - a.repay);
        assertEq(market.pendingOf(alice), a.repay);
        assertEq(market.totalPending(), a.repay);
        assertEq(market.openLots(), 1);
        assertEq(venue.callCount(), 1);
        (address u, address as_, uint64 cid, uint256 r, uint256 s) = venue.calls(0);
        assertEq(u, alice);
        assertEq(as_, address(tsla));
        assertEq(cid, CID);
        assertEq(r, a.repay);
        assertEq(s, a.seized);
        assertEq(market.borrowers().length, 1);
    }

    function test_enlist_twiceReverts() public {
        _resumeAndDrop();
        venue.enlist(alice, address(tsla));
        _priceTsla(P_TSLA / 2);
        vm.expectRevert(IGapguardMarket.AlreadyEnlisted.selector);
        venue.enlist(alice, address(tsla));
    }

    function test_enlist_reentrancyBlocked() public {
        _resumeAndDrop();
        venue.setReenter(true);
        vm.expectRevert(ReentrancyGuard.ReentrancyGuardReentrantCall.selector);
        venue.enlist(alice, address(tsla));
    }

    function test_pending_countsInRiskHf_notInLiquidationHf() public {
        _resumeAndDrop();
        _band(address(tsla), P_TSLA, LO, HI, FB, 0); // a fresh band, so TSLA is not PAUSED and the risk HF is > 0
        uint256 riskBefore = market.riskHealthFactor(alice);
        venue.enlist(alice, address(tsla));
        // liquidation HF: normal debt and the collateral left in the market (Q5)
        assertGt(market.healthFactor(alice), 1e18);
        // risk HF: pending still counts as debt while the collateral is at the venue
        assertLt(market.riskHealthFactor(alice), riskBefore);
        vm.prank(alice);
        vm.expectRevert();
        market.borrow(1e6);
    }

    // ------------------------------------------------------------------ settle

    function test_settle_fullFill_surplus() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        uint256 proceeds = lot.repay + 50e6;
        vm.expectEmit(address(market));
        emit IGapguardMarket.Settled(alice, address(tsla), CID, proceeds, 0, lot.repay, 0, 50e6);
        venue.settle(alice, address(tsla), proceeds, 0, buyer);
        assertEq(market.pendingOf(alice), 0);
        assertEq(market.totalPending(), 0);
        assertEq(market.surplusOf(alice), 50e6);
        assertEq(market.totalSurplus(), 50e6);
        assertEq(market.debtOf(alice), debt0 - lot.repay);
        assertEq(market.openLots(), 0);
        assertEq(market.lotOf(alice, address(tsla)).closureId, 0);
        assertEq(tsla.balanceOf(buyer), lot.seized);
    }

    function test_settle_partialFill_unpaidBackToDebt() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        uint256 proceeds = lot.repay / 2;
        uint256 back = lot.seized / 3;
        venue.settle(alice, address(tsla), proceeds, back, buyer);
        assertEq(market.debtOf(alice), debt0 - lot.repay + (lot.repay - proceeds));
        assertEq(market.pendingOf(alice), 0);
        assertEq(market.surplusOf(alice), 0);
        assertEq(market.collateralOf(alice, address(tsla)), 10e18 - lot.seized + back);
        assertEq(market.totalCollateral(address(tsla)), 10e18 - lot.seized + back);
    }

    function test_settle_zeroFill_collateralBack() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        venue.settle(alice, address(tsla), 0, lot.seized, buyer);
        assertEq(market.debtOf(alice), debt0);
        assertEq(market.collateralOf(alice, address(tsla)), 10e18);
        assertEq(tsla.balanceOf(address(venue)), 0);
        assertEq(market.badDebt(), 0);
    }

    function test_settle_badDebtWhenNoCollateral() public {
        vm.warp(w.resumeAt);
        _priceTsla(P_TSLA / 10); // cap: the whole collateral is enlisted
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        assertEq(lot.seized, 10e18);
        assertEq(market.collateralOf(alice, address(tsla)), 0);
        // bad debt waits while the lot is open (Deviation: a lot may return collateral)
        assertEq(market.badDebt(), 0);
        assertGt(market.debtOf(alice), 0);
        uint256 proceeds = lot.repay / 4;
        uint256 expectBad = debt0 - proceeds;
        vm.expectEmit(address(market));
        emit IGapguardMarket.BadDebtRecorded(alice, expectBad);
        venue.settle(alice, address(tsla), proceeds, 0, buyer);
        assertEq(market.badDebt(), expectBad);
        assertEq(market.debtOf(alice), 0);
        assertEq(market.borrowers().length, 0);
    }

    function test_settle_checks() public {
        vm.expectRevert(IGapguardMarket.NotCrossVenue.selector);
        market.settleFromCross(alice, address(tsla), 0, 0);
        vm.expectRevert(IGapguardMarket.NoLot.selector);
        venue.settleRaw(alice, address(tsla), 0, 0);
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        vm.expectRevert(IGapguardMarket.BadSettlement.selector);
        venue.settleRaw(alice, address(tsla), 0, lot.seized + 1);
    }

    function test_settle_lateInAnyPhase() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        vm.warp(w.crossEndsAt + 3 days);
        assertEq(uint8(oracle.phase()), uint8(Phase.OPEN));
        venue.settle(alice, address(tsla), lot.repay, 0, buyer);
        assertEq(market.pendingOf(alice), 0);
    }

    function test_reenlist_inLaterClosure() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        venue.settle(alice, address(tsla), 0, lot.seized, buyer); // zero fill: everything back
        Window memory next = Schedule.load()[1];
        vm.warp(next.resumeAt);
        feedTsla.push(int256(P_TSLA * 95 / 100)); // fresh round at the new time
        IGapguardMarket.Lot memory lot2 = venue.enlist(alice, address(tsla));
        assertEq(lot2.closureId, next.closureId);
        assertGt(lot2.closureId, CID);
    }

    function test_withdrawSurplus() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        venue.settle(alice, address(tsla), lot.repay + 70e6, 0, buyer);
        uint256 liq = market.availableLiquidity();
        assertEq(liq, usdc.balanceOf(address(market)) - 70e6); // surplus is not lendable
        vm.prank(bob);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.withdrawSurplus();
        uint256 before = usdc.balanceOf(alice);
        vm.prank(alice);
        assertEq(market.withdrawSurplus(), 70e6);
        assertEq(usdc.balanceOf(alice) - before, 70e6);
        assertEq(market.surplusOf(alice), 0);
        assertEq(market.totalSurplus(), 0);
    }

    // ------------------------------------------------------------------ venue replacement (owner amendment)

    function test_setCrossVenue_replaceWithNoOpenLots() public {
        MockCrossVenue v2 = new MockCrossVenue(IGapguardMarket(address(market)), usdc);
        market.setCrossVenue(address(v2));
        assertEq(market.crossVenue(), address(v2));
        _resumeAndDrop();
        vm.expectRevert(IGapguardMarket.NotCrossVenue.selector);
        venue.enlist(alice, address(tsla)); // the old venue lost access
        v2.enlist(alice, address(tsla));
    }

    function test_setCrossVenue_openLotReverts_thenWorksAfterSettle() public {
        _resumeAndDrop();
        IGapguardMarket.Lot memory lot = venue.enlist(alice, address(tsla));
        MockCrossVenue v2 = new MockCrossVenue(IGapguardMarket(address(market)), usdc);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.VenueHasOpenLots.selector, uint256(1)));
        market.setCrossVenue(address(v2));
        venue.settle(alice, address(tsla), lot.repay, 0, buyer);
        market.setCrossVenue(address(v2));
        assertEq(market.crossVenue(), address(v2));
    }
}
