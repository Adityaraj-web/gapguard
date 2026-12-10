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
        if (bps == 0 || bps > 1000) revert BadParams();
        tickBps = bps;
        emit TickBpsSet(bps);
    }

    function setSettleBuffer(uint64 buffer) external onlyOwner nonReentrant {
        if (buffer == 0) revert BadParams();
        settleBuffer = buffer;
        emit SettleBufferSet(buffer);
    }

    function setCaps(uint256 maxBids, uint256 maxLots) external onlyOwner nonReentrant {
        if (maxBids == 0 || maxBids > MAX_BIDS_CAP || maxLots == 0 || maxLots > MAX_LOTS_CAP) revert BadParams();
        maxBidsPerCross = maxBids;
        maxLotsPerCross = maxLots;
        emit CapsSet(maxBids, maxLots);
    }

    function setMinBidBudget(uint256 amount) external onlyOwner nonReentrant {
        if (amount == 0) revert BadParams();
        minBidBudget = amount;
        emit MinBidBudgetSet(amount);
    }

    function setFeeRecipient(address recipient) external onlyOwner nonReentrant {
        if (recipient == address(0)) revert ZeroAddress();
        feeRecipient = recipient;
        emit FeeRecipientSet(recipient);
    }

    // ------------------------------------------------------------------ bidders

    /// @notice Escrow `budget` USDC at limit `maxPrice` (8 decimals): below the floor reverts, at or above the top tick
    ///         clamps to it, otherwise it must sit on a tick. Open from freezeStart until clearAt.
    function bid(address asset, uint256 maxPrice, uint256 budget) external nonReentrant returns (uint256 bidId) {
        Window memory w = _currentWindow();
        (bytes32 id, Cross storage c) = _open(asset, w);
        if (block.timestamp >= c.clearAt) revert BiddingClosed();
        if (budget < c.minBidBudget) revert BudgetTooSmall(budget, c.minBidBudget);
        if (c.activeBids >= c.maxBids) revert BidCapReached(c.maxBids);
        uint256 tick = CM.priceToTick(c.floor, c.tickSize, maxPrice);

        bidId = nextBidId++;
        _bids[bidId] = Bid(id, msg.sender, uint16(tick), ACTIVE, budget);
        ++c.activeBids;
        ++c.unclaimedBids;
        _addTick(id, tick, budget, true);
        emit BidPlaced(id, bidId, msg.sender, tick, CM.tickPrice(c.floor, c.tickSize, tick), budget);

        usdc.safeTransferFrom(msg.sender, address(this), budget);
    }

    /// @notice Add `extra` USDC to an active bid on the same tick, until clearAt.
    function topUp(uint256 bidId, uint256 extra) external nonReentrant {
        Bid storage b = _bids[bidId];
        if (b.bidder != msg.sender) revert NotBidder();
        if (b.status != ACTIVE) revert BadBidStatus(b.status);
        if (extra == 0) revert BadParams();
        Cross storage c = _crosses[b.crossId];
        if (block.timestamp >= c.clearAt) revert BiddingClosed();
        b.budget += extra;
        _addTick(b.crossId, b.tick, extra, false);
        emit BidToppedUp(bidId, extra, b.budget);

        usdc.safeTransferFrom(msg.sender, address(this), extra);
    }

    /// @notice Withdraw an active bid in full. Only while FROZEN (bids lock at resumeAt).
    function withdraw(uint256 bidId) external nonReentrant {
        Bid storage b = _bids[bidId];
        if (b.bidder != msg.sender) revert NotBidder();
        if (b.status != ACTIVE) revert BadBidStatus(b.status);
        Cross storage c = _crosses[b.crossId];
        if (block.timestamp >= c.resumeAt) revert WithdrawClosed();
        uint256 amount = b.budget;
        b.status = WITHDRAWN;
        --c.activeBids;
        --c.unclaimedBids;
        _removeTick(b.crossId, b.tick, amount);
        emit BidWithdrawn(bidId, amount);

        usdc.safeTransfer(msg.sender, amount);
    }

    /// @notice Pay a bid's fill (collateral) and refund (USDC) to its bidder, once the cross is cleared or expired.
    ///         Anyone may trigger it; the tokens always go to the bidder.
    function claim(uint256 bidId) external nonReentrant {
        Bid storage b = _bids[bidId];
        if (b.status != ACTIVE) revert BadBidStatus(b.status);
        Cross storage c = _crosses[b.crossId];
        _finalizeIfExpired(b.crossId, c);
        if (c.result.mode == CM.MODE_NONE) revert NotSettleable();
        (uint256 q, uint256 spent, uint256 refund) = CM.fill(c.result, b.tick, b.budget, c.k);
        b.status = CLAIMED;
        --c.unclaimedBids;
        c.claimedCollateral += q;
        c.claimedSpent += spent;
        emit Claimed(bidId, b.bidder, q, spent, refund);

        if (q > 0) IERC20(c.asset).safeTransfer(b.bidder, q);
        if (refund > 0) usdc.safeTransfer(b.bidder, refund);
    }

    // ------------------------------------------------------------------ enlisting (RESUMING, before clearAt)

    /// @notice Enlist `user`'s `asset` collateral: the market moves the Aave-mirror seize amount here and marks the
    ///         repay amount as pending debt. Reverts PriceNotReopened until the asset's feed has a round at or after
    ///         resumeAt (A1).
    function enlist(address user, address asset) external nonReentrant {
        (bytes32 id, Cross storage c) = _enlistWindow(asset);
        (bool ok, uint256 updatedAt) = reopened(asset, c.resumeAt);
        if (!ok) revert PriceNotReopened(asset, updatedAt, c.resumeAt);
        if (_lots[id].length >= c.maxLots) revert LotCapReached(c.maxLots);
        _enlistOne(id, c, user, asset);
    }

    /// @notice Enlist up to 32 users; ineligible users are skipped with EnlistSkipped(reason), never reverted.
    function enlistMany(address[] calldata users, address asset)
        external
        nonReentrant
        returns (uint256 enlisted, uint256 skipped)
    {
        if (users.length == 0 || users.length > MAX_ENLIST_BATCH) revert BadBatch(users.length);
        (bytes32 id, Cross storage c) = _enlistWindow(asset);
        (bool ok,) = reopened(asset, c.resumeAt);
        for (uint256 i; i < users.length; ++i) {
            uint8 reason = ok ? _skipReason(id, c, users[i], asset) : SKIP_PRICE_NOT_REOPENED;
            if (reason != 0) {
                ++skipped;
                emit EnlistSkipped(id, users[i], reason);
            } else {
                _enlistOne(id, c, users[i], asset);
                ++enlisted;
            }
        }
    }

    /// @inheritdoc ICrossVenue
    /// @dev Reached only from market.enlistToCross while enlist() holds the guard: records the lot.
    function onEnlist(address user, address asset, uint64 closureId, uint256 repay, uint256 seized) external {
        if (msg.sender != address(market)) revert NotMarket();
        bytes32 id = crossIdOf(closureId, asset);
        if (_expect != keccak256(abi.encode(id, user, asset))) revert UnexpectedEnlist();
        _expect = bytes32(0);
        Cross storage c = _crosses[id];
        uint256 cum = c.supply + seized;
        c.supply = cum;
        ++c.unsettledLots;
        _lots[id].push(Lot(user, repay, seized, cum, false));
    }

    // ------------------------------------------------------------------ clearing and settlement

    /// @notice Clear the current window's cross for `asset`, once, at or after clearAt (before crossEndsAt).
    function clear(address asset) external nonReentrant {
        Window memory w = _currentWindow();
        bytes32 id = crossIdOf(w.closureId, asset);
        Cross storage c = _crosses[id];
        if (!c.opened) revert CrossNotOpen();
        if (c.result.mode != CM.MODE_NONE) revert AlreadyCleared();
        if (block.timestamp < c.clearAt) revert ClearTooEarly(c.clearAt);

        CM.Result memory r;
        if (c.supply == 0) {
            r = CM.finish(CM.startWalk(0, c.k, 0, 0));
        } else {
            (bool ok,) = reopened(asset, c.resumeAt);
            if (!ok) {
                // lots exist but the feed reads as not reopened (a backdated round): sell nothing, return every lot
                r.mode = CM.MODE_NOT_REOPENED;
                r.supply = c.supply;
                r.fullFrom = CM.MAX_TICKS;
                r.proTick = CM.NONE;
            } else {
                uint256 p = oracle.liquidationPrice(asset);
                uint256 reserve = CM.reservePrice(c.floor, p, c.maxBonus);
                c.oraclePrice = p;
                c.reserve = reserve;
                r = _walk(id, c, reserve);
            }
        }
        c.result = r;
        emit Cleared(id, r, c.floor, c.oraclePrice, c.reserve);
    }

    /// @notice Settle lots [start, start + count) of a cleared or expired cross with the market (already-settled lots
    ///         are skipped). Proceeds repay pending debt first, surplus goes to the borrower, unsold collateral returns.
    function settleLots(address asset, uint64 closureId, uint256 start, uint256 count)
        external
        nonReentrant
        returns (uint256 settled)
    {
        bytes32 id = crossIdOf(closureId, asset);
        Cross storage c = _crosses[id];
        if (!c.opened) revert CrossNotOpen();
        _finalizeIfExpired(id, c);
        if (c.result.mode == CM.MODE_NONE) revert NotSettleable();
        uint256 n = _lots[id].length;
        uint256 end = start >= n || count >= n - start ? n : start + count;
        for (uint256 i = start; i < end; ++i) {
            if (_settleOne(id, c, asset, i)) ++settled;
        }
    }

    /// One lot: effects first, then the market pulls the proceeds and the returned collateral (settleFromCross).
    function _settleOne(bytes32 id, Cross storage c, address asset, uint256 i) internal returns (bool) {
        Lot[] storage lots = _lots[id];
        Lot storage lot = lots[i];
        if (lot.settled) return false;
        (uint256 sold, uint256 proceeds, uint256 returned) = _share(c, lots, i);
        address user = lot.user;
        lot.settled = true;
        --c.unsettledLots;
        c.paidToLots += proceeds;
        c.returnedToLots += returned;
        emit LotSettled(id, i, user, sold, proceeds, returned);

        if (proceeds > 0) usdc.forceApprove(address(market), proceeds);
        if (returned > 0) IERC20(asset).forceApprove(address(market), returned);
        market.settleFromCross(user, asset, proceeds, returned);
        return true;
    }

    /// @notice Send the rounding dust of a finished cross (every bid claimed, every lot settled) to feeRecipient.
    function sweepDust(address asset, uint64 closureId) external nonReentrant {
        bytes32 id = crossIdOf(closureId, asset);
        Cross storage c = _crosses[id];
        if (!c.opened || c.swept) revert NotSettleable();
        _finalizeIfExpired(id, c);
        if (c.result.mode == CM.MODE_NONE) revert NotSettleable();
        if (c.unclaimedBids != 0 || c.unsettledLots != 0) revert OutstandingClaims(c.unclaimedBids, c.unsettledLots);
        uint256 u = c.claimedSpent - c.paidToLots;
        uint256 q = c.supply - c.returnedToLots - c.claimedCollateral;
        c.swept = true;
        address to = feeRecipient;
        emit DustSwept(id, u, q, to);

        if (u > 0) usdc.safeTransfer(to, u);
        if (q > 0) IERC20(asset).safeTransfer(to, q);
    }

    // ------------------------------------------------------------------ views

    function crossIdOf(uint64 closureId, address asset) public pure returns (bytes32) {
        return keccak256(abi.encode(closureId, asset));
    }

    function crossOf(address asset, uint64 closureId) external view returns (Cross memory c) {
        c = _crosses[crossIdOf(closureId, asset)];
        _viewExpiry(c);
    }

    function bidOf(uint256 bidId) external view returns (Bid memory) {
        return _bids[bidId];
    }

    function lotCount(address asset, uint64 closureId) external view returns (uint256) {
        return _lots[crossIdOf(closureId, asset)].length;
    }

    function lotAt(address asset, uint64 closureId, uint256 i) external view returns (Lot memory) {
        return _lots[crossIdOf(closureId, asset)][i];
    }

    function tickBudget(bytes32 crossId, uint256 tick) external view returns (uint256) {
        return _tickBudget[crossId][tick];
    }

    function tickBidCount(bytes32 crossId, uint256 tick) external view returns (uint256) {
        return _tickBids[crossId][tick];
    }

    function bitmapOf(bytes32 crossId) external view returns (uint256, uint256) {
        return (_bitmap[crossId][0], _bitmap[crossId][1]);
    }

    /// @notice What claim(bidId) would pay now (all zero before the cross is cleared or expired).
    function previewClaim(uint256 bidId) external view returns (uint256 collateral, uint256 spent, uint256 refund) {
        Bid memory b = _bids[bidId];
        if (b.status != ACTIVE) return (0, 0, 0);
        Cross memory c = _crosses[b.crossId];
        _viewExpiry(c);
        if (c.result.mode == CM.MODE_NONE) return (0, 0, 0);
        return CM.fill(c.result, b.tick, b.budget, c.k);
    }

    /// @notice What settleLots would send for lot i now (all zero before the cross is cleared or expired).
    function previewLot(address asset, uint64 closureId, uint256 i)
        external
        view
        returns (uint256 sold, uint256 proceeds, uint256 returned)
    {
        bytes32 id = crossIdOf(closureId, asset);
        Cross memory c = _crosses[id];
        _viewExpiry(c);
        if (c.result.mode == CM.MODE_NONE) return (0, 0, 0);
        Lot[] storage lots = _lots[id];
        uint256 prev = i == 0 ? 0 : lots[i - 1].cumSeized;
        return CM.lotShare(prev, lots[i].cumSeized, c.result.supply, c.result.sold, c.result.raised);
    }

    /// @notice The reopen gate (A1): the asset's feed has a round with updatedAt >= resumeAt. Before that,
    ///         GapguardOracle's liquidationPrice in RESUMING is still the frozen pre-closure answer.
    function reopened(address asset, uint64 resumeAt) public view returns (bool ok, uint256 updatedAt) {
        (,,, updatedAt,) = IFeedSource(address(oracle)).feedOf(asset).latestRoundData();
        ok = updatedAt >= resumeAt;
    }

    // ------------------------------------------------------------------ internal

    function _currentWindow() internal view returns (Window memory w) {
        bool found;
        (found, w) = registry.currentWindow();
        if (!found) revert NoWindow();
    }

    /// Open the (window, asset) cross on first use: snapshot the first band, the market config and the parameters.
    function _open(address asset, Window memory w) internal returns (bytes32 id, Cross storage c) {
        id = crossIdOf(w.closureId, asset);
        c = _crosses[id];
        if (c.opened) return (id, c);
        if (!registry.isAsset(asset)) revert NotAsset(asset);
        IGapguardMarket.CollateralConfig memory cfg = market.collateralConfig(asset);
        if (!cfg.listed) revert NotAsset(asset);
        Band memory band = registry.firstBandFor(asset, w.closureId);
        if (band.updatedAt == 0) revert NoBand(asset, w.closureId);
        uint64 buffer = settleBuffer;
        if (buffer >= w.crossEndsAt - w.resumeAt) revert BadParams();

        c.opened = true;
        c.asset = asset;
        c.closureId = w.closureId;
        c.resumeAt = w.resumeAt;
        c.crossEndsAt = w.crossEndsAt;
        c.clearAt = w.crossEndsAt - buffer;
        c.anchor = band.anchor;
        c.lo = band.lo;
        c.maxBonus = cfg.maxLiquidationBonus;
        c.floor = CM.floorPrice(band.lo, cfg.maxLiquidationBonus);
        c.tickSize = CM.tickSize(band.anchor, tickBps);
        c.k = CM.unitFactor(cfg.decimals, usdcDecimals);
        c.maxBids = maxBidsPerCross;
        c.maxLots = maxLotsPerCross;
        c.minBidBudget = minBidBudget;
        c.result.proTick = CM.NONE;
        emit CrossOpened(id, asset, w.closureId, band.anchor, band.lo, c.maxBonus, c.floor, c.tickSize, c.clearAt, c.crossEndsAt);
    }

    function _enlistWindow(address asset) internal returns (bytes32 id, Cross storage c) {
        Window memory w = _currentWindow();
        if (block.timestamp < w.resumeAt) revert EnlistClosed();
        (id, c) = _open(asset, w);
        if (block.timestamp >= c.clearAt) revert EnlistClosed();
    }

    function _enlistOne(bytes32 id, Cross storage c, address user, address asset) internal {
        uint256 before = IERC20(asset).balanceOf(address(this));
        uint256 n = _lots[id].length;
        _expect = keccak256(abi.encode(id, user, asset));
        IGapguardMarket.Lot memory lot = market.enlistToCross(user, asset);
        if (_expect != bytes32(0) || _lots[id].length != n + 1) revert UnexpectedEnlist();
        uint256 received = IERC20(asset).balanceOf(address(this)) - before;
        if (received != lot.seized) revert BadEnlistTransfer(received, lot.seized);
        emit LotEnlisted(id, n, user, lot.repay, lot.seized, lot.protocolFee, c.supply);
    }

    /// The market's enlist checks, from its views, so enlistMany can skip instead of reverting.
    function _skipReason(bytes32 id, Cross storage c, address user, address asset) internal view returns (uint8) {
        if (_lots[id].length >= c.maxLots) return SKIP_LOT_CAP;
        if (market.lotOf(user, asset).venue != address(0)) return SKIP_ALREADY_ENLISTED;
        IGapguardMarket.Position memory p = market.positionOf(user);
        uint256 amount;
        for (uint256 i; i < p.assets.length; ++i) {
            if (p.assets[i] == asset) amount = p.amounts[i];
        }
        if (amount == 0) return SKIP_NO_COLLATERAL;
        if (p.debt == 0) return SKIP_NO_DEBT;
        if (market.healthFactor(user) >= 1e18) return SKIP_HEALTHY;
        return 0;
    }

    /// Top-down walk over the non-empty ticks at or above the reserve (bitmap), O(ticks), no per-bid reads.
    function _walk(bytes32 id, Cross storage c, uint256 reserve) internal view returns (CM.Result memory) {
        uint256 minTick = CM.minTickFor(c.floor, c.tickSize, reserve);
        CM.Walk memory w = CM.startWalk(c.supply, c.k, reserve, minTick);
        uint256[2] storage bm = _bitmap[id];
        uint256[512] storage budgets = _tickBudget[id];
        uint256 floor = c.floor;
        uint256 delta = c.tickSize;
        for (uint256 word = 2; word > 0 && !w.done; --word) {
            uint256 bits = bm[word - 1];
            while (bits != 0 && !w.done) {
                uint256 bit = _msb(bits);
                bits &= ~(uint256(1) << bit);
                uint256 tick = (word - 1) * 256 + bit;
                if (tick < minTick) {
                    bits = 0;
                    break;
                }
                CM.step(w, tick, CM.tickPrice(floor, delta, tick), budgets[tick]);
            }
        }
        return CM.finish(w);
    }

    function _msb(uint256 x) internal pure returns (uint256 r) {
        // x != 0
        if (x >= 1 << 128) { x >>= 128; r += 128; }
        if (x >= 1 << 64) { x >>= 64; r += 64; }
        if (x >= 1 << 32) { x >>= 32; r += 32; }
        if (x >= 1 << 16) { x >>= 16; r += 16; }
        if (x >= 1 << 8) { x >>= 8; r += 8; }
        if (x >= 1 << 4) { x >>= 4; r += 4; }
        if (x >= 1 << 2) { x >>= 2; r += 2; }
        if (x >= 1 << 1) r += 1;
    }

    function _share(Cross storage c, Lot[] storage lots, uint256 i)
        internal
        view
        returns (uint256 sold, uint256 proceeds, uint256 returned)
    {
        uint256 prev = i == 0 ? 0 : lots[i - 1].cumSeized;
        return CM.lotShare(prev, lots[i].cumSeized, c.result.supply, c.result.sold, c.result.raised);
    }

    function _finalizeIfExpired(bytes32 id, Cross storage c) internal {
        if (c.result.mode == CM.MODE_NONE && block.timestamp >= c.crossEndsAt && c.opened) {
            c.result.mode = CM.MODE_EXPIRED;
            c.result.supply = c.supply;
            c.result.fullFrom = CM.MAX_TICKS;
            emit Expired(id);
        }
    }

    function _viewExpiry(Cross memory c) internal view {
        if (c.result.mode == CM.MODE_NONE && c.opened && block.timestamp >= c.crossEndsAt) {
            c.result.mode = CM.MODE_EXPIRED;
            c.result.supply = c.supply;
            c.result.fullFrom = CM.MAX_TICKS;
        }
    }

    function _addTick(bytes32 id, uint256 tick, uint256 amount, bool newBid) internal {
        _tickBudget[id][tick] += amount;
        if (newBid) {
            if (_tickBids[id][tick]++ == 0) _bitmap[id][tick >> 8] |= uint256(1) << (tick & 255);
        }
    }

    function _removeTick(bytes32 id, uint256 tick, uint256 amount) internal {
        _tickBudget[id][tick] -= amount;
        if (--_tickBids[id][tick] == 0) _bitmap[id][tick >> 8] &= ~(uint256(1) << (tick & 255));
    }
}
