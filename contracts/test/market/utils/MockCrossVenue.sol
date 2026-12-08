// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {ICrossVenue} from "../../../src/interfaces/ICrossVenue.sol";
import {IGapguardMarket} from "../../../src/interfaces/IGapguardMarket.sol";
import {MockUSDC} from "../../../src/mocks/MockUSDC.sol";

/// Stand-in for F06's opening cross: records onEnlist, enlists and settles on request, and can try to re-enter the
/// market from onEnlist (reentrancy test).
contract MockCrossVenue is ICrossVenue {
    struct Call {
        address user;
        address asset;
        uint64 closureId;
        uint256 repay;
        uint256 seized;
    }

    IGapguardMarket public immutable market;
    MockUSDC public immutable usdc;
    Call[] public calls;
    bool public reenter;

    constructor(IGapguardMarket market_, MockUSDC usdc_) {
        market = market_;
        usdc = usdc_;
    }

    function setReenter(bool on) external {
        reenter = on;
    }

    function onEnlist(address user, address asset, uint64 closureId, uint256 repay, uint256 seized) external {
        require(msg.sender == address(market), "only market");
        calls.push(Call(user, asset, closureId, repay, seized));
        if (reenter) market.enlistToCross(user, asset);
    }

    function callCount() external view returns (uint256) {
        return calls.length;
    }

    function enlist(address user, address asset) external returns (IGapguardMarket.Lot memory) {
        return market.enlistToCross(user, asset);
    }

    /// Settle a lot: mint `proceeds` test USDC (the cross's buyers), return `collateralReturned`, and send the rest of
    /// the lot's collateral to `buyer` (sold in the cross).
    function settle(address user, address asset, uint256 proceeds, uint256 collateralReturned, address buyer) external {
        IGapguardMarket.Lot memory lot = market.lotOf(user, asset);
        usdc.mint(address(this), proceeds);
        usdc.approve(address(market), proceeds);
        IERC20(asset).approve(address(market), collateralReturned);
        if (lot.seized > collateralReturned) IERC20(asset).transfer(buyer, lot.seized - collateralReturned);
        market.settleFromCross(user, asset, proceeds, collateralReturned);
    }

    /// Settle with arbitrary arguments and no transfers out (for the checks).
    function settleRaw(address user, address asset, uint256 proceeds, uint256 collateralReturned) external {
        usdc.mint(address(this), proceeds);
        usdc.approve(address(market), proceeds);
        IERC20(asset).approve(address(market), collateralReturned);
        market.settleFromCross(user, asset, proceeds, collateralReturned);
    }
}
