// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ReportReceiver} from "../../src/cre/ReportReceiver.sol";
import {CrossKeeper} from "../../src/cross/CrossKeeper.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {Reports} from "../utils/Reports.sol";
import {CrossFixture} from "./utils/CrossFixture.sol";

/// CrossKeeper (F06 X2): F04 envelope checks and replay protection, kind 2 ENLIST, kind 3 CLEAR.
contract CrossKeeperTest is CrossFixture {
    CrossKeeper keeper;
    address t;

    function setUp() public override {
        super.setUp();
        keeper = new CrossKeeper(forwarder, SEL, IOpeningCross(address(cross)));
        t = address(tsla);
        _position(alice, tsla, 100e18, 9_900);
        _position(bob, tsla, 50e18, 9_900);
        _position(carol, tsla, 10e18, 5_000);
    }

    function _users() internal view returns (address[] memory us) {
        us = new address[](3);
        us[0] = alice;
        us[1] = carol;
        us[2] = bob;
    }

    function _enlistReport(address[] memory us) internal view returns (bytes memory) {
        return Reports.envelope(2, SEL, uint64(block.timestamp), abi.encode(t, us));
    }

    function _clearReport() internal view returns (bytes memory) {
        return Reports.envelope(3, SEL, uint64(block.timestamp), abi.encode(t, CID));
    }

    function _send(bytes memory rep) internal {
        vm.prank(forwarder);
        keeper.onReport("", rep);
    }

    function _sendRevert(bytes memory rep, bytes memory err) internal {
        vm.prank(forwarder);
        vm.expectRevert(err);
        keeper.onReport("", rep);
    }

    function _book() internal {
        _freezeWithBand();
        _bid(bidder1, t, 20, 20_000e6);
        _bid(bidder2, t, 5, 15_000e6);
    }

    // ------------------------------------------------------------------ envelope

    function test_envelope_checks() public {
        _book();
        _reopen(9_000);
        bytes memory rep = _enlistReport(_users());
        vm.prank(bidder1);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.InvalidSender.selector, bidder1));
        keeper.onReport("", rep);
        _sendRevert(
            Reports.envelope(2, SEL + 1, uint64(block.timestamp), abi.encode(t, _users())),
            abi.encodeWithSelector(ReportReceiver.WrongChainSelector.selector, SEL + 1)
        );
        uint64 future = uint64(block.timestamp) + 301;
        _sendRevert(
            Reports.envelope(2, SEL, future, abi.encode(t, _users())),
            abi.encodeWithSelector(ReportReceiver.ReportFromFuture.selector, future)
        );
        uint64 old = uint64(block.timestamp) - 1801;
        _sendRevert(
            Reports.envelope(2, SEL, old, abi.encode(t, _users())),
            abi.encodeWithSelector(ReportReceiver.ReportTooOld.selector, old)
        );
        _sendRevert(Reports.envelope(1, SEL, uint64(block.timestamp), ""), abi.encodeWithSelector(CrossKeeper.UnsupportedKind.selector, 1));
        _sendRevert(Reports.envelope(4, SEL, uint64(block.timestamp), ""), abi.encodeWithSelector(CrossKeeper.UnsupportedKind.selector, 4));
        _send(rep);
        _sendRevert(rep, abi.encodeWithSelector(ReportReceiver.ReplayedReport.selector, keccak256(rep)));
        uint64 last = uint64(block.timestamp);
        vm.warp(block.timestamp + 10);
        _sendRevert(
            Reports.envelope(2, SEL, last - 1, abi.encode(t, _users())),
            abi.encodeWithSelector(ReportReceiver.StaleReport.selector, 2, last - 1, last)
        );
    }

    function test_constructor_and_setter() public {
        vm.expectRevert(ReportReceiver.ZeroAddress.selector);
        new CrossKeeper(forwarder, SEL, IOpeningCross(address(0)));
        vm.prank(bidder1);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, bidder1));
        keeper.setSettleGasReserve(1);
        keeper.setSettleGasReserve(1);
        assertEq(keeper.settleGasReserve(), 1);
    }

    // ------------------------------------------------------------------ kind 2

    function test_enlist_skipsIneligible() public {
        _book();
        _reopen(9_000);
        vm.expectEmit(address(keeper));
        emit CrossKeeper.KeeperEnlist(t, 2, 1);
        _send(_enlistReport(_users()));
        assertEq(cross.lotCount(t, CID), 2);
        assertEq(market.lotOf(alice, t).venue, address(cross));
        assertEq(market.lotOf(carol, t).venue, address(0));
    }

    function test_enlist_beforeReopen_skipsAll() public {
        _book();
        vm.warp(w.resumeAt + 5);
        vm.expectEmit(address(keeper));
        emit CrossKeeper.KeeperEnlist(t, 0, 3);
        _send(_enlistReport(_users()));
        assertEq(cross.lotCount(t, CID), 0);
    }

    function test_enlist_batchBounds() public {
        _book();
        _reopen(9_000);
        _sendRevert(_enlistReport(new address[](0)), abi.encodeWithSelector(CrossKeeper.BadBatchSize.selector, 0));
        _sendRevert(_enlistReport(new address[](33)), abi.encodeWithSelector(CrossKeeper.BadBatchSize.selector, 33));
    }

    // ------------------------------------------------------------------ kind 3

    function test_clear_clearsAndSettles() public {
        _book();
        _reopen(9_000);
        _send(_enlistReport(_users()));
        vm.warp(_clearAt());
        _send(_clearReport());
        IOpeningCross.Cross memory c = _cx(t);
        assertTrue(c.result.mode >= CM.MODE_PRO_RATA && c.result.mode <= CM.MODE_UNDER);
        assertEq(c.unsettledLots, 0);
        assertEq(market.openLots(), 0);
        // a second CLEAR report finds nothing to clear or settle and does not revert
        vm.warp(block.timestamp + 1);
        vm.expectEmit(address(keeper));
        emit CrossKeeper.KeeperClear(t, CID, false, 0, 0);
        _send(_clearReport());
    }

    function test_clear_alreadyClearedByAnyone_settles() public {
        _book();
        _reopen(9_000);
        _send(_enlistReport(_users()));
        vm.warp(_clearAt());
        cross.clear(t);
        vm.expectEmit(address(keeper));
        emit CrossKeeper.KeeperClear(t, CID, false, 2, 0);
        _send(_clearReport());
    }

    function test_clear_gasBudgetLeavesRest_nextReportFinishes() public {
        _book();
        _reopen(9_000);
        _send(_enlistReport(_users()));
        vm.warp(_clearAt());
        keeper.setSettleGasReserve(type(uint256).max); // no gas left for settlement
        _send(_clearReport());
        assertEq(_cx(t).unsettledLots, 2);
        keeper.setSettleGasReserve(300_000);
        vm.warp(block.timestamp + 1);
        _send(_clearReport());
        assertEq(_cx(t).unsettledLots, 0);
    }

    function test_clear_afterCrossEndsAt_expiresAndSettles() public {
        _book();
        _reopen(9_000);
        _send(_enlistReport(_users()));
        vm.warp(w.crossEndsAt);
        _send(_clearReport());
        assertEq(_cx(t).result.mode, CM.MODE_EXPIRED);
        assertEq(market.openLots(), 0);
    }

    function test_clear_noCross_reverts() public {
        vm.warp(w.freezeStart);
        _sendRevert(_clearReport(), abi.encodeWithSelector(CrossKeeper.NoCross.selector, t, CID));
    }
}
