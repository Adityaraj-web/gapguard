// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Band, Phase, Window} from "../lib/Types.sol";

/// @notice Read interface of BandRegistry used by GapguardOracle (and F05/F06).
interface IBandRegistry {
    function isAsset(address asset) external view returns (bool);
    function maxBandAge() external view returns (uint64);
    function windowCount() external view returns (uint256);
    function windowAtIndex(uint256 i) external view returns (Window memory);
    function windowAt(uint64 t) external view returns (bool found, uint256 index);
    function nextWindowAfter(uint64 t) external view returns (bool found, uint256 index);
    function currentWindow() external view returns (bool found, Window memory w);
    function phaseAt(uint64 t) external view returns (Phase);
    function phase() external view returns (Phase);
    function bandOf(address asset) external view returns (bool exists, uint64 closureId, Band memory band);
    function bandFor(address asset, uint64 closureId) external view returns (Band memory);
    /// The first band stored for (asset, closureId); updatedAt == 0 when none arrived (F06, D-022 Q1).
    function firstBandFor(address asset, uint64 closureId) external view returns (Band memory);
    function isStale(address asset) external view returns (bool);
}
