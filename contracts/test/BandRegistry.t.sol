// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {BandRegistry} from "../src/BandRegistry.sol";
import {ReportReceiver} from "../src/cre/ReportReceiver.sol";
import {Band, BandUpdate, Phase, Window} from "../src/lib/Types.sol";
import {Reports} from "./utils/Reports.sol";
import {Schedule} from "./utils/Schedule.sol";

contract BandRegistryTest is Test {
    uint64 constant SEL = Reports.RH_TESTNET_SELECTOR;
    // RH testnet faucet tokens (docs/CONTEXT.md, F01 S7)
    address constant TSLA = 0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E;
    address constant AMZN = 0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02;

    address forwarder = makeAddr("forwarder");
    address stranger = makeAddr("stranger");
    BandRegistry reg;
    Window[] sched; // from py/schedule/closures_upcoming.json
    uint64 sentAt; // last scheduledAt used by _deliver

    function setUp() public {
        vm.warp(1_796_000_000); // 2026-11-30, before the first scheduled freeze
        reg = new BandRegistry(forwarder, SEL);
        Window[] memory ws = Schedule.load();
        for (uint256 i; i < ws.length; ++i) sched.push(ws[i]);
        _loadSchedule(reg, ws);
        reg.addAsset(TSLA);
        reg.addAsset(AMZN);
    }

    // ------------------------------------------------------------------ helpers

    function _loadSchedule(BandRegistry r, Window[] memory ws) internal {
        for (uint256 s; s < ws.length; s += 16) {
            uint256 n = ws.length - s < 16 ? ws.length - s : 16;
            Window[] memory b = new Window[](n);
            for (uint256 i; i < n; ++i) b[i] = ws[s + i];
            r.addWindows(b);
        }
    }

    function _w(uint64 id) internal view returns (Window memory w) {
        (w,) = Schedule.find(sched, id);
    }

    function _u(address a, uint64 id) internal pure returns (BandUpdate memory) {
        return BandUpdate(a, id, 40_588_400_000, 37_448_630_613, 42_446_902_477, 34_928_941_043, 0, 0, false);
    }

    function _deliver(BandUpdate[] memory us) internal {
        sentAt = uint64(block.timestamp);
        vm.prank(forwarder);
        reg.onReport("", Reports.band(SEL, sentAt, us));
    }

    function _expectDeliverRevert(BandUpdate[] memory us, bytes memory err) internal {
        vm.prank(forwarder);
        vm.expectRevert(err);
        reg.onReport("", Reports.band(SEL, uint64(block.timestamp), us));
    }

    function _one(BandUpdate memory u) internal pure returns (BandUpdate[] memory) {
        return Reports.one(u);
    }

    // ------------------------------------------------------------------ schedule from F02

    function test_scheduleDecodesExactly() public view {
        Window memory w = _w(20261211);
        assertEq(w.closureId, 20261211);
        assertEq(w.freezeStart, 1_797_037_200); // 2026-12-12T01:00:00Z
        assertEq(w.resumeAt, 1_797_210_000); // 2026-12-14T01:00:00Z
        assertEq(w.crossEndsAt, 1_797_213_600); // 2026-12-14T02:00:00Z
    }

    function test_scheduleLoadedInBatches() public view {
        assertEq(reg.windowCount(), sched.length);
        assertEq(sched.length, 58);
        Window memory first = reg.windowAtIndex(0);
        assertEq(first.closureId, 20261204);
        Window memory last = reg.windowAtIndex(sched.length - 1);
        assertEq(last.closureId, sched[sched.length - 1].closureId);
    }

    // ------------------------------------------------------------------ phase boundaries (boundary second)

    function _phaseAt(uint64 t) internal returns (Phase) {
        vm.warp(t);
        assertEq(uint8(reg.phaseAt(t)), uint8(reg.phase()));
        return reg.phase();
    }

    function test_phaseBoundariesOverSeveralWindows() public {
        uint64[3] memory ids = [uint64(20261204), 20261211, 20261224]; // incl. the Christmas LONG closure
        for (uint256 k; k < 3; ++k) {
            Window memory w = _w(ids[k]);
            assertEq(uint8(_phaseAt(w.freezeStart - 1)), uint8(Phase.OPEN));
            assertEq(uint8(_phaseAt(w.freezeStart)), uint8(Phase.FROZEN));
            assertEq(uint8(_phaseAt(w.resumeAt - 1)), uint8(Phase.FROZEN));
            assertEq(uint8(_phaseAt(w.resumeAt)), uint8(Phase.RESUMING));
            assertEq(uint8(_phaseAt(w.crossEndsAt - 1)), uint8(Phase.RESUMING));
            assertEq(uint8(_phaseAt(w.crossEndsAt)), uint8(Phase.OPEN));
            (bool found, Window memory cw) = (false, w);
            vm.warp(w.freezeStart);
            (found, cw) = reg.currentWindow();
            assertTrue(found);
            assertEq(cw.closureId, ids[k]);
        }
    }

    function test_phaseOutsideSchedule() public view {
        assertEq(uint8(reg.phaseAt(0)), uint8(Phase.OPEN));
        assertEq(uint8(reg.phaseAt(sched[0].freezeStart - 1)), uint8(Phase.OPEN));
        assertEq(uint8(reg.phaseAt(sched[sched.length - 1].crossEndsAt)), uint8(Phase.OPEN));
        assertEq(uint8(reg.phaseAt(type(uint64).max)), uint8(Phase.OPEN));
    }

    function test_phaseEmptySchedule() public {
        BandRegistry r = new BandRegistry(forwarder, SEL);
        assertEq(uint8(r.phase()), uint8(Phase.OPEN));
        (bool found,) = r.windowAt(uint64(block.timestamp));
        assertFalse(found);
        (found,) = r.currentWindow();
        assertFalse(found);
        (found,) = r.nextWindowAfter(0);
        assertFalse(found);
    }

    function test_adjacentWindows() public {
        BandRegistry r = new BandRegistry(forwarder, SEL);
        Window[] memory ws = new Window[](2);
        ws[0] = Window(1, 1000, 2000, 3000);
        ws[1] = Window(2, 3000, 4000, 5000); // starts exactly when the first cross ends
        r.addWindows(ws);
        assertEq(uint8(r.phaseAt(2999)), uint8(Phase.RESUMING));
        assertEq(uint8(r.phaseAt(3000)), uint8(Phase.FROZEN));
        (bool found, uint256 i) = r.windowAt(3000);
        assertTrue(found);
        assertEq(i, 1);
        assertEq(uint8(r.phaseAt(5000)), uint8(Phase.OPEN));
    }

    function test_nextWindowAfter() public view {
        (bool f, uint256 i) = reg.nextWindowAfter(sched[0].freezeStart - 1);
        assertTrue(f);
        assertEq(i, 0);
        (f, i) = reg.nextWindowAfter(sched[0].freezeStart);
        assertTrue(f);
        assertEq(i, 1);
        (f,) = reg.nextWindowAfter(sched[sched.length - 1].freezeStart);
        assertFalse(f);
    }

    // ------------------------------------------------------------------ window invariants and immutability

    function _addOne(BandRegistry r, Window memory w) internal {
        Window[] memory ws = new Window[](1);
        ws[0] = w;
        r.addWindows(ws);
    }

    function test_brokenWindowInvariants() public {
        BandRegistry r = new BandRegistry(forwarder, SEL);
        Window[4] memory bad = [
            Window(1, 2000, 2000, 3000), // freezeStart == resumeAt
            Window(1, 1000, 3000, 3000), // resumeAt == crossEndsAt
            Window(1, 3000, 2000, 4000), // freezeStart > resumeAt
            Window(0, 1000, 2000, 3000) // closureId 0
        ];
        for (uint256 k; k < 4; ++k) {
            vm.expectRevert(abi.encodeWithSelector(BandRegistry.BadWindow.selector, bad[k].closureId));
            this.addOneExternal(r, bad[k]);
        }
        _addOne(r, Window(10, 1000, 2000, 3000));
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowOrder.selector, uint64(11)));
        _addOne(r, Window(11, 2999, 3500, 4000)); // overlaps
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowOrder.selector, uint64(10)));
        _addOne(r, Window(10, 3000, 3500, 4000)); // closureId not increasing
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowOrder.selector, uint64(9)));
        _addOne(r, Window(9, 5000, 6000, 7000));
    }

    function addOneExternal(BandRegistry r, Window memory w) external {
        Window[] memory ws = new Window[](1);
        ws[0] = w;
        r.addWindows(ws);
    }

    function test_windowBatchSize() public {
        BandRegistry r = new BandRegistry(forwarder, SEL);
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.BadBatchSize.selector, uint256(0)));
        r.addWindows(new Window[](0));
        Window[] memory ws = new Window[](17);
        for (uint64 i; i < 17; ++i) ws[i] = Window(i + 1, 1000 * (i + 1), 1000 * (i + 1) + 100, 1000 * (i + 1) + 200);
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.BadBatchSize.selector, uint256(17)));
        r.addWindows(ws);
    }

    function test_replaceFutureWindowUntilFreezeStart() public {
        Window memory w = _w(20261211);
        (, uint256 i) = Schedule.find(sched, 20261211);
        Window memory moved = Window(20261211, w.freezeStart + 60, w.resumeAt, w.crossEndsAt);
        vm.warp(w.freezeStart - 1);
        reg.replaceWindow(i, moved);
        assertEq(reg.windowAtIndex(i).freezeStart, w.freezeStart + 60);
        vm.warp(w.freezeStart + 60);
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowLocked.selector, uint64(20261211)));
        reg.replaceWindow(i, w);
    }

    function test_replaceRejectsPastStartAndBadOrder() public {
        (, uint256 i) = Schedule.find(sched, 20261218);
        Window memory w = _w(20261218);
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowLocked.selector, uint64(20261218)));
        reg.replaceWindow(i, Window(20261218, uint64(block.timestamp), w.resumeAt, w.crossEndsAt));
        Window memory prev = _w(20261211);
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowOrder.selector, uint64(20261218)));
        reg.replaceWindow(i, Window(20261218, prev.crossEndsAt - 1, w.resumeAt, w.crossEndsAt));
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowOrder.selector, uint64(20261211)));
        reg.replaceWindow(i, Window(20261211, w.freezeStart, w.resumeAt, w.crossEndsAt));
    }

    function test_truncateFutureWindowsOnly() public {
        uint256 n = reg.windowCount();
        vm.warp(sched[n - 2].freezeStart - 1);
        reg.truncateWindows(n - 2);
        assertEq(reg.windowCount(), n - 2);
        vm.warp(sched[n - 3].freezeStart);
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.WindowLocked.selector, sched[n - 3].closureId));
        reg.truncateWindows(n - 3);
    }

    function test_adminOnlyOwner() public {
        vm.startPrank(stranger);
        bytes memory err = abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, stranger);
        vm.expectRevert(err);
        reg.addAsset(stranger);
        vm.expectRevert(err);
        reg.addWindows(new Window[](1));
        vm.expectRevert(err);
        reg.replaceWindow(0, sched[0]);
        vm.expectRevert(err);
        reg.truncateWindows(0);
        vm.expectRevert(err);
        reg.setMaxBandAge(1);
        vm.stopPrank();
    }

    function test_addAssetChecks() public {
        vm.expectRevert(ReportReceiver.ZeroAddress.selector);
        reg.addAsset(address(0));
        vm.expectRevert(abi.encodeWithSelector(BandRegistry.AssetExists.selector, TSLA));
        reg.addAsset(TSLA);
        assertTrue(reg.isAsset(TSLA));
        assertFalse(reg.isAsset(stranger));
    }

    // ------------------------------------------------------------------ bands

    function test_bandForNextWindowBeforeFreeze() public {
        Window memory w = _w(20261204);
        vm.warp(w.freezeStart - 3600);
        _deliver(_one(_u(TSLA, 20261204)));
        Band memory b = reg.bandFor(TSLA, 20261204);
        assertEq(b.lo, 37_448_630_613);
        assertEq(b.updatedAt, block.timestamp);
        (bool exists,,) = reg.bandOf(TSLA); // OPEN: no current window yet
        assertFalse(exists);
        vm.warp(w.freezeStart);
        uint64 cid;
        (exists, cid,) = reg.bandOf(TSLA);
        assertTrue(exists);
        assertEq(cid, 20261204);
    }

    function test_bandForCurrentAndNextDuringWindow() public {
        vm.warp(_w(20261204).freezeStart + 100);
        BandUpdate[] memory us = new BandUpdate[](2);
        us[0] = _u(TSLA, 20261204);
        us[1] = _u(AMZN, 20261211);
        _deliver(us);
        assertEq(reg.bandFor(AMZN, 20261211).updatedAt, block.timestamp);
    }

    function test_bandForPastWindowReverts() public {
        vm.warp(_w(20261204).crossEndsAt);
        _expectDeliverRevert(_one(_u(TSLA, 20261204)), abi.encodeWithSelector(BandRegistry.PastWindow.selector, uint64(20261204)));
    }

    function test_bandForUnscheduledReverts() public {
        _expectDeliverRevert(_one(_u(TSLA, 20261205)), abi.encodeWithSelector(BandRegistry.UnscheduledWindow.selector, uint64(20261205)));
    }

    function test_bandForWindowAfterNextReverts() public {
        _expectDeliverRevert(
            _one(_u(TSLA, 20261211)), abi.encodeWithSelector(BandRegistry.NotCurrentOrNext.selector, uint64(20261211))
        );
    }

    function test_bandForUnknownAssetReverts() public {
        _expectDeliverRevert(_one(_u(stranger, 20261204)), abi.encodeWithSelector(BandRegistry.UnknownAsset.selector, stranger));
    }

    function test_brokenBandInvariants() public {
        BandUpdate memory u = _u(TSLA, 20261204);
        BandUpdate[6] memory bad;
        bad[0] = u;
        bad[0].hi = u.lo; // lo == hi
        bad[1] = _u(TSLA, 20261204);
        bad[1].lo = 0;
        bad[2] = _u(TSLA, 20261204);
        bad[2].fallbackLo = 0;
        bad[3] = _u(TSLA, 20261204);
        bad[3].anchor = 0;
        bad[4] = _u(TSLA, 20261204);
        bad[4].mode = 2;
        bad[5] = _u(TSLA, 20261204);
        bad[5].checkpoint = 4;
        for (uint256 k; k < 6; ++k) {
            _expectDeliverRevert(_one(bad[k]), abi.encodeWithSelector(BandRegistry.BadBand.selector, TSLA, uint64(20261204)));
        }
    }

    function test_fallbackLoAboveLoIsAccepted() public {
        // F04 §3 amended 2026-12-07: 44 of 85 F03 vectors have fallbackLo > lo
        // (resume-stress-fallback-dex_outside TSLA: lo 33488926891, fallbackLo 34928941043)
        BandUpdate memory u = BandUpdate(TSLA, 20261204, 40_588_400_000, 33_488_926_891, 44_080_121_233, 34_928_941_043, 1, 3, false);
        _deliver(_one(u));
        assertEq(reg.bandFor(TSLA, 20261204).fallbackLo, 34_928_941_043);
    }

    function test_checkpoint255Accepted() public {
        BandUpdate memory u = _u(TSLA, 20261204);
        u.checkpoint = 255;
        _deliver(_one(u));
        assertEq(reg.bandFor(TSLA, 20261204).checkpoint, 255);
    }

    function test_updateBatchSize() public {
        _expectDeliverRevert(new BandUpdate[](0), abi.encodeWithSelector(BandRegistry.BadBatchSize.selector, uint256(0)));
        BandUpdate[] memory us = new BandUpdate[](17);
        for (uint256 i; i < 17; ++i) us[i] = _u(TSLA, 20261204);
        _expectDeliverRevert(us, abi.encodeWithSelector(BandRegistry.BadBatchSize.selector, uint256(17)));
    }

    function test_reservedKindsRevert() public {
        for (uint8 k = 2; k <= 3; ++k) {
            vm.prank(forwarder);
            vm.expectRevert(abi.encodeWithSelector(BandRegistry.UnsupportedKind.selector, k));
            reg.onReport("", Reports.envelope(k, SEL, uint64(block.timestamp), ""));
        }
    }

    function test_bandStoredExactlyAndEmitted() public {
        BandUpdate memory u = BandUpdate(AMZN, 20261204, 25_244_000_000, 24_578_674_315, 24_831_114_316, 25_201_902_337, 1, 2, true);
        vm.expectEmit(address(reg));
        emit BandRegistry.BandUpdated(AMZN, 20261204, u.anchor, u.lo, u.hi, u.fallbackLo, 1, 2, true);
        _deliver(_one(u));
        Band memory b = reg.bandFor(AMZN, 20261204);
        assertEq(b.anchor, u.anchor);
        assertEq(b.lo, u.lo);
        assertEq(b.hi, u.hi);
        assertEq(b.fallbackLo, u.fallbackLo);
        assertEq(b.mode, 1);
        assertEq(b.checkpoint, 2);
        assertTrue(b.signalUsed);
        assertEq(b.updatedAt, block.timestamp);
    }

    function test_laterBandOverwrites() public {
        Window memory w = _w(20261204);
        vm.warp(w.freezeStart);
        _deliver(_one(_u(TSLA, 20261204)));
        vm.warp(w.freezeStart + 3600);
        BandUpdate memory u = _u(TSLA, 20261204);
        u.lo = 38_000_000_000;
        u.checkpoint = 1;
        _deliver(_one(u));
        Band memory b = reg.bandFor(TSLA, 20261204);
        assertEq(b.lo, 38_000_000_000);
        assertEq(b.updatedAt, w.freezeStart + 3600);
    }

    // ------------------------------------------------------------------ staleness

    function test_stalenessBoundary() public {
        Window memory w = _w(20261204);
        vm.warp(w.freezeStart);
        assertFalse(reg.isStale(TSLA)); // missing is not "stale" (the oracle treats it as PAUSED)
        _deliver(_one(_u(TSLA, 20261204)));
        vm.warp(w.freezeStart + 7200);
        assertFalse(reg.isStale(TSLA));
        vm.warp(w.freezeStart + 7201);
        assertTrue(reg.isStale(TSLA));
        vm.warp(w.crossEndsAt); // OPEN: never stale
        assertFalse(reg.isStale(TSLA));
    }

    function test_maxBandAgeOwnerSet() public {
        reg.setMaxBandAge(60);
        assertEq(reg.maxBandAge(), 60);
        Window memory w = _w(20261204);
        vm.warp(w.freezeStart);
        _deliver(_one(_u(TSLA, 20261204)));
        vm.warp(w.freezeStart + 61);
        assertTrue(reg.isStale(TSLA));
    }

    // ------------------------------------------------------------------ example report (plan §4, F07 must match)

    function _exampleUpdate() internal pure returns (BandUpdate memory) {
        // vector freeze-normal-fallback-dex_outside-min_width_off (TSLA, shipped params f03-1)
        return BandUpdate(TSLA, 20261204, 40_588_400_000, 37_448_630_613, 42_446_902_477, 34_928_941_043, 0, 0, false);
    }

    function test_exampleReportBytes() public view {
        bytes memory fixture = vm.parseBytes(vm.trim(vm.readFile("test/fixtures/band_report_example.hex")));
        bytes memory built = Reports.band(SEL, 1_796_432_400, Reports.one(_exampleUpdate()));
        assertEq(built, fixture);
        assertEq(built.length, 512);
        assertEq(keccak256(built), 0x42d84d47708755b92eaddd6c9e68227f285b139ffbd84f9c063606e7eae46dc5);
    }

    function test_exampleReportStores() public {
        bytes memory fixture = vm.parseBytes(vm.trim(vm.readFile("test/fixtures/band_report_example.hex")));
        vm.warp(1_796_432_400); // 2026-12-05T01:00:00Z, freeze of 2026-12-04_07
        vm.prank(forwarder);
        reg.onReport("", fixture);
        (bool exists, uint64 cid, Band memory b) = reg.bandOf(TSLA);
        BandUpdate memory u = _exampleUpdate();
        assertTrue(exists);
        assertEq(cid, 20261204);
        assertEq(b.anchor, u.anchor);
        assertEq(b.lo, u.lo);
        assertEq(b.hi, u.hi);
        assertEq(b.fallbackLo, u.fallbackLo);
        assertEq(b.updatedAt, 1_796_432_400);
        assertEq(uint8(reg.phase()), uint8(Phase.FROZEN));
    }

    // ------------------------------------------------------------------ fuzz

    function _randomSchedule(uint256 seed, uint256 n) internal pure returns (Window[] memory ws) {
        ws = new Window[](n);
        uint64 t = uint64(bound(seed, 1, 1e9));
        for (uint256 i; i < n; ++i) {
            uint256 r = uint256(keccak256(abi.encode(seed, i)));
            uint64 gap = uint64(r % 5); // 0 => adjacent to the previous window
            uint64 fr = uint64((r >> 64) % 300) + 1;
            uint64 rs = uint64((r >> 128) % 300) + 1;
            uint64 f = t + gap;
            ws[i] = Window(uint64(i + 1), f, f + fr, f + fr + rs);
            t = f + fr + rs;
        }
    }

    function _scan(Window[] memory ws, uint64 t) internal pure returns (bool found, uint256 idx, Phase p) {
        uint256 hits;
        for (uint256 i; i < ws.length; ++i) {
            if (ws[i].freezeStart <= t && t < ws[i].crossEndsAt) {
                hits++;
                found = true;
                idx = i;
                p = t < ws[i].resumeAt ? Phase.FROZEN : Phase.RESUMING;
            }
        }
        assert(hits <= 1); // windows never overlap
        if (!found) p = Phase.OPEN;
    }

    function testFuzz_phasesPartitionTime(uint256 seed, uint8 nRaw, uint64 tRaw) public {
        uint256 n = bound(nRaw, 1, 8);
        Window[] memory ws = _randomSchedule(seed, n);
        BandRegistry r = new BandRegistry(forwarder, SEL);
        r.addWindows(ws);
        uint64 lo = ws[0].freezeStart > 10 ? ws[0].freezeStart - 10 : 0;
        uint64 t = uint64(bound(tRaw, lo, ws[n - 1].crossEndsAt + 10));
        (bool found, uint256 idx, Phase p) = _scan(ws, t);
        assertEq(uint8(r.phaseAt(t)), uint8(p));
        (bool f2, uint256 i2) = r.windowAt(t);
        assertEq(f2, found);
        if (found) assertEq(i2, idx);
        // exactly one phase holds, and it matches the window's own boundaries
        if (found) {
            Window memory w = ws[idx];
            assertTrue(w.freezeStart <= t && t < w.crossEndsAt);
            assertEq(p == Phase.FROZEN, t < w.resumeAt);
        }
    }

    function testFuzz_bandRoundTrip(uint256 anchor, uint256 lo, uint256 hi, uint256 fb, bool stress, uint8 cp, bool sig)
        public
    {
        anchor = bound(anchor, 1, 1e30);
        lo = bound(lo, 1, 1e30 - 1);
        hi = bound(hi, lo + 1, 1e30);
        fb = bound(fb, 1, 1e30);
        uint8[5] memory cps = [uint8(0), 1, 2, 3, 255];
        BandUpdate memory u = BandUpdate(TSLA, 20261204, anchor, lo, hi, fb, stress ? 1 : 0, cps[cp % 5], sig);
        _deliver(_one(u));
        Band memory b = reg.bandFor(TSLA, 20261204);
        assertEq(b.anchor, anchor);
        assertEq(b.lo, lo);
        assertEq(b.hi, hi);
        assertEq(b.fallbackLo, fb);
        assertEq(b.mode, u.mode);
        assertEq(b.checkpoint, u.checkpoint);
        assertEq(b.signalUsed, sig);
    }
}
