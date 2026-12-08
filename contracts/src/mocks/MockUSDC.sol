// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";

/// @title MockUSDC — TEST TOKEN, no value
/// @notice The testnet debt asset of GapguardMarket (F05 spec §3): 6 decimals like USDC, and `mint` is open to anyone.
///         It is not USDC, is not backed by anything, and must never be presented as a real dollar token.
contract MockUSDC is ERC20 {
    constructor() ERC20("Gapguard Test USDC", "gtUSDC") {}

    function decimals() public pure override returns (uint8) {
        return 6;
    }

    /// @notice Anyone may mint any amount to anyone (test faucet).
    function mint(address to, uint256 amount) external {
        _mint(to, amount);
    }
}
