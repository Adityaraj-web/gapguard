// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";

/// @title CrossMath — uniform-price clearing for the opening cross (F06, docs/specs/F06-plan.md §3, §8)
/// @notice Pure maths shared by OpeningCross and the tests. Units: prices have 8 decimals (USD per whole token); USDC
///         amounts are in USDC units; collateral in token units; k = 10^(cDec + 8 − uDec), so q = x·k/p and x = q·p/k.
///         CCA-inspired (Uniswap Continuous Clearing Auction, docs.uniswap.org/contracts/liquidity-launchpad/CCA):
///         exact-in budgets and a clearing price that may sit between ticks. No CCA code is copied.
/// @dev Rounding (plan §3.5): floor, reserve and the between-tick price round up; bidder quantities round down;
///      pro-rata spend and the tick's raise round up; lot shares use prefix floors with exact totals.
library CrossMath {
    uint256 internal constant BPS = 10_000;
    uint256 internal constant MAX_TICKS = 512;
    uint256 internal constant NONE = type(uint256).max;

    // Result modes
    uint8 internal constant MODE_NONE = 0; // not cleared
    uint8 internal constant MODE_NO_SUPPLY = 1; // S == 0 (incl. the feed not reopened): everything refunded
    uint8 internal constant MODE_NO_DEMAND = 2; // no budget at or above the reserve: all collateral returns
    uint8 internal constant MODE_PRO_RATA = 3; // p* = a tick price; that tick fills pro-rata
    uint8 internal constant MODE_BETWEEN = 4; // p* = ⌈A·k/S⌉ between ticks; bids above fill, the rest refunded
    uint8 internal constant MODE_EXACT = 5; // every bid >= reserve fills at p* = ⌈A·k/S⌉ >= reserve
    uint8 internal constant MODE_UNDER = 6; // undersubscribed: p* = reserve, every bid >= reserve fills
    uint8 internal constant MODE_EXPIRED = 7; // not cleared before crossEndsAt: everything refunded and returned
    uint8 internal constant MODE_NOT_REOPENED = 8; // lots exist but the feed reads as not reopened at clear (backdated round)

    error BelowFloor(uint256 price, uint256 floor);
    error OffTick(uint256 price);
    error BadUnits(uint8 collateralDecimals, uint8 usdcDecimals);
    error BadBonus(uint256 maxBonus);
    error BadTick(uint256 tickSize);

    /// The clearing result. Bids on ticks >= fullFrom fill fully; a bid on proTick (MODE_PRO_RATA) fills pro-rata;
    /// every other bid is refunded. sold <= supply; raised = USDC owed to the lots.
    struct Result {
        uint8 mode;
        uint256 price;
        uint256 fullFrom;
        uint256 proTick;
        uint256 supply;
        uint256 qAbove;
        uint256 aAbove;
        uint256 qTick;
        uint256 rTick;
        uint256 bTick;
        uint256 sold;
        uint256 raised;
    }

    /// Walk state: call step() for each non-empty tick at or above minTick, from the top down, until done; then finish().
    struct Walk {
        uint256 supply;
        uint256 k;
        uint256 reserve;
        uint256 minTick;
        uint256 a;
        bool done;
        Result r;
    }

    // ------------------------------------------------------------------ units, floor, reserve, ticks

    function unitFactor(uint8 cDec, uint8 uDec) internal pure returns (uint256) {
        if (uint256(cDec) + 8 < uDec || uint256(cDec) + 8 - uDec > 38) revert BadUnits(cDec, uDec);
        return 10 ** (uint256(cDec) + 8 - uDec);
    }

    /// floor = ⌈lo · (1 − (maxBonus − 1))⌉ = ⌈lo · (20_000 − maxBonus) / 10_000⌉, maxBonus in BPS above 10,000.
    function floorPrice(uint256 lo, uint256 maxBonus) internal pure returns (uint256) {
        if (maxBonus < BPS || maxBonus >= 2 * BPS) revert BadBonus(maxBonus);
        return Math.mulDiv(lo, 2 * BPS - maxBonus, BPS, Math.Rounding.Ceil);
    }

    /// reserve = max(floor, ⌈P · 10_000 / maxBonus⌉): Aave's max-bonus price at the reopened oracle price (D-022).
    function reservePrice(uint256 floor, uint256 p, uint256 maxBonus) internal pure returns (uint256) {
        if (maxBonus < BPS) revert BadBonus(maxBonus);
        uint256 aave = Math.mulDiv(p, BPS, maxBonus, Math.Rounding.Ceil);
        return aave > floor ? aave : floor;
    }

    /// Δ = ⌊anchor · tickBps / 10_000⌋, > 0.
    function tickSize(uint256 anchor, uint256 tickBps) internal pure returns (uint256 d) {
        d = anchor * tickBps / BPS;
        if (d == 0) revert BadTick(d);
    }

    function tickPrice(uint256 floor, uint256 delta, uint256 i) internal pure returns (uint256) {
        return floor + i * delta;
    }

    /// The tick of a limit price: below the floor reverts; at or above the top tick clamps to 511; else exact.
    function priceToTick(uint256 floor, uint256 delta, uint256 maxPrice) internal pure returns (uint256) {
        if (maxPrice < floor) revert BelowFloor(maxPrice, floor);
        uint256 top = floor + (MAX_TICKS - 1) * delta;
        if (maxPrice >= top) return MAX_TICKS - 1;
        uint256 off = maxPrice - floor;
        if (off % delta != 0) revert OffTick(maxPrice);
        return off / delta;
    }

    /// The lowest tick whose price is >= reserve (MAX_TICKS if none).
    function minTickFor(uint256 floor, uint256 delta, uint256 reserve) internal pure returns (uint256) {
        if (reserve <= floor) return 0;
        uint256 i = Math.ceilDiv(reserve - floor, delta);
        return i > MAX_TICKS ? MAX_TICKS : i;
    }

    // ------------------------------------------------------------------ clearing walk (plan §3.5)

    function startWalk(uint256 supply, uint256 k, uint256 reserve, uint256 minTick)
        internal
        pure
        returns (Walk memory w)
    {
        w.supply = supply;
        w.k = k;
        w.reserve = reserve;
        w.minTick = minTick;
        w.r.supply = supply;
        w.r.proTick = NONE;
        if (supply == 0) {
            w.done = true;
            w.r.mode = MODE_NO_SUPPLY;
            w.r.fullFrom = MAX_TICKS;
        }
    }

    /// One non-empty tick m (price p, budget b), visited top-down; m >= minTick.
    function step(Walk memory w, uint256 m, uint256 p, uint256 b) internal pure {
        if (w.done) return;
        uint256 s = w.supply;
        uint256 a = w.a;
        if (a * w.k >= s * p) {
            // 1. the bids above m already cover S at p_m: between-tick price
            uint256 ps = Math.ceilDiv(a * w.k, s);
            _full(w, MODE_BETWEEN, ps, m + 1, a);
        } else if ((a + b) * w.k >= s * p) {
            // 2. tick m covers the rest: p* = p_m, tick m pro-rata
            _full(w, MODE_PRO_RATA, p, m + 1, a);
            Result memory r = w.r;
            uint256 cap = Math.mulDiv(b, w.k, p);
            uint256 qt = s - r.qAbove;
            if (cap < qt) qt = cap;
            uint256 rt = Math.mulDiv(qt, p, w.k, Math.Rounding.Ceil);
            r.proTick = m;
            r.qTick = qt;
            r.rTick = rt;
            r.bTick = b;
            r.sold = r.qAbove + qt;
            r.raised = a + rt;
        } else {
            w.a = a + b;
        }
    }

    /// After the last non-empty tick at or above minTick.
    function finish(Walk memory w) internal pure returns (Result memory) {
        if (!w.done) {
            uint256 a = w.a;
            if (a == 0) {
                w.done = true;
                w.r.mode = MODE_NO_DEMAND;
                w.r.fullFrom = MAX_TICKS;
            } else if (a * w.k >= w.supply * w.reserve) {
                _full(w, MODE_EXACT, Math.ceilDiv(a * w.k, w.supply), w.minTick, a);
            } else {
                _full(w, MODE_UNDER, w.reserve, w.minTick, a);
            }
        }
        return w.r;
    }

    function _full(Walk memory w, uint8 mode, uint256 price, uint256 fullFrom, uint256 a) private pure {
        w.done = true;
        Result memory r = w.r;
        r.mode = mode;
        r.price = price;
        r.fullFrom = fullFrom;
        r.aAbove = a;
        r.qAbove = Math.mulDiv(a, w.k, price);
        r.sold = r.qAbove;
        r.raised = a;
    }

    /// The whole clearing over per-tick budgets in memory (tests, vectors; the contract walks its storage).
    function clearTicks(uint256[] memory budgets, uint256 floor, uint256 delta, uint256 supply, uint256 k, uint256 reserve)
        internal
        pure
        returns (Result memory)
    {
        uint256 minTick = minTickFor(floor, delta, reserve);
        Walk memory w = startWalk(supply, k, reserve, minTick);
        for (uint256 i = budgets.length; i > minTick && !w.done; --i) {
            uint256 b = budgets[i - 1];
            if (b != 0) step(w, i - 1, tickPrice(floor, delta, i - 1), b);
        }
        return finish(w);
    }

    // ------------------------------------------------------------------ fills and lot shares (plan §3.5–3.6)

    /// A bid's fill: collateral q, USDC spent, USDC refunded (spent + refund == budget).
    function fill(Result memory r, uint256 tick, uint256 budget, uint256 k)
        internal
        pure
        returns (uint256 q, uint256 spent, uint256 refund)
    {
        uint8 m = r.mode;
        bool filling = m == MODE_PRO_RATA || m == MODE_BETWEEN || m == MODE_EXACT || m == MODE_UNDER;
        if (filling && m == MODE_PRO_RATA && tick == r.proTick) {
            q = Math.mulDiv(budget, r.qTick, r.bTick);
            spent = Math.mulDiv(budget, r.rTick, r.bTick, Math.Rounding.Ceil);
        } else if (filling && tick >= r.fullFrom) {
            q = Math.mulDiv(budget, k, r.price);
            spent = budget;
        }
        refund = budget - spent;
    }

    /// A lot's share by prefix floors over cumulative seized amounts: exact totals in any settlement order.
    function lotShare(uint256 cumPrev, uint256 cum, uint256 supply, uint256 sold, uint256 raised)
        internal
        pure
        returns (uint256 soldL, uint256 proceeds, uint256 returned)
    {
        uint256 seized = cum - cumPrev;
        if (sold == 0 || supply == 0) return (0, 0, seized);
        uint256 a = Math.mulDiv(cumPrev, sold, supply);
        uint256 b = Math.mulDiv(cum, sold, supply);
        soldL = b - a;
        proceeds = Math.mulDiv(b, raised, sold) - Math.mulDiv(a, raised, sold);
        returned = seized - soldL;
    }
}
