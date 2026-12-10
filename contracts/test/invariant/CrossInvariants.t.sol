// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {StdInvariant} from "forge-std/StdInvariant.sol";
import {console2} from "forge-std/console2.sol";
import {ReplayFeed} from "../../src/ReplayFeed.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {Window} from "../../src/lib/Types.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {CrossFixture} from "../cross/utils/CrossFixture.sol";
import {Schedule} from "../utils/Schedule.sol";
import {CrossHandler} from "./CrossHandler.sol";

/// Cross invariants (docs/specs/F06-plan.md §5) with the real OpeningCross as the market's venue:
/// X1  USDC: balanceOf(cross) == Σ crosses (Σ active budgets + claimedSpent − paidToLots − swept dust), and each
///     cross holds at least what it owes (active bids' refunds and spends, unsettled lots' proceeds); dust < 1/bid
/// X2  collateral: balanceOf(cross) per asset == Σ crosses (supply − returned − claimed − swept dust), and each cross
///     holds at least the unsettled lots' returns plus the active bids' fills; dust < 1/bid
/// X3  every lot is settled exactly once: market.openLots == Σ unsettled lots, each unsettled lot open at the market
/// X4  cleared prices >= reserve >= floor; no claim outside its limit / the A3 bound (handler flag)
/// X5  per-tick budgets, counts and bitmap equal the non-withdrawn bids
/// I1–I5 of F05 (test/invariant/MarketInvariants.t.sol) with the real venue
contract CrossInvariantsTest is StdInvariant, CrossFixture {
    CrossHandler handler;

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
        address[] memory bw = new address[](4);
        bw[0] = alice;
        bw[1] = bob;
        bw[2] = carol;
        bw[3] = dave;
        address[] memory bd = new address[](3);
        bd[0] = bidder1;
        bd[1] = bidder2;
        bd[2] = bidder3;
        Window[] memory ws = Schedule.load();
        Window[] memory two = new Window[](2);
        two[0] = ws[0];
        two[1] = ws[1];
        // every borrower starts with TSLA and AMZN positions at 95% of capacity (OPEN phase), so each run reaches
        // liquidatable positions once the feeds reopen lower
        for (uint256 i; i < bw.length; ++i) {
            _deposit(bw[i], tsla, 20e18 + i * 7e18);
            _deposit(bw[i], amzn, 30e18 + i * 5e18);
            uint256 cap = _maxDebt(20e18 + i * 7e18, P_TSLA, pT.collateralFactor)
                + _maxDebt(30e18 + i * 5e18, P_AMZN, pA.collateralFactor);
            _borrow(bw[i], cap * 95 / 100);
        }
        handler = new CrossHandler(CrossHandler.Config(market, cross, usdc, reg, address(this), forwarder, st, fd, px, bw, bd, two));
        targetContract(address(handler));
    }

    /// Path statistics summed over all runs (kept in process environment variables, printed after the last run with
    /// -vv): clears, lots and the clearing modes reached, so a pass can't hide unreachable paths.
    function afterInvariant() public {
        _acc("GG_X_RUNS", 1);
        _acc("GG_X_CLEARS", handler.cleared());
        _acc("GG_X_LOTS", handler.lotsEnlisted());
        string[9] memory names =
            ["", "NO_SUPPLY", "NO_DEMAND", "PRO_RATA", "BETWEEN", "EXACT", "UNDER", "EXPIRED (settle calls)", "NOT_REOPENED"];
        for (uint8 m = 1; m <= 8; ++m) {
            _acc(string.concat("GG_X_MODE_", names[m]), handler.modeCount(m));
        }
        console2.log("runs, clears, lots", vm.envOr("GG_X_RUNS", uint256(0)), vm.envOr("GG_X_CLEARS", uint256(0)), vm.envOr("GG_X_LOTS", uint256(0)));
        for (uint8 m = 1; m <= 8; ++m) {
            console2.log(names[m], vm.envOr(string.concat("GG_X_MODE_", names[m]), uint256(0)));
        }
    }

    function _acc(string memory key, uint256 add) internal {
        vm.setEnv(key, vm.toString(vm.envOr(key, uint256(0)) + add));
    }

    // ------------------------------------------------------------------ X1, X2

    function _activeSums(bytes32 id) internal view returns (uint256 budgets, uint256 spentPv, uint256 qPv, uint256 n) {
        for (uint256 j; j < handler.bidCount(); ++j) {
            uint256 bidId = handler.bidIds(j);
            IOpeningCross.Bid memory b = cross.bidOf(bidId);
            if (b.crossId != id || b.status != 1) continue;
            budgets += b.budget;
            (uint256 q, uint256 s,) = cross.previewClaim(bidId);
            spentPv += s;
            qPv += q;
            ++n;
        }
    }

    function _lotSums(bytes32 id) internal view returns (uint256 seizedOpen, uint256 proceedsPv, uint256 returnedPv) {
        address a = handler.assetOf(id);
        uint64 cid = handler.closureOf(id);
        uint256 n = cross.lotCount(a, cid);
        for (uint256 i; i < n; ++i) {
            IOpeningCross.Lot memory lot = cross.lotAt(a, cid, i);
            if (lot.settled) continue;
            seizedOpen += lot.seized;
            (, uint256 p, uint256 r) = cross.previewLot(a, cid, i);
            proceedsPv += p;
            returnedPv += r;
        }
    }

    /// One cross: what it should hold (USDC, collateral), with its obligation and dust checks.
    function _checkCross(bytes32 id) internal view returns (uint256 heldU, uint256 heldQ) {
        IOpeningCross.Cross memory c = cross.crossOf(handler.assetOf(id), handler.closureOf(id));
        (uint256 budgets, uint256 spentPv, uint256 qPv, uint256 nActive) = _activeSums(id);
        (uint256 seizedOpen, uint256 proceedsPv, uint256 returnedPv) = _lotSums(id);
        heldU = budgets + c.claimedSpent - c.paidToLots;
        heldQ = c.supply - c.returnedToLots - c.claimedCollateral;
        if (c.swept) {
            heldU -= c.claimedSpent - c.paidToLots;
            heldQ = 0;
        }
        if (c.result.mode == CM.MODE_NONE) {
            assertEq(heldQ, seizedOpen);
            assertEq(c.claimedSpent, 0);
        } else if (!c.swept) {
            // lots are owed their proceeds, paid from claimed and still-to-claim spends; collateral covers the
            // returns and the active bids' fills; the rest is dust, < 1 unit per bid (+1)
            assertGe(c.claimedSpent + spentPv, c.paidToLots + proceedsPv);
            assertGe(heldQ, returnedPv + qPv);
            assertLe(c.claimedSpent + spentPv - c.paidToLots - proceedsPv, nActive + c.activeBids + 1);
            assertLe(heldQ - returnedPv - qPv, nActive + c.activeBids + 1);
        }
    }

    function invariant_X1_X2_balancesAndObligations() public view {
        uint256 usdcHeld;
        uint256 qT;
        uint256 qA;
        for (uint256 k; k < handler.crossCount(); ++k) {
            bytes32 id = handler.crossIds(k);
            (uint256 u, uint256 q) = _checkCross(id);
            usdcHeld += u;
            if (handler.assetOf(id) == address(tsla)) qT += q;
            else qA += q;
        }
        assertEq(usdc.balanceOf(address(cross)), usdcHeld);
        assertEq(tsla.balanceOf(address(cross)), qT);
        assertEq(amzn.balanceOf(address(cross)), qA);
    }

    // ------------------------------------------------------------------ X3, X4, X5

    function invariant_X3_lotsSettledOnce() public view {
        uint256 unsettled;
        for (uint256 k; k < handler.crossCount(); ++k) {
            bytes32 id = handler.crossIds(k);
            address a = handler.assetOf(id);
            uint64 cid = handler.closureOf(id);
            uint256 n = cross.lotCount(a, cid);
            uint256 u;
            for (uint256 i; i < n; ++i) {
                IOpeningCross.Lot memory lot = cross.lotAt(a, cid, i);
                if (lot.settled) continue;
                ++u;
                IGapguardMarket.Lot memory m = market.lotOf(lot.user, a);
                assertEq(m.venue, address(cross));
                assertEq(m.closureId, cid);
                assertEq(m.seized, lot.seized);
                assertEq(m.repay, lot.repay);
            }
            assertEq(cross.crossOf(a, cid).unsettledLots, u);
            unsettled += u;
        }
        assertEq(market.openLots(), unsettled);
    }

    function invariant_X4_prices() public view {
        assertFalse(handler.bidBoundViolated());
        for (uint256 k; k < handler.crossCount(); ++k) {
            bytes32 id = handler.crossIds(k);
            IOpeningCross.Cross memory c = cross.crossOf(handler.assetOf(id), handler.closureOf(id));
            uint8 m = c.result.mode;
            if (m >= CM.MODE_PRO_RATA && m <= CM.MODE_UNDER) {
                assertGe(c.result.price, c.reserve);
                assertGe(c.reserve, c.floor);
                assertLe(c.result.sold, c.supply);
            }
        }
    }

    function invariant_X5_tickAggregates() public view {
        for (uint256 k; k < handler.crossCount(); ++k) {
            bytes32 id = handler.crossIds(k);
            uint256[] memory sum = new uint256[](512);
            uint256[] memory cnt = new uint256[](512);
            for (uint256 j; j < handler.bidCount(); ++j) {
                IOpeningCross.Bid memory b = cross.bidOf(handler.bidIds(j));
                if (b.crossId != id || b.status == 2) continue;
                sum[b.tick] += b.budget;
                ++cnt[b.tick];
            }
            (uint256 w0, uint256 w1) = cross.bitmapOf(id);
            for (uint256 i; i < 512; ++i) {
                assertEq(cross.tickBudget(id, i), sum[i]);
                assertEq(cross.tickBidCount(id, i), cnt[i]);
                uint256 word = i < 256 ? w0 : w1;
                assertEq((word >> (i & 255)) & 1 == 1, cnt[i] > 0);
            }
        }
    }

    // ------------------------------------------------------------------ F05 I1–I5 with the real venue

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
            for (uint256 a; a < handler.borrowerCount(); ++a) {
                sum += market.collateralOf(handler.borrowers(a), t);
            }
            assertEq(market.totalCollateral(t), sum);
            assertEq(MockStock(t).balanceOf(address(market)), sum);
        }
    }

    function invariant_I3_borrowersAndTotals() public view {
        address[] memory b = market.borrowers();
        uint256 owing;
        uint256 debt;
        uint256 pending;
        uint256 surplus;
        for (uint256 a; a < handler.borrowerCount(); ++a) {
            address u = handler.borrowers(a);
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
    }

    function invariant_I5_lotsAtCurrentVenue() public view {
        uint256 open;
        for (uint256 a; a < handler.borrowerCount(); ++a) {
            for (uint256 s; s < handler.stockCount(); ++s) {
                IGapguardMarket.Lot memory lot = market.lotOf(handler.borrowers(a), address(handler.stocks(s)));
                if (lot.venue == address(0)) continue;
                ++open;
                assertEq(lot.venue, market.crossVenue());
            }
        }
        assertEq(market.openLots(), open);
    }
}
