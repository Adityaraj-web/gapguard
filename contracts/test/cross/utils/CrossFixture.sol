// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {OpeningCross} from "../../../src/cross/OpeningCross.sol";
import {CrossMath as CM} from "../../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../../src/interfaces/IOpeningCross.sol";
import {IBandRegistry} from "../../../src/interfaces/IBandRegistry.sol";
import {IGapguardMarket} from "../../../src/interfaces/IGapguardMarket.sol";
import {IGapguardOracle} from "../../../src/interfaces/IGapguardOracle.sol";
import {MockStock} from "../../mocks/MockStock.sol";
import {MarketFixture} from "../../market/utils/MarketFixture.sol";

/// MarketFixture (real BandRegistry, GapguardOracle, ReplayFeed, GapguardMarket) plus the real OpeningCross as the
/// market's venue, and helpers for the cross timeline of closure CID.
abstract contract CrossFixture is MarketFixture {
    OpeningCross cross;
    address carol = makeAddr("carol");
    address dave = makeAddr("dave");
    address bidder1 = makeAddr("bidder1");
    address bidder2 = makeAddr("bidder2");
    address bidder3 = makeAddr("bidder3");
    address dustBin = makeAddr("dustBin");

    function setUp() public virtual override {
        super.setUp();
        cross = new OpeningCross(
            IGapguardMarket(address(market)), IBandRegistry(address(reg)), IGapguardOracle(address(oracle)), usdc, dustBin
        );
        market.setCrossVenue(address(cross));
    }

    // ------------------------------------------------------------------ positions

    /// Deposit `amount` of `t` for `who` and borrow `pctBps` of the max debt at the current price (OPEN phase).
    function _position(address who, MockStock t, uint256 amount, uint256 pctBps) internal returns (uint256 debt) {
        _deposit(who, t, amount);
        uint256 p = oracle.price(address(t));
        uint256 cf = address(t) == address(tsla) ? pT.collateralFactor : pA.collateralFactor;
        debt = _maxDebt(amount, p, cf) * pctBps / 10_000;
        _borrow(who, debt);
    }

    // ------------------------------------------------------------------ timeline

    function _freezeWithBand() internal {
        vm.warp(w.freezeStart);
        _band(address(tsla), P_TSLA, LO, HI, FB, 0);
        _band(address(amzn), P_AMZN, P_AMZN * 92 / 100, P_AMZN * 104 / 100, P_AMZN * 88 / 100, 0);
    }

    /// Warp to resumeAt + 30 s and push the first post-resume rounds (TSLA at pctBps of P_TSLA, AMZN unchanged).
    function _reopen(uint256 pctBps) internal {
        vm.warp(w.resumeAt + 30);
        _priceTsla(P_TSLA * pctBps / 10_000);
        _priceAmzn(P_AMZN);
    }

    /// clearAt of the TSLA cross (from the current settleBuffer when the cross is not open yet).
    function _clearAt() internal view returns (uint64) {
        IOpeningCross.Cross memory c = cross.crossOf(address(tsla), CID);
        return c.opened ? c.clearAt : w.crossEndsAt - cross.settleBuffer();
    }

    // ------------------------------------------------------------------ cross helpers

    function _cx(address asset) internal view returns (IOpeningCross.Cross memory) {
        return cross.crossOf(asset, CID);
    }

    function _tickPrice(address asset, uint256 i) internal view returns (uint256) {
        IOpeningCross.Cross memory c = _cx(asset);
        return CM.tickPrice(c.floor, c.tickSize, i);
    }

    /// Bid on tick i of `asset` (the cross must be open, or the floor/ticks are taken from the first band).
    function _bid(address who, address asset, uint256 tick, uint256 budget) internal returns (uint256 id) {
        usdc.mint(who, budget);
        vm.startPrank(who);
        usdc.approve(address(cross), budget);
        id = cross.bid(asset, _priceFor(asset, tick), budget);
        vm.stopPrank();
    }

    /// The tick price; before the cross opens it is computed from the window's first band and the market config.
    function _priceFor(address asset, uint256 tick) internal view returns (uint256) {
        IOpeningCross.Cross memory c = _cx(asset);
        if (c.opened) return CM.tickPrice(c.floor, c.tickSize, tick);
        uint256 lo = reg.firstBandFor(asset, CID).lo;
        uint256 anchor = reg.firstBandFor(asset, CID).anchor;
        uint256 bonus = market.collateralConfig(asset).maxLiquidationBonus;
        return CM.tickPrice(CM.floorPrice(lo, bonus), CM.tickSize(anchor, cross.tickBps()), tick);
    }

    function _enlist(address user, address asset) internal {
        cross.enlist(user, asset);
    }

    function _claimAll(uint256 fromId, uint256 toId) internal {
        for (uint256 i = fromId; i <= toId; ++i) {
            if (cross.bidOf(i).status == 1) cross.claim(i);
        }
    }

    function _bal(address token, address who) internal view returns (uint256) {
        return IERC20(token).balanceOf(who);
    }
}
