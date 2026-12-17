// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {DemoBase} from "./DemoBase.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {GapguardMarket} from "../src/market/GapguardMarket.sol";
import {OpeningCross} from "../src/cross/OpeningCross.sol";
import {ReplayFeed} from "../src/ReplayFeed.sol";
import {MockUSDC} from "../src/mocks/MockUSDC.sol";

/// F09 T4 runner steps (docs/specs/F09-plan.md §6), one function per step; `gg demo run` calls them with
///   forge script script/Demo.s.sol --sig "<step>(…)" … [--broadcast]
/// Bid prices and budgets come from gapguard.demo.predict (F08 pool-arbitrage demand); nothing here chooses them.
/// MockUSDC is the open-mint test token (D-010): bidders and the liquidator mint what they spend.
contract Demo is DemoBase {
    struct Ctx {
        GapguardMarket market;
        OpeningCross cross;
        MockUSDC usdc;
        address tsla;
        address amzn;
    }

    function _ctx(string memory network) internal view returns (Ctx memory c) {
        _guard(network);
        string memory d = _deployments(network);
        c = Ctx(GapguardMarket(_contract(d, "GapguardMarket")), OpeningCross(_contract(d, "OpeningCross")),
            MockUSDC(_contract(d, "MockUSDC")), _addr(d, ".stocks.TSLA"), _addr(d, ".stocks.AMZN"));
    }

    /// Deployer: a ReplayFeed round at the current block time (anchor before seeding; P_r at resume).
    function push(string memory network, string memory ticker, int256 price) external {
        _guard(network);
        ReplayFeed f = ReplayFeed(_contract(_deployments(network), string.concat("Feed", ticker)));
        vm.broadcast(msg.sender);
        f.push(price);
    }

    /// FROZEN feature: place a bid and withdraw it again (withdrawable until resumeAt).
    function frozenBid(string memory network, address bidder, address asset, uint256 price, uint256 budget) external {
        Ctx memory c = _ctx(network);
        uint256 id = c.cross.nextBidId();
        vm.startBroadcast(bidder);
        c.usdc.mint(bidder, budget);
        c.usdc.approve(address(c.cross), budget);
        c.cross.bid(asset, price, budget);
        c.cross.withdraw(id);
        vm.stopBroadcast();
    }

    /// Demand bids (placed between resumeAt and clearAt, E2).
    function bids(string memory network, address bidder, address asset, uint256[] memory prices, uint256[] memory budgets)
        external
    {
        Ctx memory c = _ctx(network);
        require(prices.length == budgets.length && prices.length > 0, "Demo: bad bids");
        uint256 total;
        for (uint256 i; i < budgets.length; ++i) {
            total += budgets[i];
        }
        vm.startBroadcast(bidder);
        c.usdc.mint(bidder, total);
        c.usdc.approve(address(c.cross), total);
        for (uint256 i; i < prices.length; ++i) {
            c.cross.bid(asset, prices[i], budgets[i]);
        }
        vm.stopBroadcast();
    }

    function claims(string memory network, address bidder, uint256[] memory ids) external {
        Ctx memory c = _ctx(network);
        vm.startBroadcast(bidder);
        for (uint256 i; i < ids.length; ++i) {
            c.cross.claim(ids[i]);
        }
        vm.stopBroadcast();
    }

    function withdrawSurplus(string memory network, address[] memory users) external {
        Ctx memory c = _ctx(network);
        for (uint256 i; i < users.length; ++i) {
            if (c.market.surplusOf(users[i]) == 0) continue;
            vm.broadcast(users[i]);
            c.market.withdrawSurplus();
        }
    }

    function sweepDust(string memory network, address asset, uint64 closureId) external {
        Ctx memory c = _ctx(network);
        vm.broadcast(msg.sender);
        c.cross.sweepDust(asset, closureId);
    }

    /// After crossEndsAt: the normal path (Aave-mirror liquidation, maxRepay = max) for one position.
    function liquidate(string memory network, address liquidator, address user, address asset) external {
        Ctx memory c = _ctx(network);
        uint256 debt = c.market.debtOf(user);
        vm.startBroadcast(liquidator);
        c.usdc.mint(liquidator, debt);
        c.usdc.approve(address(c.market), debt);
        c.market.liquidate(user, asset, type(uint256).max);
        vm.stopBroadcast();
    }

    /// Between scenarios (Q8): positions are closed and every stock token goes back to the deployer.
    function reset(string memory network, address[] memory borrowers, address[] memory holders) external {
        resetAs(network, msg.sender, borrowers, holders);
    }

    function resetAs(string memory network, address deployer, address[] memory borrowers, address[] memory holders)
        public
    {
        Ctx memory c = _ctx(network);
        require(c.market.openLots() == 0 && c.market.totalPending() == 0, "Demo: open lots: settle the cross first");
        for (uint256 i; i < borrowers.length; ++i) {
            address u = borrowers[i];
            uint256 debt = c.market.debtOf(u);
            vm.startBroadcast(u);
            if (debt > 0) {
                uint256 bal = c.usdc.balanceOf(u);
                if (bal < debt) c.usdc.mint(u, debt - bal);
                c.usdc.approve(address(c.market), debt);
                c.market.repay(debt, u);
            }
            if (c.market.surplusOf(u) > 0) c.market.withdrawSurplus();
            _out(c, u, c.tsla, deployer);
            _out(c, u, c.amzn, deployer);
            vm.stopBroadcast();
        }
        for (uint256 i; i < holders.length; ++i) {
            vm.startBroadcast(holders[i]);
            _give(c.tsla, deployer, holders[i]);
            _give(c.amzn, deployer, holders[i]);
            vm.stopBroadcast();
        }
    }

    function _out(Ctx memory c, address u, address asset, address deployer) internal {
        uint256 col = c.market.collateralOf(u, asset);
        if (col > 0) c.market.withdrawCollateral(asset, col);
        _give(asset, deployer, u);
    }

    function _give(address asset, address to, address from) internal {
        uint256 b = IERC20(asset).balanceOf(from);
        if (b > 0) IERC20(asset).transfer(to, b);
    }
}
