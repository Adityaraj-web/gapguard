// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {CommonBase} from "forge-std/Base.sol";
import {StdCheats} from "forge-std/StdCheats.sol";
import {StdUtils} from "forge-std/StdUtils.sol";
import {BandRegistry} from "../../src/BandRegistry.sol";
import {ReplayFeed} from "../../src/ReplayFeed.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {GapguardMarket} from "../../src/market/GapguardMarket.sol";
import {MockUSDC} from "../../src/mocks/MockUSDC.sol";
import {BandUpdate, Quote, RiskLevel, Window} from "../../src/lib/Types.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {MockCrossVenue} from "../market/utils/MockCrossVenue.sol";
import {Reports} from "../utils/Reports.sol";

/// Drives GapguardMarket through every action, price moves, time moving forward across the closure phases, bands,
/// enlist/settle through two mock venues, and setCrossVenue (owner amendment). Calls the market refuses are not
/// caught: they revert, Forge counts them per action (show_metrics), and accepted = calls - reverts.
contract MarketHandler is CommonBase, StdCheats, StdUtils {
    GapguardMarket public market;
    MockUSDC public usdc;
    BandRegistry public reg;
    address public owner;
    address public forwarder;
    address public buyer = address(0xB0B);
    address public liquidator = address(0x11D);

    MockStock[] public stocks;
    ReplayFeed[] public feeds;
    uint256[] public basePrice;
    MockCrossVenue[] public venues;
    address[] public actors;
    Window[] public windows;

    uint256 public ghostBadDebt;
    bool public badDebtDecreased;
    mapping(bytes32 => uint256) public calls;

    constructor(
        GapguardMarket market_,
        MockUSDC usdc_,
        BandRegistry reg_,
        address owner_,
        address forwarder_,
        MockStock[] memory stocks_,
        ReplayFeed[] memory feeds_,
        uint256[] memory prices_,
        MockCrossVenue[] memory venues_,
        address[] memory actors_,
        Window[] memory windows_
    ) {
        market = market_;
        usdc = usdc_;
        reg = reg_;
        owner = owner_;
        forwarder = forwarder_;
        for (uint256 i; i < stocks_.length; ++i) {
            stocks.push(stocks_[i]);
            feeds.push(feeds_[i]);
            basePrice.push(prices_[i]);
        }
        for (uint256 i; i < venues_.length; ++i) {
            venues.push(venues_[i]);
        }
        for (uint256 i; i < actors_.length; ++i) {
            actors.push(actors_[i]);
        }
        for (uint256 i; i < windows_.length; ++i) {
            windows.push(windows_[i]);
        }
    }

    modifier track(bytes32 name) {
        ++calls[name];
        _;
        uint256 b = market.badDebt();
        if (b < ghostBadDebt) badDebtDecreased = true;
        ghostBadDebt = b;
    }

    function _actor(uint256 s) internal view returns (address) {
        return actors[s % actors.length];
    }

    /// The first actor from `s` on (cyclically) whose `kind` holds: 0 spare capacity, 1 debt, 2 HF < 1, 3 surplus;
    /// the seed's actor if none does.
    function _pick(uint256 s, uint8 kind) internal view returns (address) {
        for (uint256 k; k < actors.length; ++k) {
            address a = actors[(s + k) % actors.length];
            if (kind == 0 && _capacity(a) > 0) return a;
            if (kind == 1 && market.debtOf(a) > 0) return a;
            if (kind == 2 && market.debtOf(a) > 0 && market.healthFactor(a) < 1e18) return a;
            if (kind == 3 && market.surplusOf(a) > 0) return a;
        }
        return _actor(s);
    }

    function _stock(uint256 s) internal view returns (MockStock) {
        return stocks[s % stocks.length];
    }

    // ------------------------------------------------------------------ lenders

    function supply(uint256 who, uint256 amount) external track("supply") {
        address a = _actor(who);
        amount = bound(amount, 1, 1_000_000e6);
        usdc.mint(a, amount);
        vm.prank(a);
        usdc.approve(address(market), amount);
        vm.prank(a);
        market.supply(amount);
    }

    function withdraw(uint256 who, uint256 amount) external track("withdraw") {
        address a = _actor(who);
        amount = bound(amount, 1, market.supplyBalanceOf(a) + 1);
        vm.prank(a);
        market.withdraw(amount);
    }

    // ------------------------------------------------------------------ borrowers

    function deposit(uint256 who, uint256 asset, uint256 amount) external track("deposit") {
        address a = _actor(who);
        MockStock t = _stock(asset);
        amount = bound(amount, 1, 100e18);
        t.mint(a, amount);
        vm.prank(a);
        t.approve(address(market), amount);
        vm.prank(a);
        market.depositCollateral(address(t), amount);
    }

    function withdrawCollateral(uint256 who, uint256 asset, uint256 amount) external track("withdrawCollateral") {
        address a = _actor(who);
        MockStock t = _stock(asset);
        amount = bound(amount, 1, market.collateralOf(a, address(t)) + 1);
        vm.prank(a);
        market.withdrawCollateral(address(t), amount);
    }

    /// Composite: deposit, borrow 95-100% of capacity, then drop that asset's price by 1-60% of its current value.
    /// Only ordinary market calls; it makes liquidation, enlist, settle and bad debt reachable within one run.
    function openRiskyPosition(uint256 who, uint256 asset, uint256 amount, uint256 dropPct)
        external
        track("openRiskyPosition")
    {
        address a = _actor(who);
        uint256 i = asset % stocks.length;
        MockStock t = stocks[i];
        amount = bound(amount, 1e18, 50e18);
        t.mint(a, amount);
        vm.prank(a);
        t.approve(address(market), amount);
        vm.prank(a);
        market.depositCollateral(address(t), amount);
        uint256 cap = _capacity(a);
        uint256 avail = market.availableLiquidity();
        uint256 b = cap * bound(dropPct, 95, 100) / 100;
        if (b > avail) b = avail;
        if (b > 0) {
            vm.prank(a);
            market.borrow(b);
        }
        (, int256 p,,,) = feeds[i].latestRoundData();
        vm.prank(owner);
        feeds[i].push(p * int256(100 - bound(dropPct, 1, 60)) / 100);
    }

    /// Borrow 80-100% of the user's remaining capacity under the risk HF (so the market accepts most borrows and
    /// positions sit near HF 1, where price moves make them liquidatable), or a random amount 1 time in 8.
    function borrow(uint256 who, uint256 pct) external track("borrow") {
        address a = _pick(who, 0);
        uint256 cap = _capacity(a);
        uint256 amount = pct % 8 == 0 ? bound(pct, 1, 50_000e6) : cap * bound(pct, 80, 100) / 100;
        if (amount == 0) amount = 1;
        vm.prank(a);
        market.borrow(amount);
    }

    /// sum(collateral * borrowPrice * risk CF) / 1e24 - (debt + pending), in USDC units (F4 with DEBT_PRICE 1e8).
    function _capacity(address a) internal view returns (uint256) {
        uint256 v;
        for (uint256 i; i < stocks.length; ++i) {
            address t = address(stocks[i]);
            uint256 amt = market.collateralOf(a, t);
            if (amt == 0) continue;
            Quote memory q = market.oracle().quote(t);
            uint256 cf = market.collateralConfig(t).collateralFactor;
            if (q.riskLevel == RiskLevel.STRESS) cf = cf * market.stressCfMultiplierBps() / 10_000;
            if (q.riskLevel == RiskLevel.PAUSED) cf = 0;
            v += amt * q.borrowPrice * cf;
        }
        uint256 owed = market.debtOf(a) + market.pendingOf(a);
        uint256 lim = v / 1e24;
        return lim > owed ? lim - owed : 0;
    }

    function repay(uint256 who, uint256 forWhom, uint256 amount) external track("repay") {
        address a = _actor(who);
        address b = _pick(forWhom, 1);
        amount = bound(amount, 1, market.debtOf(b) + 1);
        usdc.mint(a, amount);
        vm.prank(a);
        usdc.approve(address(market), amount);
        vm.prank(a);
        market.repay(amount, b);
    }

    function withdrawSurplus(uint256 who) external track("withdrawSurplus") {
        vm.prank(_pick(who, 3));
        market.withdrawSurplus();
    }

    // ------------------------------------------------------------------ liquidation and cross

    function liquidate(uint256 who, uint256 asset, uint256 maxRepay) external track("liquidate") {
        maxRepay = bound(maxRepay, 1, 200_000e6);
        usdc.mint(liquidator, maxRepay);
        vm.prank(liquidator);
        usdc.approve(address(market), maxRepay);
        address user = _pick(who, 2); // before the prank: _pick's view calls would consume it
        address t = address(_stock(asset));
        vm.prank(liquidator);
        market.liquidate(user, t, maxRepay);
    }

    function enlist(uint256 who, uint256 asset) external track("enlist") {
        address v = market.crossVenue();
        if (v == address(0)) return;
        MockCrossVenue(v).enlist(_pick(who, 2), address(_stock(asset)));
    }

    function settle(uint256 who, uint256 asset, uint256 proceedsPct, uint256 returnPct) external track("settle") {
        address u = _actor(who);
        address t = address(_stock(asset));
        IGapguardMarket.Lot memory lot = market.lotOf(u, t);
        if (lot.venue == address(0)) return;
        uint256 proceeds = lot.repay * bound(proceedsPct, 0, 200) / 100;
        uint256 back = lot.seized * bound(returnPct, 0, 100) / 100;
        MockCrossVenue(lot.venue).settle(u, t, proceeds, back, buyer);
    }

    function setCrossVenue(uint256 which) external track("setCrossVenue") {
        vm.prank(owner);
        market.setCrossVenue(address(venues[which % venues.length]));
    }

    // ------------------------------------------------------------------ oracle and time

    function movePrice(uint256 asset, uint256 pct) external track("movePrice") {
        uint256 i = asset % stocks.length;
        vm.prank(owner); // ReplayFeed.push is owner-only (F04)
        feeds[i].push(int256(basePrice[i] * bound(pct, 5, 200) / 100));
    }

    /// Time only moves forward: to the next phase boundary of a window, or by up to 3 hours.
    function warp(uint256 seed) external track("warp") {
        uint256 t = block.timestamp;
        uint256 step = seed % 4;
        if (step == 3) {
            vm.warp(t + bound(seed, 1, 3 hours));
            return;
        }
        for (uint256 i; i < windows.length; ++i) {
            uint256 target =
                step == 0 ? windows[i].freezeStart : step == 1 ? windows[i].resumeAt : windows[i].crossEndsAt;
            if (target > t) {
                vm.warp(target);
                return;
            }
        }
        vm.warp(t + 1 hours);
    }

    /// A band for the current window (refused outside FROZEN/RESUMING or for bad values: caught).
    function band(uint256 asset, uint256 loPct, uint256 widthPct, uint8 mode) external track("band") {
        uint256 i = asset % stocks.length;
        uint64 cid;
        for (uint256 k; k < windows.length; ++k) {
            if (block.timestamp >= windows[k].freezeStart - 1 days && block.timestamp < windows[k].crossEndsAt) {
                cid = windows[k].closureId;
                break;
            }
        }
        if (cid == 0) return;
        uint256 anchor = basePrice[i];
        uint256 lo = anchor * bound(loPct, 50, 99) / 100;
        uint256 hi = lo + anchor * bound(widthPct, 1, 40) / 100;
        BandUpdate memory u = BandUpdate(address(stocks[i]), cid, anchor, lo, hi, lo * 9 / 10, mode % 2, 0, false);
        vm.prank(forwarder);
        reg.onReport("", Reports.band(Reports.RH_TESTNET_SELECTOR, uint64(block.timestamp), Reports.one(u)));
    }

    // ------------------------------------------------------------------ views for the invariants

    function actorCount() external view returns (uint256) {
        return actors.length;
    }

    function stockCount() external view returns (uint256) {
        return stocks.length;
    }

    function venueCount() external view returns (uint256) {
        return venues.length;
    }
}
