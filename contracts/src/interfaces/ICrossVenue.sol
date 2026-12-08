// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice The opening-cross venue (F06) as GapguardMarket sees it. The market calls `onEnlist` after it has moved
///         `seized` collateral to the venue and marked `repay` as the position's pending debt (F05 L4).
interface ICrossVenue {
    /// @param user the borrower whose collateral was enlisted
    /// @param asset the collateral asset
    /// @param closureId the closure whose reopen this lot belongs to (GapguardOracle quote().closureId)
    /// @param repay USDC (6 decimals) the lot must raise to clear its pending debt
    /// @param seized collateral sent to the venue, liquidation fee included (D-016 lot size, Q4)
    function onEnlist(address user, address asset, uint64 closureId, uint256 repay, uint256 seized) external;
}
