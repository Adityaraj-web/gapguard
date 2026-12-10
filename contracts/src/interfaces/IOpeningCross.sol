// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {CrossMath} from "../cross/CrossMath.sol";

/// @notice The opening cross (F06): one single-shot uniform-price batch per (closure, collateral asset), for the
///         dashboard (F10), the keeper (F07, CrossKeeper) and the backtest (F08). docs/specs/F06-plan.md §3, §8.
interface IOpeningCross {
    /// A cross: the snapshot taken when it opens (first band of the window, market config, owner parameters) and,
    /// after clear() or expiry, the result. Prices have 8 decimals; k = 10^(cDec + 8 − uDec).
    struct Cross {
        bool opened;
        address asset;
        uint64 closureId;
        uint64 resumeAt;
        uint64 clearAt;
        uint64 crossEndsAt;
        uint256 anchor;
        uint256 lo;
        uint256 maxBonus;
        uint256 floor;
        uint256 tickSize;
        uint256 k;
        uint256 maxBids;
        uint256 maxLots;
        uint256 minBidBudget;
        // book and lots
        uint256 activeBids; // placed and not withdrawn
        uint256 unclaimedBids; // active and not yet claimed
        uint256 supply; // Σ lot.seized
        uint256 unsettledLots;
        // clearing (result.mode == MODE_NONE until cleared or expired)
        uint256 oraclePrice; // P read in clear() (0 when not read)
        uint256 reserve;
        CrossMath.Result result;
        // pull-side accounting
        uint256 claimedCollateral; // Σ q paid to bidders
        uint256 claimedSpent; // Σ spent by claimed bidders
        uint256 paidToLots; // Σ proceeds sent to the market
        uint256 returnedToLots; // Σ collateral returned to the market
        bool swept;
    }

    /// status: 1 active, 2 withdrawn, 3 claimed
    struct Bid {
        bytes32 crossId;
        address bidder;
        uint16 tick;
        uint8 status;
        uint256 budget;
    }

    struct Lot {
        address user;
        uint256 repay;
        uint256 seized;
        uint256 cumSeized;
        bool settled;
    }

    /// EnlistSkipped reasons
    /// 1 PriceNotReopened, 2 LotCap, 3 AlreadyEnlisted, 4 NoCollateral, 5 NoDebt, 6 Healthy

    event CrossOpened(
        bytes32 indexed crossId,
        address indexed asset,
        uint64 indexed closureId,
        uint256 anchor,
        uint256 lo,
        uint256 maxBonus,
        uint256 floor,
        uint256 tickSize,
        uint64 clearAt,
        uint64 crossEndsAt
    );
    event BidPlaced(
        bytes32 indexed crossId, uint256 indexed bidId, address indexed bidder, uint256 tick, uint256 price, uint256 budget
    );
    event BidToppedUp(uint256 indexed bidId, uint256 extra, uint256 budget);
    event BidWithdrawn(uint256 indexed bidId, uint256 budget);
    event LotEnlisted(
        bytes32 indexed crossId,
        uint256 indexed lotIndex,
        address indexed user,
        uint256 repay,
        uint256 seized,
        uint256 protocolFee,
        uint256 cumSeized
    );
    event EnlistSkipped(bytes32 indexed crossId, address indexed user, uint8 reason);
    event Cleared(
        bytes32 indexed crossId, CrossMath.Result result, uint256 floor, uint256 oraclePrice, uint256 reserve
    );
    event Expired(bytes32 indexed crossId);
    event LotSettled(
        bytes32 indexed crossId, uint256 indexed lotIndex, address indexed user, uint256 sold, uint256 proceeds, uint256 returned
    );
    event Claimed(uint256 indexed bidId, address indexed bidder, uint256 collateral, uint256 spent, uint256 refund);
    event DustSwept(bytes32 indexed crossId, uint256 usdc, uint256 collateral, address to);
    event TickBpsSet(uint256 tickBps);
    event SettleBufferSet(uint64 settleBuffer);
    event CapsSet(uint256 maxBids, uint256 maxLots);
    event MinBidBudgetSet(uint256 minBidBudget);
    event FeeRecipientSet(address recipient);

    error NoBand(address asset, uint64 closureId);
    error NotAsset(address asset);
    error NoWindow();
    error BudgetTooSmall(uint256 budget, uint256 minBudget);
    error BidCapReached(uint256 cap);
    error LotCapReached(uint256 cap);
    error BiddingClosed();
    error WithdrawClosed();
    error EnlistClosed();
    error PriceNotReopened(address asset, uint256 updatedAt, uint64 resumeAt);
    error ClearTooEarly(uint64 clearAt);
    error AlreadyCleared();
    error CrossNotOpen();
    error NotSettleable();
    error NotBidder();
    error BadBidStatus(uint8 status);
    error NotMarket();
    error UnexpectedEnlist();
    error BadEnlistTransfer(uint256 received, uint256 seized);
    error BadBatch(uint256 size);
    error OutstandingClaims(uint256 bids, uint256 lots);
    error BadParams();
    error ZeroAddress();

    function bid(address asset, uint256 maxPrice, uint256 budget) external returns (uint256 bidId);
    function topUp(uint256 bidId, uint256 extra) external;
    function withdraw(uint256 bidId) external;
    function enlist(address user, address asset) external;
    function enlistMany(address[] calldata users, address asset) external returns (uint256 enlisted, uint256 skipped);
    function clear(address asset) external;
    function settleLots(address asset, uint64 closureId, uint256 start, uint256 count) external returns (uint256 settled);
    function claim(uint256 bidId) external;
    function sweepDust(address asset, uint64 closureId) external;

    function crossIdOf(uint64 closureId, address asset) external pure returns (bytes32);
    function crossOf(address asset, uint64 closureId) external view returns (Cross memory);
    function bidOf(uint256 bidId) external view returns (Bid memory);
    function lotCount(address asset, uint64 closureId) external view returns (uint256);
    function lotAt(address asset, uint64 closureId, uint256 i) external view returns (Lot memory);
    function tickBudget(bytes32 crossId, uint256 tick) external view returns (uint256);
    function tickBidCount(bytes32 crossId, uint256 tick) external view returns (uint256);
    function previewClaim(uint256 bidId) external view returns (uint256 collateral, uint256 spent, uint256 refund);
    function previewLot(address asset, uint64 closureId, uint256 i)
        external
        view
        returns (uint256 sold, uint256 proceeds, uint256 returned);
    function reopened(address asset, uint64 resumeAt) external view returns (bool ok, uint256 updatedAt);
}
