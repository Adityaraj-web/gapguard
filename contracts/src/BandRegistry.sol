// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {ReportReceiver} from "./cre/ReportReceiver.sol";
import {IBandRegistry} from "./interfaces/IBandRegistry.sol";
import {Band, BandUpdate, Phase, Window} from "./lib/Types.sol";

/// @title BandRegistry — closure schedule and weekend bands (F04 C2)
/// @notice The owner sets the closure schedule (from py/schedule/closures_upcoming.json). The schedule alone decides
///         the phase, so a missed workflow run can never leave the market OPEN during a freeze. Bands arrive only as
///         CRE BAND reports (kind 1) through the forwarder, for the current or the next scheduled window.
contract BandRegistry is ReportReceiver, IBandRegistry {
    uint8 public constant KIND_BAND = 1;
    /// Max windows per addWindows/truncateWindows call and max updates per report (F04 §8).
    uint256 public constant MAX_BATCH = 16;

    Window[] private _windows;
    mapping(uint64 closureId => uint256) private _indexPlusOne;
    mapping(address asset => bool) public isAsset;
    mapping(address asset => mapping(uint64 closureId => Band)) private _bands;
    /// The first band stored per (asset, closureId), written once (F06 cross floor, D-022 Q1).
    mapping(address asset => mapping(uint64 closureId => Band)) private _firstBands;
    uint64 public maxBandAge = 2 hours;

    error AssetExists(address asset);
    error UnknownAsset(address asset);
    error BadBatchSize(uint256 size);
    error BadWindow(uint64 closureId);
    error WindowOrder(uint64 closureId);
    error WindowLocked(uint64 closureId);
    error UnsupportedKind(uint8 kind);
    error UnscheduledWindow(uint64 closureId);
    error PastWindow(uint64 closureId);
    error NotCurrentOrNext(uint64 closureId);
    error BadBand(address asset, uint64 closureId);

    event AssetAdded(address indexed asset);
    event WindowAdded(uint256 indexed index, uint64 closureId, uint64 freezeStart, uint64 resumeAt, uint64 crossEndsAt);
    event WindowReplaced(uint256 indexed index, uint64 closureId, uint64 freezeStart, uint64 resumeAt, uint64 crossEndsAt);
    event WindowsTruncated(uint256 fromIndex, uint256 removed);
    event MaxBandAgeSet(uint64 maxBandAge);
    event BandUpdated(
        address indexed asset,
        uint64 indexed closureId,
        uint256 anchor,
        uint256 lo,
        uint256 hi,
        uint256 fallbackLo,
        uint8 mode,
        uint8 checkpoint,
        bool signalUsed
    );

    constructor(address forwarder_, uint64 chainSelector_) ReportReceiver(forwarder_, chainSelector_) {}

    // ------------------------------------------------------------------ owner: assets and schedule

    function addAsset(address asset) external onlyOwner {
        if (asset == address(0)) revert ZeroAddress();
        if (isAsset[asset]) revert AssetExists(asset);
        isAsset[asset] = true;
        emit AssetAdded(asset);
    }

    function setMaxBandAge(uint64 maxBandAge_) external onlyOwner {
        maxBandAge = maxBandAge_;
        emit MaxBandAgeSet(maxBandAge_);
    }

    /// @notice Append windows after the last one. Past windows may be appended (initial load); they only affect
    ///         phase() for times they cover.
    function addWindows(Window[] calldata ws) external onlyOwner {
        if (ws.length == 0 || ws.length > MAX_BATCH) revert BadBatchSize(ws.length);
        for (uint256 i; i < ws.length; ++i) {
            Window calldata w = ws[i];
            _checkWindow(w);
            uint256 n = _windows.length;
            if (n > 0) _checkOrder(_windows[n - 1], w);
            _windows.push(w);
            _indexPlusOne[w.closureId] = n + 1;
            emit WindowAdded(n, w.closureId, w.freezeStart, w.resumeAt, w.crossEndsAt);
        }
    }

    /// @notice Replace a window whose freezeStart is still in the future, with one that also starts in the future.
    function replaceWindow(uint256 index, Window calldata w) external onlyOwner {
        Window memory old = _windows[index];
        if (old.freezeStart <= block.timestamp) revert WindowLocked(old.closureId);
        if (w.freezeStart <= block.timestamp) revert WindowLocked(w.closureId);
        _checkWindow(w);
        if (index > 0) _checkOrder(_windows[index - 1], w);
        if (index + 1 < _windows.length) _checkOrder(w, _windows[index + 1]);
        delete _indexPlusOne[old.closureId];
        _windows[index] = w;
        _indexPlusOne[w.closureId] = index + 1;
        emit WindowReplaced(index, w.closureId, w.freezeStart, w.resumeAt, w.crossEndsAt);
    }

    /// @notice Remove windows [fromIndex, end), at most MAX_BATCH, all with freezeStart in the future.
    function truncateWindows(uint256 fromIndex) external onlyOwner {
        uint256 n = _windows.length;
        if (fromIndex >= n || n - fromIndex > MAX_BATCH) revert BadBatchSize(fromIndex >= n ? 0 : n - fromIndex);
        Window memory first = _windows[fromIndex]; // windows are ordered: the first removed starts earliest
        if (first.freezeStart <= block.timestamp) revert WindowLocked(first.closureId);
        for (uint256 i = n; i > fromIndex; --i) {
            delete _indexPlusOne[_windows[i - 1].closureId];
            _windows.pop();
        }
        emit WindowsTruncated(fromIndex, n - fromIndex);
    }

    // ------------------------------------------------------------------ CRE reports

    function _handle(uint8 kind, bytes memory payload) internal override {
        if (kind != KIND_BAND) revert UnsupportedKind(kind);
        BandUpdate[] memory us = abi.decode(payload, (BandUpdate[]));
        if (us.length == 0 || us.length > MAX_BATCH) revert BadBatchSize(us.length);
        for (uint256 i; i < us.length; ++i) {
            BandUpdate memory u = us[i];
            if (!isAsset[u.asset]) revert UnknownAsset(u.asset);
            _checkCurrentOrNext(u.closureId);
            bool okCheckpoint = u.checkpoint <= 3 || u.checkpoint == 255;
            if (u.anchor == 0 || u.fallbackLo == 0 || u.lo == 0 || u.lo >= u.hi || u.mode > 1 || !okCheckpoint) {
                revert BadBand(u.asset, u.closureId);
            }
            Band memory b =
                Band(u.anchor, u.lo, u.hi, u.fallbackLo, uint64(block.timestamp), u.mode, u.checkpoint, u.signalUsed);
            _bands[u.asset][u.closureId] = b;
            if (_firstBands[u.asset][u.closureId].updatedAt == 0) _firstBands[u.asset][u.closureId] = b;
            emit BandUpdated(u.asset, u.closureId, u.anchor, u.lo, u.hi, u.fallbackLo, u.mode, u.checkpoint, u.signalUsed);
        }
    }

    // ------------------------------------------------------------------ views

    function windowCount() external view returns (uint256) {
        return _windows.length;
    }

    function windowAtIndex(uint256 i) external view returns (Window memory) {
        return _windows[i];
    }

    /// @notice The window containing t (freezeStart <= t < crossEndsAt), if any.
    function windowAt(uint64 t) public view returns (bool found, uint256 index) {
        uint256 count = _countStartedBy(t);
        if (count == 0) return (false, 0);
        index = count - 1;
        found = t < _windows[index].crossEndsAt;
    }

    /// @notice The first window with freezeStart > t, if any.
    function nextWindowAfter(uint64 t) public view returns (bool found, uint256 index) {
        index = _countStartedBy(t);
        found = index < _windows.length;
    }

    function currentWindow() public view returns (bool found, Window memory w) {
        uint256 i;
        (found, i) = windowAt(uint64(block.timestamp));
        if (found) w = _windows[i];
    }

    function phaseAt(uint64 t) public view returns (Phase) {
        (bool found, uint256 i) = windowAt(t);
        if (!found) return Phase.OPEN;
        return t < _windows[i].resumeAt ? Phase.FROZEN : Phase.RESUMING;
    }

    function phase() external view returns (Phase) {
        return phaseAt(uint64(block.timestamp));
    }

    /// @notice The band for the current window; exists = false when OPEN or when no band arrived yet.
    function bandOf(address asset) public view returns (bool exists, uint64 closureId, Band memory band) {
        (bool found, Window memory w) = currentWindow();
        if (!found) return (false, 0, band);
        closureId = w.closureId;
        band = _bands[asset][closureId];
        exists = band.updatedAt != 0;
    }

    function bandFor(address asset, uint64 closureId) external view returns (Band memory) {
        return _bands[asset][closureId];
    }

    /// @notice The first band stored for (asset, closureId); updatedAt == 0 when none arrived. The opening cross
    ///         (F06) takes its floor and tick ladder from it (D-022 Q1).
    function firstBandFor(address asset, uint64 closureId) external view returns (Band memory) {
        return _firstBands[asset][closureId];
    }

    /// @notice True in FROZEN/RESUMING when the current band exists and is older than maxBandAge.
    ///         A missing band is not "stale"; GapguardOracle treats it as PAUSED with borrowPrice 0.
    function isStale(address asset) public view returns (bool) {
        (bool exists,, Band memory b) = bandOf(asset);
        return exists && block.timestamp - b.updatedAt > maxBandAge;
    }

    // ------------------------------------------------------------------ internal

    /// Number of windows with freezeStart <= t (binary search, at most ceil(log2 n) + 1 iterations).
    function _countStartedBy(uint64 t) private view returns (uint256 lo) {
        uint256 hi = _windows.length;
        while (lo < hi) {
            uint256 mid = (lo + hi) / 2;
            if (_windows[mid].freezeStart <= t) lo = mid + 1;
            else hi = mid;
        }
    }

    function _checkWindow(Window calldata w) private pure {
        if (w.closureId == 0 || w.freezeStart >= w.resumeAt || w.resumeAt >= w.crossEndsAt) revert BadWindow(w.closureId);
    }

    /// next must start at or after prev's (exclusive) crossEndsAt, with a larger closureId.
    function _checkOrder(Window memory prev, Window memory next) private pure {
        if (next.freezeStart < prev.crossEndsAt || next.closureId <= prev.closureId) revert WindowOrder(next.closureId);
    }

    function _checkCurrentOrNext(uint64 closureId) private view {
        uint256 ip1 = _indexPlusOne[closureId];
        if (ip1 == 0) revert UnscheduledWindow(closureId);
        uint256 i = ip1 - 1;
        Window memory w = _windows[i];
        if (w.crossEndsAt <= block.timestamp) revert PastWindow(closureId);
        if (w.freezeStart <= block.timestamp) return; // current
        if (i == 0 || _windows[i - 1].freezeStart <= block.timestamp) return; // next
        revert NotCurrentOrNext(closureId);
    }
}
