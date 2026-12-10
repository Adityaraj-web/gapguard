// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {console2} from "forge-std/console2.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {CrossFixture} from "./utils/CrossFixture.sol";

/// Gas for the PR (spec §6.2): clear() over 512 ticks with 256 bids, settleLots per lot (1, 8, 64), bid, claim and
/// enlist. Measured inside one test with every touched contract cooled first (vm.cool), so storage reads are priced
/// cold as in a fresh transaction; the 21,000 base cost and calldata are not included.
/// Run: forge test --match-contract CrossGas -vv
contract CrossGasTest is CrossFixture {
    address t;

    function setUp() public override {
        super.setUp();
        t = address(tsla);
        _supply(lender, 100_000_000e6);
    }

    function _cool() internal {
        vm.cool(address(cross));
        vm.cool(address(market));
        vm.cool(address(reg));
        vm.cool(address(oracle));
        vm.cool(address(feedTsla));
        vm.cool(address(usdc));
        vm.cool(address(tsla));
    }

    function _borrowers(uint256 n) internal returns (address[] memory us) {
        us = new address[](n);
        for (uint256 i; i < n; ++i) {
            us[i] = address(uint160(0xB000 + i));
            _position(us[i], tsla, 10e18 + i * 1e17, 9_900);
        }
    }

    /// clear() walking all 512 bitmap positions with 256 non-empty ticks (0, 2, ..., 510): undersubscribed, so the walk
    /// reaches the floor.
    function test_gas_clear_512ticks_256bids() public {
        address[] memory us = _borrowers(1);
        _deposit(us[0], tsla, 5_000e18); // a large lot keeps the cross undersubscribed
        _borrow(us[0], _maxDebt(5_000e18, P_TSLA, pT.collateralFactor) * 99 / 100);
        _freezeWithBand();
        for (uint256 i; i < 256; ++i) {
            _bid(address(uint160(0xC000 + i)), t, 2 * i + (i == 255 ? 1 : 0), 10e6);
        }
        _reopen(9_000);
        cross.enlist(us[0], t);
        vm.warp(_clearAt());
        _cool();
        uint256 g = gasleft();
        cross.clear(t);
        uint256 used = g - gasleft();
        IOpeningCross.Cross memory c = _cx(t);
        assertEq(c.result.mode, CM.MODE_UNDER);
        assertEq(c.activeBids, 256);
        console2.log("gas clear (512 ticks, 256 bids, full walk)", used);
    }

    function test_gas_clear_lesson2Like_4ticks() public {
        address[] memory us = _borrowers(2);
        _freezeWithBand();
        _bid(bidder1, t, 60, 2_000e6);
        _bid(bidder2, t, 40, 4_000e6);
        _bid(bidder3, t, 20, 4_000e6);
        _bid(dave, t, 5, 4_000e6);
        _reopen(9_000);
        cross.enlistMany(us, t);
        vm.warp(_clearAt());
        _cool();
        uint256 g = gasleft();
        cross.clear(t);
        console2.log("gas clear (4 ticks)", g - gasleft());
    }

    function test_gas_settleLots_1_8_64_bid_claim_enlist() public {
        address[] memory us = _borrowers(64);
        _freezeWithBand();
        _cool();
        usdc.mint(bidder1, 2_000_000e6);
        vm.prank(bidder1);
        usdc.approve(address(cross), type(uint256).max);
        uint256 p = _priceFor(t, 40);
        vm.prank(bidder1);
        uint256 g = gasleft();
        uint256 id = cross.bid(t, p, 1_000_000e6); // first bid: opens the cross
        console2.log("gas bid (opens the cross)", g - gasleft());
        _cool();
        vm.prank(bidder1);
        g = gasleft();
        cross.bid(t, p, 10_000e6);
        console2.log("gas bid (cross open)", g - gasleft());

        _reopen(9_000);
        _cool();
        g = gasleft();
        cross.enlist(us[0], t);
        console2.log("gas enlist (one lot)", g - gasleft());
        address[] memory batch = new address[](31);
        for (uint256 i; i < 31; ++i) batch[i] = us[i + 1];
        _cool();
        g = gasleft();
        cross.enlistMany(batch, t);
        console2.log("gas enlistMany (31 lots)", g - gasleft());
        address[] memory rest = new address[](32);
        for (uint256 i; i < 32; ++i) rest[i] = us[32 + i];
        cross.enlistMany(rest, t);
        assertEq(cross.lotCount(t, CID), 64);

        vm.warp(_clearAt());
        cross.clear(t);
        _cool();
        g = gasleft();
        cross.settleLots(t, CID, 0, 1);
        uint256 g1 = g - gasleft();
        console2.log("gas settleLots (1 lot)", g1);
        _cool();
        g = gasleft();
        cross.settleLots(t, CID, 1, 8);
        uint256 g8 = g - gasleft();
        console2.log("gas settleLots (8 lots), per lot", g8, g8 / 8);
        _cool();
        g = gasleft();
        cross.settleLots(t, CID, 9, 55);
        uint256 g55 = g - gasleft();
        console2.log("gas settleLots (55 lots), per lot", g55, g55 / 55);
        assertEq(_cx(t).unsettledLots, 0);
        console2.log("gas settleLots (64 lots, sum of the three calls)", g1 + g8 + g55);
        _cool();
        g = gasleft();
        cross.claim(id);
        console2.log("gas claim", g - gasleft());
    }

    /// One settleLots call over all 64 lots (what a keeper CLEAR report would do with enough gas).
    function test_gas_settleLots_64_oneCall() public {
        address[] memory us = _borrowers(64);
        _freezeWithBand();
        _bid(bidder1, t, 40, 1_000_000e6);
        _reopen(9_000);
        address[] memory a = new address[](32);
        address[] memory b = new address[](32);
        for (uint256 i; i < 32; ++i) {
            a[i] = us[i];
            b[i] = us[32 + i];
        }
        cross.enlistMany(a, t);
        cross.enlistMany(b, t);
        vm.warp(_clearAt());
        cross.clear(t);
        _cool();
        uint256 g = gasleft();
        cross.settleLots(t, CID, 0, 64);
        uint256 used = g - gasleft();
        console2.log("gas settleLots (64 lots, one call), per lot", used, used / 64);
        assertEq(_cx(t).unsettledLots, 0);
    }
}
