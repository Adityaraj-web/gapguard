// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Phase, Quote, RiskLevel} from "../lib/Types.sol";

/// @notice Session-aware price views for F05 (market) and F10 (dashboard). Prices have 8 decimals.
interface IGapguardOracle {
    function phase() external view returns (Phase);
    function price(address asset) external view returns (uint256);
    function borrowPrice(address asset) external view returns (uint256);
    function liquidationPrice(address asset) external view returns (uint256);
    function riskLevel(address asset) external view returns (RiskLevel);
    function quote(address asset) external view returns (Quote memory);
}
