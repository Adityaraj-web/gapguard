// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {BandRegistry} from "../src/BandRegistry.sol";
import {Band, BandUpdate, Window} from "../src/lib/Types.sol";
import {Reports} from "./utils/Reports.sol";
import {Schedule} from "./utils/Schedule.sol";

/// F06 (D-022 Q1): BandRegistry.firstBandFor keeps the first band stored per (asset, closureId); the latest band
/// (bandFor/bandOf) behaves exactly as in F04.
contract BandRegistryFirstBandTest is Test {
    uint64 constant SEL = Reports.RH_TESTNET_SELECTOR;
    address constant TSLA = 0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E;
    address constant AMZN = 0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02;
    uint64 constant CID = 20261204;
    uint64 constant CID2 = 20261211;

    address forwarder = makeAddr("forwarder");
    BandRegistry reg;
    Window w;
    Window w2;

    function setUp() public {
        vm.warp(1_796_000_000);
        reg = new BandRegistry(forwarder, SEL);
        Window[] memory ws = Schedule.load();
        Window[] memory b = new Window[](2);
        b[0] = ws[0];
        b[1] = ws[1];
        reg.addWindows(b);
        (w,) = Schedule.find(ws, CID);
        (w2,) = Schedule.find(ws, CID2);
        reg.addAsset(TSLA);
        reg.addAsset(AMZN);
    }

    function _u(address a, uint64 id, uint256 lo, uint8 cp) internal pure returns (BandUpdate memory) {
        return BandUpdate(a, id, 40_588_400_000, lo, 42_446_902_477, 34_928_941_043, 0, cp, false);
    }

    function _deliver(BandUpdate memory u) internal {
        vm.prank(forwarder);
        reg.onReport("", Reports.band(SEL, uint64(block.timestamp), Reports.one(u)));
    }

    function test_firstBandEmptyBeforeAnyBand() public view {
        Band memory f = reg.firstBandFor(TSLA, CID);
        assertEq(f.updatedAt, 0);
        assertEq(f.lo, 0);
    }

    function test_firstBandStoredOnceLatestOverwrites() public {
        vm.warp(w.freezeStart);
        _deliver(_u(TSLA, CID, 37_448_630_613, 0));
        vm.warp(w.freezeStart + 3600);
        _deliver(_u(TSLA, CID, 38_000_000_000, 1));
        vm.warp(w.freezeStart + 7200);
        _deliver(_u(TSLA, CID, 36_000_000_000, 2));

        Band memory f = reg.firstBandFor(TSLA, CID);
        assertEq(f.lo, 37_448_630_613);
        assertEq(f.checkpoint, 0);
        assertEq(f.updatedAt, w.freezeStart);
        assertEq(f.anchor, 40_588_400_000);
        assertEq(f.hi, 42_446_902_477);
        assertEq(f.fallbackLo, 34_928_941_043);

        Band memory l = reg.bandFor(TSLA, CID); // F04 behaviour unchanged
        assertEq(l.lo, 36_000_000_000);
        assertEq(l.updatedAt, w.freezeStart + 7200);
        (bool exists, uint64 id, Band memory cur) = reg.bandOf(TSLA);
        assertTrue(exists);
        assertEq(id, CID);
        assertEq(cur.lo, 36_000_000_000);
    }

    function test_firstBandPerAssetAndWindow() public {
        // a band for the next window, delivered before its freeze, is that window's first band
        vm.warp(w.freezeStart - 600);
        _deliver(_u(TSLA, CID, 37_000_000_000, 0));
        vm.warp(w.freezeStart);
        _deliver(_u(AMZN, CID, 24_000_000_000, 0));
        vm.warp(w.freezeStart + 60);
        _deliver(_u(TSLA, CID2, 39_000_000_000, 0)); // next window (current + next allowed)
        vm.warp(w.freezeStart + 120);
        _deliver(_u(TSLA, CID2, 39_500_000_000, 1));

        assertEq(reg.firstBandFor(TSLA, CID).lo, 37_000_000_000);
        assertEq(reg.firstBandFor(TSLA, CID).updatedAt, w.freezeStart - 600);
        assertEq(reg.firstBandFor(AMZN, CID).lo, 24_000_000_000);
        assertEq(reg.firstBandFor(TSLA, CID2).lo, 39_000_000_000);
        assertEq(reg.bandFor(TSLA, CID2).lo, 39_500_000_000);
        assertEq(reg.firstBandFor(AMZN, CID2).updatedAt, 0);
    }

    function testFuzz_firstBandNeverMoves(uint256 lo1, uint256 lo2, uint8 n) public {
        lo1 = bound(lo1, 1, 42_446_902_476);
        lo2 = bound(lo2, 1, 42_446_902_476);
        n = uint8(bound(n, 1, 10));
        vm.warp(w.freezeStart);
        _deliver(_u(TSLA, CID, lo1, 0));
        for (uint256 i = 1; i <= n; ++i) {
            vm.warp(w.freezeStart + i * 60);
            _deliver(_u(TSLA, CID, lo2, 1));
        }
        assertEq(reg.firstBandFor(TSLA, CID).lo, lo1);
        assertEq(reg.firstBandFor(TSLA, CID).updatedAt, w.freezeStart);
        assertEq(reg.bandFor(TSLA, CID).lo, lo2);
    }
}
