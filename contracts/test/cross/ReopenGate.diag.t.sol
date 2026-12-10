// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {console2} from "forge-std/console2.sol";
import {AggregatorV3Interface} from "../../src/interfaces/AggregatorV3Interface.sol";
import {Phase, Quote} from "../../src/lib/Types.sol";
import {MarketFixture} from "../market/utils/MarketFixture.sol";

/// F06 amendment A1 diagnostic (ground truth before the reopen gate): what GapguardOracle returns for
/// liquidationPrice/quote in RESUMING before the feed's first post-resume round, and where the feed's updatedAt can be
/// read. Run: forge test --match-contract ReopenGateDiag -vv
contract ReopenGateDiag is MarketFixture {
    function _show(string memory label) internal view {
        Quote memory q = oracle.quote(address(tsla));
        (, int256 answer,, uint256 updatedAt,) = oracle.feedOf(address(tsla)).latestRoundData();
        console2.log(label);
        console2.log("  t, phase", block.timestamp, uint256(q.phase));
        console2.log("  quote.price, liquidationPrice", q.price, q.liquidationPrice);
        console2.log("  liquidationPrice(asset)", oracle.liquidationPrice(address(tsla)));
        console2.log("  quote.closureId, bandUpdatedAt, stale", q.closureId, q.bandUpdatedAt, q.stale ? 1 : 0);
        console2.log("  feed answer, feed updatedAt", uint256(answer), updatedAt);
        console2.log("  feed updatedAt >= resumeAt", updatedAt >= w.resumeAt ? 1 : 0);
    }

    function test_diag_reopen() public {
        // Friday close: the last pre-freeze round
        vm.warp(w.freezeStart - 60);
        _priceTsla(P_TSLA);
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 0);
        _show("FROZEN, freezeStart");

        vm.warp(w.resumeAt);
        _show("RESUMING at resumeAt, no post-resume round");
        assertEq(uint256(oracle.phase()), uint256(Phase.RESUMING));
        assertEq(oracle.liquidationPrice(address(tsla)), P_TSLA); // the frozen Friday price, unchanged
        (,,, uint256 u0,) = oracle.feedOf(address(tsla)).latestRoundData();
        assertLt(u0, w.resumeAt);

        vm.warp(w.resumeAt + 45);
        _priceTsla(P_TSLA * 90 / 100);
        _show("RESUMING after the first post-resume round (-10%)");
        (,,, uint256 u1,) = oracle.feedOf(address(tsla)).latestRoundData();
        assertGe(u1, w.resumeAt);
        assertEq(oracle.liquidationPrice(address(tsla)), P_TSLA * 90 / 100);

        // Quote carries the band's updatedAt, never the feed's; IGapguardOracle has no feed accessor, but the concrete
        // GapguardOracle's public mapping feedOf(asset) returns the AggregatorV3 feed (no F04 change needed).
        AggregatorV3Interface f = oracle.feedOf(address(tsla));
        assertEq(address(f), address(feedTsla));
    }
}
