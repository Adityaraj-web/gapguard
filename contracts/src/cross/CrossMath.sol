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
        revert("F06: CrossMath not implemented");
    }

    /// floor = ⌈lo · (1 − (maxBonus − 1))⌉ = ⌈lo · (20_000 − maxBonus) / 10_000⌉, maxBonus in BPS above 10,000.
    function floorPrice(uint256 lo, uint256 maxBonus) internal pure returns (uint256) {
        revert("F06: CrossMath not implemented");
    }

    /// reserve = max(floor, ⌈P · 10_000 / maxBonus⌉): Aave's max-bonus price at the reopened oracle price (D-022).
    function reservePrice(uint256 floor, uint256 p, uint256 maxBonus) internal pure returns (uint256) {
        revert("F06: CrossMath not implemented");
    }

    /// Δ = ⌊anchor · tickBps / 10_000⌋, > 0.
    function tickSize(uint256 anchor, uint256 tickBps) internal pure returns (uint256 d) {
        revert("F06: CrossMath not implemented");
    }

    function tickPrice(uint256 floor, uint256 delta, uint256 i) internal pure returns (uint256) {
        revert("F06: CrossMath not implemented");
    }

    /// The tick of a limit price: below the floor reverts; at or above the top tick clamps to 511; else exact.
    function priceToTick(uint256 floor, uint256 delta, uint256 maxPrice) internal pure returns (uint256) {
        revert("F06: CrossMath not implemented");
    }

    /// The lowest tick whose price is >= reserve (MAX_TICKS if none).
    function minTickFor(uint256 floor, uint256 delta, uint256 reserve) internal pure returns (uint256) {
        revert("F06: CrossMath not implemented");
    }

    // ------------------------------------------------------------------ clearing walk (plan §3.5)

    function startWalk(uint256 supply, uint256 k, uint256 reserve, uint256 minTick)
        internal
        pure
        returns (Walk memory w)
    {
        revert("F06: CrossMath not implemented");
    }

    /// One non-empty tick m (price p, budget b), visited top-down; m >= minTick.
    function step(Walk memory w, uint256 m, uint256 p, uint256 b) internal pure {
        revert("F06: CrossMath not implemented");
    }

    /// After the last non-empty tick at or above minTick.
    function finish(Walk memory w) internal pure returns (Result memory) {
        revert("F06: CrossMath not implemented");
    }

    function _full(Walk memory w, uint8 mode, uint256 price, uint256 fullFrom, uint256 a) private pure {
        revert("F06: CrossMath not implemented");
    }

    /// The whole clearing over per-tick budgets in memory (tests, vectors; the contract walks its storage).
    function clearTicks(uint256[] memory budgets, uint256 floor, uint256 delta, uint256 supply, uint256 k, uint256 reserve)
        internal
        pure
        returns (Result memory)
    {
        revert("F06: CrossMath not implemented");
    }

    // ------------------------------------------------------------------ fills and lot shares (plan §3.5–3.6)

    /// A bid's fill: collateral q, USDC spent, USDC refunded (spent + refund == budget).
    function fill(Result memory r, uint256 tick, uint256 budget, uint256 k)
        internal
        pure
        returns (uint256 q, uint256 spent, uint256 refund)
    {
        revert("F06: CrossMath not implemented");
    }

    /// A lot's share by prefix floors over cumulative seized amounts: exact totals in any settlement order.
    function lotShare(uint256 cumPrev, uint256 cum, uint256 supply, uint256 sold, uint256 raised)
        internal
        pure
        returns (uint256 soldL, uint256 proceeds, uint256 returned)
    {
        revert("F06: CrossMath not implemented");
    }
}
