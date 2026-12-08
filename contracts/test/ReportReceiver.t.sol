// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {IERC165} from "@openzeppelin/contracts/utils/introspection/IERC165.sol";
import {IReceiver} from "../src/cre/IReceiver.sol";
import {ReportReceiver} from "../src/cre/ReportReceiver.sol";
import {MockReceiver} from "./mocks/MockReceiver.sol";
import {Reports} from "./utils/Reports.sol";

contract ReportReceiverTest is Test {
    uint64 constant SEL = Reports.RH_TESTNET_SELECTOR;
    uint64 constant T0 = 1_796_432_400; // 2026-12-05T01:00:00Z
    address forwarder = makeAddr("forwarder");
    address stranger = makeAddr("stranger");
    address wfOwner = makeAddr("workflowOwner");
    MockReceiver rx;

    function setUp() public {
        vm.warp(T0);
        rx = new MockReceiver(forwarder, SEL);
    }

    function _r(uint8 kind, uint64 scheduledAt, bytes memory p) internal pure returns (bytes memory) {
        return Reports.envelope(kind, SEL, scheduledAt, p);
    }

    function _send(bytes memory meta, bytes memory report) internal {
        vm.prank(forwarder);
        rx.onReport(meta, report);
    }

    // ---- defaults and happy path ----
    function test_defaults() public view {
        assertEq(rx.forwarder(), forwarder);
        assertEq(rx.expectedChainSelector(), SEL);
        assertEq(rx.maxFutureSkew(), 300);
        assertEq(rx.maxReportDelay(), 1800);
        assertEq(rx.expectedWorkflowOwner(), address(0));
        assertEq(rx.expectedWorkflowName(), bytes10(0));
    }

    function test_acceptsAndDispatches() public {
        bytes memory rep = _r(1, T0, hex"beef");
        vm.expectEmit(address(rx));
        emit ReportReceiver.ReportAccepted(1, T0, keccak256(rep));
        _send("", rep);
        assertEq(rx.handled(), 1);
        assertEq(rx.lastKind(), 1);
        assertEq(rx.lastPayload(), hex"beef");
        assertEq(rx.lastScheduledAt(1), T0);
        assertTrue(rx.seenReport(keccak256(rep)));
    }

    // ---- sender ----
    function test_rejectsWrongSender() public {
        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.InvalidSender.selector, stranger));
        rx.onReport("", _r(1, T0, ""));
    }

    // ---- envelope ----
    function test_rejectsWrongChainSelector() public {
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.WrongChainSelector.selector, uint64(16015286601757825753)));
        rx.onReport("", Reports.envelope(1, 16015286601757825753, T0, ""));
    }

    function test_futureBoundary() public {
        _send("", _r(1, T0 + 300, ""));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.ReportFromFuture.selector, T0 + 301));
        rx.onReport("", _r(2, T0 + 301, ""));
    }

    function test_tooOldBoundary() public {
        _send("", _r(1, T0 - 1800, ""));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.ReportTooOld.selector, T0 - 1801));
        rx.onReport("", _r(2, T0 - 1801, ""));
    }

    function test_rejectsKindZero() public {
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.UnknownKind.selector, uint8(0)));
        rx.onReport("", _r(0, T0, ""));
    }

    function test_rejectsShortReport() public {
        vm.prank(forwarder);
        vm.expectRevert(ReportReceiver.MalformedReport.selector);
        rx.onReport("", hex"0001");
        // four head words without the bytes length word is still too short
        bytes memory r = _r(1, T0, "");
        bytes memory cut = new bytes(159);
        for (uint256 i; i < 159; ++i) cut[i] = r[i];
        vm.prank(forwarder);
        vm.expectRevert(ReportReceiver.MalformedReport.selector);
        rx.onReport("", cut);
    }

    // ---- replay protection (plan A2) ----
    function test_sameBytesTwiceIsReplay() public {
        bytes memory rep = _r(1, T0, hex"01");
        _send("", rep);
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.ReplayedReport.selector, keccak256(rep)));
        rx.onReport("", rep);
    }

    function test_differentReportSameScheduledAtAccepted() public {
        _send("", _r(2, T0, hex"01"));
        _send("", _r(2, T0, hex"02"));
        assertEq(rx.handled(), 2);
    }

    function test_olderScheduledAtIsStale() public {
        _send("", _r(1, T0, hex"01"));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.StaleReport.selector, uint8(1), T0 - 1, T0));
        rx.onReport("", _r(1, T0 - 1, hex"02"));
    }

    function test_scheduledAtTrackedPerKind() public {
        _send("", _r(1, T0, hex"01"));
        _send("", _r(2, T0 - 60, hex"01")); // older than kind 1, but kind 2 has its own clock
        assertEq(rx.lastScheduledAt(1), T0);
        assertEq(rx.lastScheduledAt(2), T0 - 60);
    }

    // ---- metadata (off by default) ----
    function test_metadataOffByDefault() public {
        _send(hex"", _r(1, T0, ""));
        _send(hex"1234", _r(1, T0, hex"01"));
        assertEq(rx.handled(), 2);
    }

    function test_metadataOwnerCheck() public {
        rx.setWorkflowIdentity(wfOwner, bytes10(0));
        _send(Reports.metadata(bytes32(uint256(7)), bytes10("gapguard"), wfOwner, true), _r(1, T0, ""));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.WrongWorkflowOwner.selector, stranger));
        rx.onReport(Reports.metadata(bytes32(uint256(7)), bytes10("gapguard"), stranger, false), _r(1, T0, hex"01"));
    }

    function test_metadataNameCheck() public {
        rx.setWorkflowIdentity(wfOwner, bytes10("gapguard"));
        _send(Reports.metadata(0, bytes10("gapguard"), wfOwner, false), _r(1, T0, ""));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.WrongWorkflowName.selector, bytes10("other")));
        rx.onReport(Reports.metadata(0, bytes10("other"), wfOwner, false), _r(1, T0, hex"01"));
    }

    function test_metadata64BytesAccepted() public {
        rx.setWorkflowIdentity(wfOwner, bytes10("gapguard"));
        bytes memory m = Reports.metadata(bytes32(uint256(1)), bytes10("gapguard"), wfOwner, true);
        assertEq(m.length, 64);
        _send(m, _r(1, T0, ""));
        assertEq(rx.handled(), 1);
    }

    function test_metadataTooShort() public {
        rx.setWorkflowIdentity(wfOwner, bytes10(0));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.MetadataTooShort.selector, uint256(0)));
        rx.onReport("", _r(1, T0, ""));
    }

    function test_nameRequiresOwner() public {
        vm.expectRevert(ReportReceiver.NameRequiresOwner.selector);
        rx.setWorkflowIdentity(address(0), bytes10("gapguard"));
    }

    // ---- admin ----
    function test_settersOnlyOwner() public {
        vm.startPrank(stranger);
        bytes memory err = abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, stranger);
        vm.expectRevert(err);
        rx.setForwarder(stranger);
        vm.expectRevert(err);
        rx.setExpectedChainSelector(1);
        vm.expectRevert(err);
        rx.setTiming(1, 1);
        vm.expectRevert(err);
        rx.setWorkflowIdentity(stranger, bytes10(0));
        vm.stopPrank();
    }

    function test_setForwarderMovesTrust() public {
        address f2 = makeAddr("keystone");
        vm.expectEmit(address(rx));
        emit ReportReceiver.ForwarderSet(f2);
        rx.setForwarder(f2);
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.InvalidSender.selector, forwarder));
        rx.onReport("", _r(1, T0, ""));
        vm.prank(f2);
        rx.onReport("", _r(1, T0, ""));
        vm.expectRevert(ReportReceiver.ZeroAddress.selector);
        rx.setForwarder(address(0));
    }

    function test_setTimingApplies() public {
        rx.setTiming(10, 20);
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.ReportFromFuture.selector, T0 + 11));
        rx.onReport("", _r(1, T0 + 11, ""));
        vm.prank(forwarder);
        vm.expectRevert(abi.encodeWithSelector(ReportReceiver.ReportTooOld.selector, T0 - 21));
        rx.onReport("", _r(1, T0 - 21, ""));
    }

    function test_supportsInterface() public view {
        assertTrue(rx.supportsInterface(type(IReceiver).interfaceId));
        assertTrue(rx.supportsInterface(type(IERC165).interfaceId));
        assertFalse(rx.supportsInterface(0xffffffff));
    }

    function test_constructorRejectsZeroForwarder() public {
        vm.expectRevert(ReportReceiver.ZeroAddress.selector);
        new MockReceiver(address(0), SEL);
    }
}
