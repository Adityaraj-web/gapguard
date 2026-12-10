// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {AggregatorV3Interface} from "../interfaces/AggregatorV3Interface.sol";
import {IBandRegistry} from "../interfaces/IBandRegistry.sol";
import {ICrossVenue} from "../interfaces/ICrossVenue.sol";
import {IGapguardMarket} from "../interfaces/IGapguardMarket.sol";
import {IGapguardOracle} from "../interfaces/IGapguardOracle.sol";
import {IOpeningCross} from "../interfaces/IOpeningCross.sol";
import {Band, Window} from "../lib/Types.sol";
import {CrossMath as CM} from "./CrossMath.sol";

/// GapguardOracle's public feed mapping (F04 C3), read for the reopen gate (F06 amendment A1). Not part of
/// IGapguardOracle; no F04 change.
interface IFeedSource {
    function feedOf(address asset) external view returns (AggregatorV3Interface);
}

/// @title OpeningCross — single-shot uniform-price batch for reopen liquidations (F06, D-016 as amended by D-022)
/// @notice One cross per (closure, collateral asset), crossId = keccak256(abi.encode(closureId, asset)).
///         Timeline (F04 schedule): freezeStart → resumeAt: bid, top up, withdraw. resumeAt → clearAt
///         (= crossEndsAt − settleBuffer): bid, top up, enlist (once the feed has reopened). clearAt → crossEndsAt:
///         clear() once, by anyone. Afterwards: settleLots, claim, sweepDust. A cross nobody clears before
///         crossEndsAt expires: full refunds, every lot returned in full.
///         The floor and tick ladder come from the window's first band (BandRegistry.firstBandFor); the clearing
///         reserve max(floor, P / maxBonus) uses the oracle's liquidation price P read inside clear(). No protocol
///         fee is charged (D-022). Bidders' USDC and enlisted collateral are held here until claimed or settled.
/// @dev Every state-changing external function is nonReentrant except onEnlist, which is reachable only from the
///      market while enlist() holds the guard and the expected (cross, user, asset) key is set.
contract OpeningCross is IOpeningCross, ICrossVenue, Ownable, ReentrancyGuard {
    using SafeERC20 for IERC20;

    uint256 public constant MAX_BIDS_CAP = 256;
    uint256 public constant MAX_LOTS_CAP = 64;
    uint256 public constant MAX_ENLIST_BATCH = 32;
    // tick arrays below are uint256[512] = CrossMath.MAX_TICKS (a library constant is not a constant expression here)

    uint8 internal constant ACTIVE = 1;
    uint8 internal constant WITHDRAWN = 2;
    uint8 internal constant CLAIMED = 3;

    uint8 public constant SKIP_PRICE_NOT_REOPENED = 1;
    uint8 public constant SKIP_LOT_CAP = 2;
    uint8 public constant SKIP_ALREADY_ENLISTED = 3;
    uint8 public constant SKIP_NO_COLLATERAL = 4;
    uint8 public constant SKIP_NO_DEBT = 5;
    uint8 public constant SKIP_HEALTHY = 6;

    IGapguardMarket public immutable market;
    IBandRegistry public immutable registry;
    IGapguardOracle public immutable oracle;
    IERC20 public immutable usdc;
    uint8 public immutable usdcDecimals;

    address public feeRecipient;
    uint256 public tickBps = 10;
    uint64 public settleBuffer = 600;
    uint256 public maxBidsPerCross = MAX_BIDS_CAP;
    uint256 public maxLotsPerCross = MAX_LOTS_CAP;
    uint256 public minBidBudget;

    mapping(bytes32 crossId => Cross) internal _crosses;
    mapping(bytes32 crossId => uint256[512]) internal _tickBudget;
    mapping(bytes32 crossId => uint256[512]) internal _tickBids;
    mapping(bytes32 crossId => uint256[2]) internal _bitmap;
    mapping(bytes32 crossId => Lot[]) internal _lots;
    mapping(uint256 bidId => Bid) internal _bids;
    uint256 public nextBidId = 1;

    bytes32 internal _expect; // keccak256(crossId, user, asset) while enlist() waits for onEnlist

    constructor(
        IGapguardMarket market_,
        IBandRegistry registry_,
        IGapguardOracle oracle_,
        IERC20 usdc_,
        address feeRecipient_
    ) Ownable(msg.sender) {
        if (
            address(market_) == address(0) || address(registry_) == address(0) || address(oracle_) == address(0)
                || address(usdc_) == address(0) || feeRecipient_ == address(0)
        ) revert ZeroAddress();
        market = market_;
        registry = registry_;
        oracle = oracle_;
        usdc = usdc_;
        usdcDecimals = IERC20Metadata(address(usdc_)).decimals();
        feeRecipient = feeRecipient_;
        minBidBudget = 10 * 10 ** usdcDecimals; // 10 USDC (Q8; MockUSDC's open mint makes it no anti-spam on testnet)
        emit FeeRecipientSet(feeRecipient_);
        emit MinBidBudgetSet(minBidBudget);
    }

    // ------------------------------------------------------------------ owner (affects crosses opened later)

    function setTickBps(uint256 bps) external onlyOwner nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    function setSettleBuffer(uint64 buffer) external onlyOwner nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    function setCaps(uint256 maxBids, uint256 maxLots) external onlyOwner nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    function setMinBidBudget(uint256 amount) external onlyOwner nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    function setFeeRecipient(address recipient) external onlyOwner nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    // ------------------------------------------------------------------ bidders

    /// @notice Escrow `budget` USDC at limit `maxPrice` (8 decimals): below the floor reverts, at or above the top tick
    ///         clamps to it, otherwise it must sit on a tick. Open from freezeStart until clearAt.
    function bid(address asset, uint256 maxPrice, uint256 budget) external nonReentrant returns (uint256 bidId) {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice Add `extra` USDC to an active bid on the same tick, until clearAt.
    function topUp(uint256 bidId, uint256 extra) external nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice Withdraw an active bid in full. Only while FROZEN (bids lock at resumeAt).
    function withdraw(uint256 bidId) external nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice Pay a bid's fill (collateral) and refund (USDC) to its bidder, once the cross is cleared or expired.
    ///         Anyone may trigger it; the tokens always go to the bidder.
    function claim(uint256 bidId) external nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    // ------------------------------------------------------------------ enlisting (RESUMING, before clearAt)

    /// @notice Enlist `user`'s `asset` collateral: the market moves the Aave-mirror seize amount here and marks the
    ///         repay amount as pending debt. Reverts PriceNotReopened until the asset's feed has a round at or after
    ///         resumeAt (A1).
    function enlist(address user, address asset) external nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice Enlist up to 32 users; ineligible users are skipped with EnlistSkipped(reason), never reverted.
    function enlistMany(address[] calldata users, address asset)
        external
        nonReentrant
        returns (uint256 enlisted, uint256 skipped)
    {
        revert("F06: OpeningCross not implemented");
    }

    /// @inheritdoc ICrossVenue
    /// @dev Reached only from market.enlistToCross while enlist() holds the guard: records the lot.
    function onEnlist(address user, address asset, uint64 closureId, uint256 repay, uint256 seized) external {
        revert("F06: OpeningCross not implemented");
    }

    // ------------------------------------------------------------------ clearing and settlement

    /// @notice Clear the current window's cross for `asset`, once, at or after clearAt (before crossEndsAt).
    function clear(address asset) external nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice Settle lots [start, start + count) of a cleared or expired cross with the market (already-settled lots
    ///         are skipped). Proceeds repay pending debt first, surplus goes to the borrower, unsold collateral returns.
    function settleLots(address asset, uint64 closureId, uint256 start, uint256 count)
        external
        nonReentrant
        returns (uint256 settled)
    {
        revert("F06: OpeningCross not implemented");
    }

    /// One lot: effects first, then the market pulls the proceeds and the returned collateral (settleFromCross).
    function _settleOne(bytes32 id, Cross storage c, address asset, uint256 i) internal returns (bool) {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice Send the rounding dust of a finished cross (every bid claimed, every lot settled) to feeRecipient.
    function sweepDust(address asset, uint64 closureId) external nonReentrant {
        revert("F06: OpeningCross not implemented");
    }

    // ------------------------------------------------------------------ views

    function crossIdOf(uint64 closureId, address asset) public pure returns (bytes32) {
        revert("F06: OpeningCross not implemented");
    }

    function crossOf(address asset, uint64 closureId) external view returns (Cross memory c) {
        revert("F06: OpeningCross not implemented");
    }

    function bidOf(uint256 bidId) external view returns (Bid memory) {
        revert("F06: OpeningCross not implemented");
    }

    function lotCount(address asset, uint64 closureId) external view returns (uint256) {
        revert("F06: OpeningCross not implemented");
    }

    function lotAt(address asset, uint64 closureId, uint256 i) external view returns (Lot memory) {
        revert("F06: OpeningCross not implemented");
    }

    function tickBudget(bytes32 crossId, uint256 tick) external view returns (uint256) {
        revert("F06: OpeningCross not implemented");
    }

    function tickBidCount(bytes32 crossId, uint256 tick) external view returns (uint256) {
        revert("F06: OpeningCross not implemented");
    }

    function bitmapOf(bytes32 crossId) external view returns (uint256, uint256) {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice What claim(bidId) would pay now (all zero before the cross is cleared or expired).
    function previewClaim(uint256 bidId) external view returns (uint256 collateral, uint256 spent, uint256 refund) {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice What settleLots would send for lot i now (all zero before the cross is cleared or expired).
    function previewLot(address asset, uint64 closureId, uint256 i)
        external
        view
        returns (uint256 sold, uint256 proceeds, uint256 returned)
    {
        revert("F06: OpeningCross not implemented");
    }

    /// @notice The reopen gate (A1): the asset's feed has a round with updatedAt >= resumeAt. Before that,
    ///         GapguardOracle's liquidationPrice in RESUMING is still the frozen pre-closure answer.
    function reopened(address asset, uint64 resumeAt) public view returns (bool ok, uint256 updatedAt) {
        revert("F06: OpeningCross not implemented");
    }

    // ------------------------------------------------------------------ internal

    function _currentWindow() internal view returns (Window memory w) {
        revert("F06: OpeningCross not implemented");
    }

    /// Open the (window, asset) cross on first use: snapshot the first band, the market config and the parameters.
    function _open(address asset, Window memory w) internal returns (bytes32 id, Cross storage c) {
        revert("F06: OpeningCross not implemented");
    }

    function _enlistWindow(address asset) internal returns (bytes32 id, Cross storage c) {
        revert("F06: OpeningCross not implemented");
    }

    function _enlistOne(bytes32 id, Cross storage c, address user, address asset) internal {
        revert("F06: OpeningCross not implemented");
    }

    /// The market's enlist checks, from its views, so enlistMany can skip instead of reverting.
    function _skipReason(bytes32 id, Cross storage c, address user, address asset) internal view returns (uint8) {
        revert("F06: OpeningCross not implemented");
    }

    /// Top-down walk over the non-empty ticks at or above the reserve (bitmap), O(ticks), no per-bid reads.
    function _walk(bytes32 id, Cross storage c, uint256 reserve) internal view returns (CM.Result memory) {
        revert("F06: OpeningCross not implemented");
    }

    function _msb(uint256 x) internal pure returns (uint256 r) {
        revert("F06: OpeningCross not implemented");
    }

    function _share(Cross storage c, Lot[] storage lots, uint256 i)
        internal
        view
        returns (uint256 sold, uint256 proceeds, uint256 returned)
    {
        revert("F06: OpeningCross not implemented");
    }

    function _finalizeIfExpired(bytes32 id, Cross storage c) internal {
        revert("F06: OpeningCross not implemented");
    }

    function _viewExpiry(Cross memory c) internal view {
        revert("F06: OpeningCross not implemented");
    }

    function _addTick(bytes32 id, uint256 tick, uint256 amount, bool newBid) internal {
        revert("F06: OpeningCross not implemented");
    }

    function _removeTick(bytes32 id, uint256 tick, uint256 amount) internal {
        revert("F06: OpeningCross not implemented");
    }
}
