// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {CommonBase} from "forge-std/Base.sol";
import {StdCheats} from "forge-std/StdCheats.sol";
import {StdUtils} from "forge-std/StdUtils.sol";
import {BandRegistry} from "../../src/BandRegistry.sol";
import {ReplayFeed} from "../../src/ReplayFeed.sol";
import {OpeningCross} from "../../src/cross/OpeningCross.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {GapguardMarket} from "../../src/market/GapguardMarket.sol";
import {MockUSDC} from "../../src/mocks/MockUSDC.sol";
import {BandUpdate, Window} from "../../src/lib/Types.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {Reports} from "../utils/Reports.sol";

/// Drives OpeningCross and GapguardMarket together through two scheduled windows: positions, bands, price moves
/// (including backdated rounds), bids, top-ups, withdrawals, enlisting, clearing, settlement, claims, sweeps,
/// liquidations and forward-only time. Refused calls revert and are counted per action (show_metrics).
contract CrossHandler is CommonBase, StdCheats, StdUtils {
    GapguardMarket public market;
    OpeningCross public cross;
    MockUSDC public usdc;
    BandRegistry public reg;
    address public owner;
    address public forwarder;
    address public liquidator = address(0x11D);

    MockStock[] public stocks;
    ReplayFeed[] public feeds;
    uint256[] public basePrice;
    address[] public borrowers;
    address[] public bidders;
    Window[] public windows;

    uint256[] public bidIds;
    bytes32[] public crossIds;
    mapping(bytes32 => bool) internal _known;
    mapping(bytes32 => address) public assetOf;
    mapping(bytes32 => uint64) public closureOf;

    uint256 public ghostBadDebt;
    bool public badDebtDecreased;
    bool public bidBoundViolated; // X4: a claim paid above the limit or outside the A3 bound, or below p*
    mapping(bytes32 => uint256) public calls;
    uint256 public cleared;
    mapping(uint8 => uint256) public modeCount;
    uint256 public lotsEnlisted;

    struct Config {
        GapguardMarket market;
        OpeningCross cross;
        MockUSDC usdc;
        BandRegistry reg;
        address owner;
        address forwarder;
        MockStock[] stocks;
        ReplayFeed[] feeds;
        uint256[] prices;
        address[] borrowers;
        address[] bidders;
        Window[] windows;
    }

    constructor(Config memory cfg) {
        market = cfg.market;
        cross = cfg.cross;
        usdc = cfg.usdc;
        reg = cfg.reg;
        owner = cfg.owner;
        forwarder = cfg.forwarder;
        for (uint256 i; i < cfg.stocks.length; ++i) {
            stocks.push(cfg.stocks[i]);
            feeds.push(cfg.feeds[i]);
            basePrice.push(cfg.prices[i]);
        }
        for (uint256 i; i < cfg.borrowers.length; ++i) borrowers.push(cfg.borrowers[i]);
        for (uint256 i; i < cfg.bidders.length; ++i) bidders.push(cfg.bidders[i]);
        for (uint256 i; i < cfg.windows.length; ++i) windows.push(cfg.windows[i]);
    }

    modifier track(bytes32 name) {
        ++calls[name];
        _;
        uint256 b = market.badDebt();
        if (b < ghostBadDebt) badDebtDecreased = true;
        ghostBadDebt = b;
    }

    // ------------------------------------------------------------------ helpers

    function _stock(uint256 s) internal view returns (uint256 i, MockStock t) {
        i = s % stocks.length;
        t = stocks[i];
    }

    function _current() internal view returns (bool found, Window memory w) {
        return reg.currentWindow();
    }

    function _note(address asset, uint64 cid) internal {
        bytes32 id = cross.crossIdOf(cid, asset);
        if (_known[id] || !cross.crossOf(asset, cid).opened) return;
        _known[id] = true;
        crossIds.push(id);
        assetOf[id] = asset;
        closureOf[id] = cid;
    }

    function _pickLiquidatable(uint256 s) internal view returns (address) {
        for (uint256 k; k < borrowers.length; ++k) {
            address a = borrowers[(s + k) % borrowers.length];
            if (market.debtOf(a) > 0 && market.healthFactor(a) < 1e18) return a;
        }
        return borrowers[s % borrowers.length];
    }

    // ------------------------------------------------------------------ market side

    /// Deposit 1-50 tokens and borrow 90-100% of the capacity at the current price (accepted in OPEN only).
    function openPosition(uint256 who, uint256 asset, uint256 amount, uint256 pct) external track("openPosition") {
        address a = borrowers[who % borrowers.length];
        (uint256 i, MockStock t) = _stock(asset);
        amount = bound(amount, 1e18, 50e18);
        t.mint(a, amount);
        vm.prank(a);
        t.approve(address(market), amount);
        vm.prank(a);
        market.depositCollateral(address(t), amount);
        (, int256 p,,,) = feeds[i].latestRoundData();
        uint256 cf = market.collateralConfig(address(t)).collateralFactor;
        uint256 b = amount * uint256(p) * cf / 1e24 * bound(pct, 90, 100) / 100;
        if (b > market.availableLiquidity()) b = market.availableLiquidity();
        if (b == 0) return;
        vm.prank(a);
        market.borrow(b);
    }

    function liquidate(uint256 who, uint256 asset) external track("liquidate") {
        address user = _pickLiquidatable(who);
        (, MockStock t) = _stock(asset);
        usdc.mint(liquidator, 10_000_000e6);
        vm.prank(liquidator);
        usdc.approve(address(market), type(uint256).max);
        vm.prank(liquidator);
        market.liquidate(user, address(t), type(uint256).max);
    }

    function withdrawSurplus(uint256 who) external track("withdrawSurplus") {
        address a = borrowers[who % borrowers.length];
        vm.prank(a);
        market.withdrawSurplus();
    }

    // ------------------------------------------------------------------ oracle and time

    function movePrice(uint256 asset, uint256 pct) external track("movePrice") {
        (uint256 i,) = _stock(asset);
        vm.prank(owner);
        feeds[i].push(int256(basePrice[i] * bound(pct, 60, 115) / 100));
    }

    /// A round backdated to just before the current window's resumeAt (MODE_NOT_REOPENED path), 1 call in 16.
    function backdate(uint256 asset, uint256 seed) external track("backdate") {
        if (seed % 16 != 0) return;
        (bool found, Window memory w) = _current();
        if (!found || block.timestamp < w.resumeAt) return;
        (uint256 i,) = _stock(asset);
        vm.prank(owner);
        feeds[i].pushAt(int256(basePrice[i] * 90 / 100), w.resumeAt - 1);
    }

    function band(uint256 asset, uint256 loPct) external track("band") {
        _band(asset, loPct);
    }

    function _band(uint256 asset, uint256 loPct) internal {
        (bool found, Window memory w) = _current();
        if (!found) return;
        (uint256 i, MockStock t) = _stock(asset);
        uint256 anchor = basePrice[i];
        uint256 lo = anchor * bound(loPct, 80, 99) / 100;
        BandUpdate memory u = BandUpdate(address(t), w.closureId, anchor, lo, anchor * 105 / 100, lo * 9 / 10, 0, 0, false);
        vm.prank(forwarder);
        reg.onReport("", Reports.band(Reports.RH_TESTNET_SELECTOR, uint64(block.timestamp), Reports.one(u)));
    }

    /// Forward only, in phase order: to the next boundary after now (freezeStart, resumeAt + 1-120 s, clearAt,
    /// crossEndsAt of each window), or 1 call in 5 by up to 10 minutes.
    function warp(uint256 seed) external track("warp") {
        uint256 t = block.timestamp;
        if (seed % 5 == 4) {
            vm.warp(t + bound(seed, 1, 10 minutes));
            return;
        }
        uint256 buffer = cross.settleBuffer();
        for (uint256 i; i < windows.length; ++i) {
            Window memory w = windows[i];
            uint256[4] memory pts =
                [uint256(w.freezeStart), w.resumeAt + bound(seed >> 8, 1, 120), w.crossEndsAt - buffer, w.crossEndsAt];
            for (uint256 j; j < 4; ++j) {
                if (pts[j] > t) {
                    vm.warp(pts[j]);
                    return;
                }
            }
        }
        vm.warp(t + 1 hours);
    }

    // ------------------------------------------------------------------ cross side

    function bid(uint256 who, uint256 asset, uint256 tick, uint256 budget) external track("bid") {
        (bool found, Window memory w) = _current();
        if (!found) return;
        address b = bidders[who % bidders.length];
        (, MockStock t) = _stock(asset);
        IOpeningCross.Cross memory c = cross.crossOf(address(t), w.closureId);
        // ticks mostly near the floor and the market price, 1 in 3 anywhere (incl. above the top: clamped)
        tick = tick % 3 == 0 ? bound(tick >> 2, 0, 600) : bound(tick >> 2, 0, 80);
        uint256 price;
        if (c.opened) {
            price = CM.tickPrice(c.floor, c.tickSize, tick);
        } else {
            if (reg.firstBandFor(address(t), w.closureId).updatedAt == 0) _band(asset, tick);
            uint256 lo = reg.firstBandFor(address(t), w.closureId).lo;
            uint256 anchor = reg.firstBandFor(address(t), w.closureId).anchor;
            uint256 fl = CM.floorPrice(lo, market.collateralConfig(address(t)).maxLiquidationBonus);
            price = CM.tickPrice(fl, CM.tickSize(anchor, cross.tickBps()), tick);
        }
        // 10 USDC .. 9M USDC, log-spread so under-, exactly- and oversubscribed crosses all occur
        budget = 10e6 * 10 ** (budget % 6) * (1 + (budget >> 8) % 9);
        usdc.mint(b, budget);
        vm.prank(b);
        usdc.approve(address(cross), budget);
        vm.prank(b);
        uint256 id = cross.bid(address(t), price, budget);
        bidIds.push(id);
        _note(address(t), w.closureId);
    }

    function topUp(uint256 which, uint256 extra) external track("topUp") {
        if (bidIds.length == 0) return;
        uint256 id = bidIds[which % bidIds.length];
        address b = cross.bidOf(id).bidder;
        extra = bound(extra, 1, 100_000e6);
        usdc.mint(b, extra);
        vm.prank(b);
        usdc.approve(address(cross), extra);
        vm.prank(b);
        cross.topUp(id, extra);
    }

    function withdrawBid(uint256 which) external track("withdrawBid") {
        if (bidIds.length == 0) return;
        uint256 id = bidIds[which % bidIds.length];
        vm.prank(cross.bidOf(id).bidder);
        cross.withdraw(id);
    }

    /// In RESUMING, push a post-resume round (70-100% of the base price) unless the feed has reopened; 1 call in 4
    /// leaves it closed so the PriceNotReopened paths stay reachable.
    function _maybeReopen(uint256 asset, uint256 seed) internal {
        (bool found, Window memory w) = _current();
        if (!found || block.timestamp < w.resumeAt || seed % 4 == 0) return;
        (uint256 i, MockStock t) = _stock(asset);
        (bool ok,) = cross.reopened(address(t), w.resumeAt);
        if (ok) return;
        vm.prank(owner);
        feeds[i].push(int256(basePrice[i] * bound(seed >> 8, 70, 100) / 100));
    }

    function enlist(uint256 who, uint256 asset) external track("enlist") {
        _maybeReopen(asset, who);
        (bool found, Window memory w) = _current();
        (, MockStock t) = _stock(asset);
        cross.enlist(_pickLiquidatable(who), address(t));
        ++lotsEnlisted;
        if (found) _note(address(t), w.closureId);
    }

    function enlistMany(uint256 asset, uint256 seed) external track("enlistMany") {
        _maybeReopen(asset, seed);
        (bool found, Window memory w) = _current();
        (, MockStock t) = _stock(asset);
        (uint256 n,) = cross.enlistMany(borrowers, address(t));
        lotsEnlisted += n;
        if (found) _note(address(t), w.closureId);
    }

    /// Inside RESUMING with an open cross: 3 calls in 4 first reopen the feed and enlist every borrower (the
    /// keeper's job), then move forward to clearAt (forward-only time) and clear.
    function clear(uint256 asset, uint256 seed) external track("clear") {
        (, MockStock t) = _stock(asset);
        (bool found, Window memory w) = _current();
        if (found) {
            IOpeningCross.Cross memory c = cross.crossOf(address(t), w.closureId);
            if (c.opened && block.timestamp < c.clearAt && block.timestamp >= w.resumeAt) {
                if (seed % 4 != 0) {
                    _maybeReopen(asset, seed | 1);
                    (bool ok,) = cross.reopened(address(t), w.resumeAt);
                    if (ok) {
                        (uint256 n,) = cross.enlistMany(borrowers, address(t));
                        lotsEnlisted += n;
                    }
                }
                vm.warp(c.clearAt);
            }
        }
        cross.clear(address(t));
        ++cleared;
        ++modeCount[cross.crossOf(address(t), w.closureId).result.mode];
    }

    function settle(uint256 which, uint256 start, uint256 count) external track("settle") {
        if (crossIds.length == 0) return;
        bytes32 id = crossIds[which % crossIds.length];
        cross.settleLots(assetOf[id], closureOf[id], bound(start, 0, 8), bound(count, 1, 64));
        if (cross.crossOf(assetOf[id], closureOf[id]).result.mode == CM.MODE_EXPIRED) ++modeCount[CM.MODE_EXPIRED];
    }

    function claim(uint256 which) external track("claim") {
        if (bidIds.length == 0) return;
        uint256 id = bidIds[which % bidIds.length];
        IOpeningCross.Bid memory b = cross.bidOf(id);
        (uint256 q, uint256 spent, uint256 refund) = cross.previewClaim(id);
        cross.claim(id);
        IOpeningCross.Cross memory c = cross.crossOf(assetOf[b.crossId], closureOf[b.crossId]);
        uint256 lim = CM.tickPrice(c.floor, c.tickSize, b.tick);
        if (spent + refund != b.budget || spent > b.budget) bidBoundViolated = true;
        if (spent > 0) {
            uint256 p = c.result.price;
            if (lim < p || p < c.reserve || p < c.floor) bidBoundViolated = true;
            if (spent * c.k < q * p) bidBoundViolated = true;
            if (spent * c.k > q * lim + p + 2 * c.k) bidBoundViolated = true;
        }
    }

    function sweep(uint256 which) external track("sweep") {
        if (crossIds.length == 0) return;
        bytes32 id = crossIds[which % crossIds.length];
        cross.sweepDust(assetOf[id], closureOf[id]);
    }

    // ------------------------------------------------------------------ views

    function stockCount() external view returns (uint256) {
        return stocks.length;
    }

    function borrowerCount() external view returns (uint256) {
        return borrowers.length;
    }

    function bidCount() external view returns (uint256) {
        return bidIds.length;
    }

    function crossCount() external view returns (uint256) {
        return crossIds.length;
    }
}
