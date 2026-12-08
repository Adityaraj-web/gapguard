// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {BandRegistry} from "../src/BandRegistry.sol";
import {GapguardOracle} from "../src/GapguardOracle.sol";
import {ReplayFeed} from "../src/ReplayFeed.sol";
import {ReportReceiver} from "../src/cre/ReportReceiver.sol";
import {BandUpdate, Phase, Quote, RiskLevel, Window} from "../src/lib/Types.sol";
import {Reports} from "./utils/Reports.sol";
import {Schedule} from "./utils/Schedule.sol";

contract SixDecimalFeed {
    function decimals() external pure returns (uint8) {
        return 6;
    }
}

contract GapguardOracleTest is Test {
    uint64 constant SEL = Reports.RH_TESTNET_SELECTOR;
    address constant TSLA = 0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E; // RH testnet faucet TSLA (CONTEXT, F01 S7)
    uint64 constant CID = 20261204;

    // F03 vector freeze-normal-fallback-dex_outside-min_width_off (TSLA, shipped params)
    uint256 constant P = 40_588_400_000;
    uint256 constant LO = 37_448_630_613;
    uint256 constant HI = 42_446_902_477;
    uint256 constant FB = 34_928_941_043;

    address forwarder = makeAddr("forwarder");
    address stranger = makeAddr("stranger");
    BandRegistry reg;
    GapguardOracle oracle;
    ReplayFeed feed;
    Window w; // closure 2026-12-04_07 from py/schedule/closures_upcoming.json

    function setUp() public {
        vm.warp(1_796_000_000);
        reg = new BandRegistry(forwarder, SEL);
        Window[] memory ws = Schedule.load();
        (w,) = Schedule.find(ws, CID);
        Window[] memory b = new Window[](2);
        b[0] = ws[0];
        b[1] = ws[1];
        reg.addWindows(b);
        reg.addAsset(TSLA);
        oracle = new GapguardOracle(reg);
        feed = new ReplayFeed("TSLA");
        feed.push(int256(P));
        oracle.setFeed(TSLA, address(feed));
    }

    // ------------------------------------------------------------------ helpers

    function _band(uint256 lo, uint256 hi, uint256 fb, uint8 mode) internal {
        BandUpdate memory u = BandUpdate(TSLA, CID, P, lo, hi, fb, mode, 0, false);
        vm.prank(forwarder);
        reg.onReport("", Reports.band(SEL, uint64(block.timestamp), Reports.one(u)));
    }

    function _price(uint256 p) internal {
        feed.push(int256(p));
    }

    // ------------------------------------------------------------------ setup checks

    function test_setFeedChecks() public {
        vm.expectRevert(abi.encodeWithSelector(GapguardOracle.NotAsset.selector, stranger));
        oracle.setFeed(stranger, address(feed));
        vm.expectRevert(ReportReceiver.ZeroAddress.selector);
        oracle.setFeed(TSLA, address(0));
        SixDecimalFeed six = new SixDecimalFeed();
        vm.expectRevert(abi.encodeWithSelector(GapguardOracle.FeedDecimals.selector, uint8(6)));
        oracle.setFeed(TSLA, address(six));
        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, stranger));
        oracle.setFeed(TSLA, address(feed));
    }

    function test_noFeedReverts() public {
        address other = makeAddr("other");
        reg.addAsset(other);
        vm.expectRevert(abi.encodeWithSelector(GapguardOracle.NoFeed.selector, other));
        oracle.price(other);
    }

    function test_nonPositiveAnswerReverts() public {
        feed.push(0);
        vm.expectRevert(abi.encodeWithSelector(GapguardOracle.BadAnswer.selector, TSLA, int256(0)));
        oracle.price(TSLA);
        feed.push(-1);
        vm.expectRevert(abi.encodeWithSelector(GapguardOracle.BadAnswer.selector, TSLA, int256(-1)));
        oracle.borrowPrice(TSLA);
    }

    // ------------------------------------------------------------------ OPEN

    function test_openUsesFeedPrice() public view {
        assertEq(uint8(oracle.phase()), uint8(Phase.OPEN));
        assertEq(oracle.price(TSLA), P);
        assertEq(oracle.borrowPrice(TSLA), P);
        assertEq(oracle.liquidationPrice(TSLA), P);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.NORMAL));
    }

    function test_openAfterWindowIgnoresOldBand() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 1);
        vm.warp(w.crossEndsAt);
        assertEq(oracle.borrowPrice(TSLA), P);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.NORMAL));
    }

    function test_openBeforeFreezeWithNextBand() public {
        vm.warp(w.freezeStart - 600);
        _band(LO, HI, FB, 0);
        assertEq(oracle.borrowPrice(TSLA), P); // band applies from freezeStart
        vm.warp(w.freezeStart);
        assertEq(oracle.borrowPrice(TSLA), LO);
    }

    // ------------------------------------------------------------------ FROZEN / RESUMING

    function test_frozenWithoutBandIsZeroAndPaused() public {
        vm.warp(w.freezeStart);
        assertEq(oracle.borrowPrice(TSLA), 0);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.PAUSED));
        assertEq(oracle.liquidationPrice(TSLA), P);
        vm.warp(w.resumeAt);
        assertEq(oracle.borrowPrice(TSLA), 0);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.PAUSED));
    }

    function test_frozenMinOfPriceAndLo() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 0);
        assertEq(oracle.borrowPrice(TSLA), LO); // price above lo
        _price(LO - 1);
        assertEq(oracle.borrowPrice(TSLA), LO - 1); // price below lo
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.NORMAL));
    }

    function test_resumingMinOfPriceAndLo() public {
        vm.warp(w.resumeAt - 3600);
        _band(LO, HI, FB, 0);
        vm.warp(w.resumeAt);
        assertEq(uint8(oracle.phase()), uint8(Phase.RESUMING));
        _price(41_009_870_331); // first post-resume update (oracle_reopen.csv, 410.0987)
        assertEq(oracle.borrowPrice(TSLA), LO);
        _price(LO - 5);
        assertEq(oracle.borrowPrice(TSLA), LO - 5);
        assertEq(oracle.liquidationPrice(TSLA), LO - 5);
    }

    function test_staleUsesFallbackLoWhenBelowLo() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 0); // FB < LO
        vm.warp(w.freezeStart + 7201);
        assertTrue(reg.isStale(TSLA));
        assertEq(oracle.borrowPrice(TSLA), FB);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.PAUSED));
    }

    function test_staleUsesLoWhenFallbackLoAbove() public {
        // resume-stress-fallback-dex_outside TSLA vector: lo 33488926891 < fallbackLo 34928941043
        vm.warp(w.freezeStart);
        _band(33_488_926_891, 44_080_121_233, 34_928_941_043, 1);
        vm.warp(w.freezeStart + 7201);
        assertEq(oracle.borrowPrice(TSLA), 33_488_926_891);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.PAUSED));
    }

    function test_staleStillCappedByPrice() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 0);
        vm.warp(w.freezeStart + 7201);
        _price(FB - 1);
        assertEq(oracle.borrowPrice(TSLA), FB - 1);
    }

    function test_freshAtExactlyMaxAge() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 0);
        vm.warp(w.freezeStart + 7200);
        assertEq(oracle.borrowPrice(TSLA), LO);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.NORMAL));
    }

    // ------------------------------------------------------------------ riskLevel

    function test_riskStressMode() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 1);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.STRESS));
    }

    function test_riskWidthThreshold() public {
        vm.warp(w.freezeStart);
        // (hi - lo) / anchor == 20.00% exactly -> NORMAL
        uint256 lo = 36_000_000_000;
        uint256 hi = lo + P * 2000 / 10_000;
        assertEq((hi - lo) * 10_000, 2000 * P);
        _band(lo, hi, FB, 0);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.NORMAL));
        vm.warp(block.timestamp + 1);
        _band(lo, hi + 1, FB, 0); // just above 20% -> STRESS
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.STRESS));
    }

    function test_maxWidthBpsOwnerSet() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 0); // width 12.31% of P
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.NORMAL));
        vm.expectEmit(address(oracle));
        emit GapguardOracle.MaxWidthBpsSet(1000);
        oracle.setMaxWidthBps(1000);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.STRESS));
        vm.prank(stranger);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, stranger));
        oracle.setMaxWidthBps(1);
    }

    function test_pausedBeatsStress() public {
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 1);
        vm.warp(w.freezeStart + 7201);
        assertEq(uint8(oracle.riskLevel(TSLA)), uint8(RiskLevel.PAUSED));
    }

    // ------------------------------------------------------------------ liquidation price and quote

    function test_liquidationPriceIsFeedInEveryPhase() public {
        vm.warp(w.freezeStart - 1);
        assertEq(oracle.liquidationPrice(TSLA), P);
        vm.warp(w.freezeStart);
        _band(LO, HI, FB, 0);
        assertEq(oracle.liquidationPrice(TSLA), P);
        vm.warp(w.resumeAt);
        _price(41_009_870_331);
        assertEq(oracle.liquidationPrice(TSLA), 41_009_870_331);
        vm.warp(w.crossEndsAt);
        assertEq(oracle.liquidationPrice(TSLA), 41_009_870_331);
    }

    function test_quoteMatchesViews() public {
        vm.warp(w.freezeStart + 60);
        _band(LO, HI, FB, 0);
        Quote memory q = oracle.quote(TSLA);
        assertEq(uint8(q.phase), uint8(Phase.FROZEN));
        assertEq(q.price, oracle.price(TSLA));
        assertEq(q.borrowPrice, oracle.borrowPrice(TSLA));
        assertEq(q.liquidationPrice, oracle.liquidationPrice(TSLA));
        assertEq(uint8(q.riskLevel), uint8(oracle.riskLevel(TSLA)));
        assertEq(q.closureId, CID);
        assertEq(q.bandUpdatedAt, w.freezeStart + 60);
        assertFalse(q.stale);
        vm.warp(w.freezeStart + 60 + 7201);
        q = oracle.quote(TSLA);
        assertTrue(q.stale);
        assertEq(q.borrowPrice, FB);
        assertEq(uint8(q.riskLevel), uint8(RiskLevel.PAUSED));
    }

    function test_quoteOpen() public view {
        Quote memory q = oracle.quote(TSLA);
        assertEq(uint8(q.phase), uint8(Phase.OPEN));
        assertEq(q.closureId, 0);
        assertEq(q.bandUpdatedAt, 0);
        assertEq(q.borrowPrice, P);
    }

    // ------------------------------------------------------------------ fuzz

    function _boundBand(uint256 lo, uint256 hi, uint256 fb) internal pure returns (uint256, uint256, uint256) {
        lo = bound(lo, 1, 1e24 - 1);
        hi = bound(hi, lo + 1, 1e24);
        fb = bound(fb, 1, 1e24);
        return (lo, hi, fb);
    }

    /// For any valid band and price > 0, in every phase: borrowPrice <= price.
    function testFuzz_borrowPriceNeverAbovePrice(uint256 lo, uint256 hi, uint256 fb, uint256 p, uint8 phaseSel, uint32 dt)
        public
    {
        (lo, hi, fb) = _boundBand(lo, hi, fb);
        p = bound(p, 1, uint256(type(int256).max));
        vm.warp(w.freezeStart);
        _band(lo, hi, fb, 0);
        _price(p);
        uint64[4] memory ts = [
            w.freezeStart - 1 - uint64(dt % 1000), // OPEN before
            w.freezeStart + uint64(dt % (w.resumeAt - w.freezeStart)), // FROZEN, fresh or stale
            w.resumeAt + uint64(dt % (w.crossEndsAt - w.resumeAt)), // RESUMING (stale)
            w.crossEndsAt + uint64(dt % 1000) // OPEN after
        ];
        vm.warp(ts[phaseSel % 4]);
        assertLe(oracle.borrowPrice(TSLA), p);
        assertLe(oracle.borrowPrice(TSLA), oracle.price(TSLA));
    }

    /// For the same stored band and price, a stale band never allows more borrowing than the fresh one.
    function testFuzz_staleNeverAboveFresh(uint256 lo, uint256 hi, uint256 fb, uint256 p, bool resuming) public {
        (lo, hi, fb) = _boundBand(lo, hi, fb);
        p = bound(p, 1, 1e30);
        vm.warp(w.freezeStart);
        _band(lo, hi, fb, 0);
        _price(p);
        uint256 fresh = oracle.borrowPrice(TSLA);
        assertFalse(reg.isStale(TSLA));
        vm.warp(resuming ? w.resumeAt : w.freezeStart + 7201);
        assertTrue(reg.isStale(TSLA));
        uint256 stale = oracle.borrowPrice(TSLA);
        assertLe(stale, fresh);
        assertEq(stale, _min3(p, lo, fb));
        assertEq(fresh, p < lo ? p : lo);
    }

    function _min3(uint256 a, uint256 b, uint256 c) internal pure returns (uint256 m) {
        m = a < b ? a : b;
        if (c < m) m = c;
    }
}
