// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {StdInvariant} from "forge-std/StdInvariant.sol";
import {ReplayFeed} from "../../src/ReplayFeed.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {Window} from "../../src/lib/Types.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {MockCrossVenue} from "../market/utils/MockCrossVenue.sol";
import {MarketFixture} from "../market/utils/MarketFixture.sol";
import {Schedule} from "../utils/Schedule.sol";
import {MarketHandler} from "./MarketHandler.sol";

/// Market invariants (plan §5, amendments 6 and the venue amendment):
/// I1  usdc.balanceOf(market) + totalDebt + totalPending + badDebt - totalSurplus == totalSupplied - totalWithdrawn
/// I2  per asset: balanceOf(market) == totalCollateral == sum of collateralOf; per venue: balanceOf(venue) == sum of
///     its open lots' seized
/// I3  borrowers() == the users with debt + pending > 0; the totals equal the sums of the per-user values
/// I4  badDebt never decreases
/// I5  every open lot's venue is the current crossVenue; openLots == the number of open lots
contract MarketInvariantsTest is StdInvariant, MarketFixture {
    MarketHandler handler;
    MockCrossVenue[] vs;

    function setUp() public override {
        super.setUp();
        MockStock[] memory st = new MockStock[](2);
        st[0] = tsla;
        st[1] = amzn;
        ReplayFeed[] memory fd = new ReplayFeed[](2);
        fd[0] = feedTsla;
        fd[1] = feedAmzn;
        uint256[] memory px = new uint256[](2);
        px[0] = P_TSLA;
        px[1] = P_AMZN;
        MockCrossVenue[] memory v = new MockCrossVenue[](2);
        v[0] = new MockCrossVenue(IGapguardMarket(address(market)), usdc);
        v[1] = new MockCrossVenue(IGapguardMarket(address(market)), usdc);
        vs.push(v[0]);
        vs.push(v[1]);
        market.setCrossVenue(address(v[0]));
        address[] memory actors = new address[](4);
        actors[0] = alice;
        actors[1] = bob;
        actors[2] = lender;
        actors[3] = makeAddr("carol");
        Window[] memory ws = Schedule.load();
        Window[] memory two = new Window[](2);
        two[0] = ws[0];
        two[1] = ws[1];
        handler = new MarketHandler(market, usdc, reg, address(this), forwarder, st, fd, px, v, actors, two);
        targetContract(address(handler));
    }

    function invariant_I1_usdcAccounting() public view {
        assertEq(
            usdc.balanceOf(address(market)) + market.totalDebt() + market.totalPending() + market.badDebt()
                - market.totalSurplus(),
            market.totalSupplied() - market.totalWithdrawn()
        );
    }

    function invariant_I2_collateralHeld() public view {
        for (uint256 s; s < handler.stockCount(); ++s) {
            address t = address(handler.stocks(s));
            uint256 sum;
            for (uint256 a; a < handler.actorCount(); ++a) {
                sum += market.collateralOf(handler.actors(a), t);
            }
            assertEq(market.totalCollateral(t), sum);
            assertEq(MockStock(t).balanceOf(address(market)), sum);
            for (uint256 v; v < handler.venueCount(); ++v) {
                address venue = address(handler.venues(v));
                uint256 seized;
                for (uint256 a; a < handler.actorCount(); ++a) {
                    IGapguardMarket.Lot memory lot = market.lotOf(handler.actors(a), t);
                    if (lot.venue == venue) seized += lot.seized;
                }
                assertEq(MockStock(t).balanceOf(venue), seized);
            }
        }
    }

    function invariant_I3_borrowersAndTotals() public view {
        address[] memory b = market.borrowers();
        uint256 owing;
        uint256 debt;
        uint256 pending;
        uint256 surplus;
        for (uint256 a; a < handler.actorCount(); ++a) {
            address u = handler.actors(a);
            debt += market.debtOf(u);
            pending += market.pendingOf(u);
            surplus += market.surplusOf(u);
            bool owes = market.debtOf(u) + market.pendingOf(u) > 0;
            bool listed;
            for (uint256 i; i < b.length; ++i) {
                if (b[i] == u) listed = true;
            }
            assertEq(listed, owes);
            if (owes) ++owing;
        }
        assertEq(b.length, owing);
        assertEq(market.totalDebt(), debt);
        assertEq(market.totalPending(), pending);
        assertEq(market.totalSurplus(), surplus);
    }

    function invariant_I4_badDebtNeverDecreases() public view {
        assertFalse(handler.badDebtDecreased());
        assertGe(market.badDebt(), 0);
    }

    function invariant_I5_lotsAtCurrentVenue() public view {
        uint256 open;
        for (uint256 a; a < handler.actorCount(); ++a) {
            for (uint256 s; s < handler.stockCount(); ++s) {
                IGapguardMarket.Lot memory lot = market.lotOf(handler.actors(a), address(handler.stocks(s)));
                if (lot.venue == address(0)) continue;
                ++open;
                assertEq(lot.venue, market.crossVenue());
            }
        }
        assertEq(market.openLots(), open);
    }
}
