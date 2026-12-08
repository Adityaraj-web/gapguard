// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ReportReceiver} from "./cre/ReportReceiver.sol";
import {AggregatorV3Interface} from "./interfaces/AggregatorV3Interface.sol";
import {IBandRegistry} from "./interfaces/IBandRegistry.sol";
import {IGapguardOracle} from "./interfaces/IGapguardOracle.sol";
import {Band, Phase, Quote, RiskLevel} from "./lib/Types.sol";

/// @title GapguardOracle — session-aware prices (F04 C3)
/// @notice Wraps one AggregatorV3 feed per asset (on Base the Coinbase source, on testnet a ReplayFeed) and the
///         BandRegistry. Prices have 8 decimals.
///         - price: the feed answer (what Aave uses).
///         - borrowPrice: OPEN -> price; FROZEN/RESUMING -> min(price, band.lo); stale band -> min(price, lo, fallbackLo)
///           (F04 §C3 as amended 2026-12-07); no band for the current window -> 0 (no new borrowing).
///         - liquidationPrice: the feed answer in every phase (routing reopen liquidations is F05's job).
///         - riskLevel: PAUSED if FROZEN/RESUMING with a missing or stale band; else STRESS if band mode is STRESS
///           or (hi - lo)/anchor > maxWidthBps; else NORMAL.
contract GapguardOracle is IGapguardOracle, Ownable {
    uint8 public constant PRICE_DECIMALS = 8;
    uint256 private constant BPS = 10_000;

    IBandRegistry public immutable registry;
    mapping(address asset => AggregatorV3Interface) public feedOf;
    uint256 public maxWidthBps = 2000;

    error NotAsset(address asset);
    error NoFeed(address asset);
    error FeedDecimals(uint8 decimals);
    error BadAnswer(address asset, int256 answer);

    event FeedSet(address indexed asset, address feed);
    event MaxWidthBpsSet(uint256 maxWidthBps);

    constructor(IBandRegistry registry_) Ownable(msg.sender) {
        registry = registry_;
    }

    // ------------------------------------------------------------------ owner

    /// @notice Map an asset registered in the BandRegistry to its 8-decimal AggregatorV3 feed.
    function setFeed(address asset, address feed) external onlyOwner {
        if (!registry.isAsset(asset)) revert NotAsset(asset);
        if (feed == address(0)) revert ReportReceiver.ZeroAddress();
        uint8 d = AggregatorV3Interface(feed).decimals();
        if (d != PRICE_DECIMALS) revert FeedDecimals(d);
        feedOf[asset] = AggregatorV3Interface(feed);
        emit FeedSet(asset, feed);
    }

    function setMaxWidthBps(uint256 maxWidthBps_) external onlyOwner {
        maxWidthBps = maxWidthBps_;
        emit MaxWidthBpsSet(maxWidthBps_);
    }

    // ------------------------------------------------------------------ views

    function phase() public view returns (Phase) {
        return registry.phase();
    }

    function price(address asset) public view returns (uint256) {
        AggregatorV3Interface f = feedOf[asset];
        if (address(f) == address(0)) revert NoFeed(asset);
        (, int256 answer,,,) = f.latestRoundData();
        if (answer <= 0) revert BadAnswer(asset, answer);
        return uint256(answer);
    }

    function borrowPrice(address asset) external view returns (uint256) {
        return quote(asset).borrowPrice;
    }

    function liquidationPrice(address asset) external view returns (uint256) {
        return price(asset);
    }

    function riskLevel(address asset) external view returns (RiskLevel) {
        return quote(asset).riskLevel;
    }

    /// @notice Phase, the three prices and the risk level in one call (dashboard and F05).
    function quote(address asset) public view returns (Quote memory q) {
        q.phase = registry.phase();
        q.price = price(asset);
        q.liquidationPrice = q.price;
        if (q.phase == Phase.OPEN) {
            q.borrowPrice = q.price;
            q.riskLevel = RiskLevel.NORMAL;
            return q;
        }
        (bool exists, uint64 closureId, Band memory b) = registry.bandOf(asset);
        q.closureId = closureId;
        if (!exists) {
            q.borrowPrice = 0;
            q.riskLevel = RiskLevel.PAUSED;
            return q;
        }
        q.bandUpdatedAt = b.updatedAt;
        q.stale = block.timestamp - b.updatedAt > registry.maxBandAge();
        uint256 cap = b.lo;
        if (q.stale && b.fallbackLo < cap) cap = b.fallbackLo;
        q.borrowPrice = q.price < cap ? q.price : cap;
        if (q.stale) q.riskLevel = RiskLevel.PAUSED;
        else if (b.mode == 1 || (b.hi - b.lo) * BPS > maxWidthBps * b.anchor) q.riskLevel = RiskLevel.STRESS;
        else q.riskLevel = RiskLevel.NORMAL;
    }
}
