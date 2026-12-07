// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ReplayFeed} from "../src/ReplayFeed.sol";

contract ReplayFeedTest is Test {
    ReplayFeed feed;
    address stranger = makeAddr("stranger");

    function setUp() public {
        vm.warp(1_796_432_400); // 2026-12-05T01:00:00Z
        feed = new ReplayFeed("TSLA");
    }

    function test_metadata() public view {
        assertEq(feed.decimals(), 8);
        assertEq(feed.version(), 1);
        assertTrue(vm.contains(feed.description(), "TEST FEED"));
        assertTrue(vm.contains(feed.description(), "TSLA"));
    }

    function test_noDataBeforeFirstPush() public {
        vm.expectRevert(ReplayFeed.NoData.selector);
        feed.latestRoundData();
    }

    function test_pushIncrementsRoundAndSetsUpdatedAt() public {
        feed.push(40_588_400_000);
        (uint80 r1, int256 a1, uint256 s1, uint256 u1, uint80 air1) = feed.latestRoundData();
        assertEq(r1, 1);
        assertEq(a1, 40_588_400_000);
        assertEq(u1, block.timestamp);
        assertEq(s1, u1);
        assertEq(air1, r1);

        vm.warp(block.timestamp + 3600);
        feed.push(41_009_870_331);
        (uint80 r2, int256 a2,, uint256 u2,) = feed.latestRoundData();
        assertEq(r2, 2);
        assertGt(r2, r1);
        assertEq(a2, 41_009_870_331);
        assertEq(u2, block.timestamp);
    }

    function test_getRoundDataKeepsPastRounds() public {
        feed.push(100);
        vm.warp(block.timestamp + 10);
        feed.push(200);
        (uint80 r, int256 a,, uint256 u,) = feed.getRoundData(1);
        assertEq(r, 1);
        assertEq(a, 100);
        assertEq(u, block.timestamp - 10);
    }

    function test_getRoundDataUnknownReverts() public {
        feed.push(100);
        vm.expectRevert(abi.encodeWithSelector(ReplayFeed.UnknownRound.selector, uint80(2)));
        feed.getRoundData(2);
        vm.expectRevert(abi.encodeWithSelector(ReplayFeed.UnknownRound.selector, uint80(0)));
        feed.getRoundData(0);
    }

    function test_pushAtBoundary() public {
        feed.pushAt(5, block.timestamp);
        (,,, uint256 u,) = feed.latestRoundData();
        assertEq(u, block.timestamp);
        feed.pushAt(6, block.timestamp - 100);
        (uint80 r,,, uint256 u2,) = feed.latestRoundData();
        assertEq(r, 2);
        assertEq(u2, block.timestamp - 100);
        vm.expectRevert(abi.encodeWithSelector(ReplayFeed.FutureUpdatedAt.selector, block.timestamp + 1));
        feed.pushAt(7, block.timestamp + 1);
    }

    function test_onlyOwner() public {
        vm.startPrank(stranger);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, stranger));
        feed.push(1);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, stranger));
        feed.pushAt(1, block.timestamp);
        vm.stopPrank();
    }

    function test_pushEmitsEvent() public {
        vm.expectEmit(address(feed));
        emit ReplayFeed.AnswerUpdated(int256(42), 1, block.timestamp);
        feed.push(42);
    }

    function testFuzz_roundsStrictlyIncrease(uint8 n, int256 seed) public {
        n = uint8(bound(n, 1, 50));
        uint80 last;
        for (uint256 i; i < n; ++i) {
            vm.warp(block.timestamp + 1 + (i % 7));
            feed.push(seed ^ int256(i));
            (uint80 r,,, uint256 u,) = feed.latestRoundData();
            assertGt(r, last);
            assertEq(u, block.timestamp);
            last = r;
        }
        assertEq(feed.latestRound(), n);
    }
}
