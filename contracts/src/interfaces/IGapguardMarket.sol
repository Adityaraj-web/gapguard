// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @notice GapguardMarket's external API (F05 L4), consumed by F06 (cross venue) and F07/F10 (keeper, dashboard).
///         Debt is USDC (6 decimals, no interest, D-017); prices have 8 decimals; health factors are WAD.
interface IGapguardMarket {
    /// Per-asset collateral parameters, in basis points (maxLiquidationBonus > 10,000, e.g. 10,550).
    struct CollateralConfig {
        bool listed;
        uint8 decimals;
        uint16 collateralFactor;
        uint16 maxLiquidationBonus;
        uint16 liquidationFee;
    }

    /// A collateral lot held by the cross venue (enlistToCross), and that venue (owner amendment: the venue cannot be
    /// replaced while a lot is open, invariant I5). `seized` includes the liquidation fee; `protocolFee`
    /// is what the normal path would have sent to the fee recipient (stored for F06, not charged in F05, Q4).
    struct Lot {
        address venue;
        uint64 closureId;
        uint256 repay;
        uint256 seized;
        uint256 protocolFee;
    }

    /// A borrower's position: debt, pending (enlisted) debt, withdrawable surplus, and collateral per listed asset
    /// (`assets` is collateralAssets(), `amounts[i]` the user's collateral of assets[i] held by the market).
    struct Position {
        uint256 debt;
        uint256 pending;
        uint256 surplus;
        address[] assets;
        uint256[] amounts;
    }

    event Supplied(address indexed lender, uint256 amount);
    event Withdrawn(address indexed lender, uint256 amount);
    event CollateralDeposited(address indexed user, address indexed asset, uint256 amount);
    event CollateralWithdrawn(address indexed user, address indexed asset, uint256 amount);
    event Borrowed(address indexed user, uint256 amount);
    event Repaid(address indexed payer, address indexed user, uint256 amount);
    event Liquidated(
        address indexed user,
        address indexed asset,
        address indexed liquidator,
        uint256 repay,
        uint256 seized,
        uint256 toLiquidator,
        uint256 protocolFee,
        uint256 liquidationBonus,
        uint256 healthFactor
    );
    event Enlisted(
        address indexed user,
        address indexed asset,
        uint64 indexed closureId,
        uint256 repay,
        uint256 seized,
        uint256 protocolFee,
        uint256 healthFactor
    );
    event Settled(
        address indexed user,
        address indexed asset,
        uint64 indexed closureId,
        uint256 usdcProceeds,
        uint256 collateralReturned,
        uint256 repaid,
        uint256 unpaid,
        uint256 surplus
    );
    event BadDebtRecorded(address indexed user, uint256 amount);
    event SurplusWithdrawn(address indexed user, uint256 amount);
    event CollateralListed(
        address indexed asset,
        uint8 decimals,
        uint256 collateralFactor,
        uint256 maxLiquidationBonus,
        uint256 liquidationFee
    );
    event LiquidationConfigSet(
        uint256 targetHealthFactor, uint256 healthFactorForMaxBonus, uint256 liquidationBonusFactor
    );
    event StressCfMultiplierSet(uint256 bps);
    event CrossVenueSet(address venue);
    event FeeRecipientSet(address recipient);

    error UseOpeningCross();
    error NotCrossVenue();
    error NotResuming();
    error NotLiquidatable(uint256 healthFactor);
    error HealthFactorBelowOne(uint256 healthFactor);
    error SelfLiquidation();
    error InvalidAmount();
    error InvalidAddress(address account);
    error InvalidConfig();
    error InsufficientLiquidity(uint256 available);
    error InsufficientBalance(uint256 balance);
    error NotListed(address asset);
    error AlreadyListed(address asset);
    error NoCollateral();
    error NoDebt();
    error AlreadyEnlisted();
    error NoLot();
    error BadSettlement();
    error BadDecimals(uint8 decimals);
    error VenueHasOpenLots(uint256 openLots);

    // ------------------------------------------------------------------ lenders
    function supply(uint256 amount) external;
    function withdraw(uint256 amount) external;

    // ------------------------------------------------------------------ borrowers
    function depositCollateral(address asset, uint256 amount) external;
    function withdrawCollateral(address asset, uint256 amount) external;
    function borrow(uint256 amount) external;
    function repay(uint256 amount, address onBehalfOf) external returns (uint256 repaid);
    function withdrawSurplus() external returns (uint256 amount);

    // ------------------------------------------------------------------ liquidation and cross
    function liquidate(address user, address asset, uint256 maxRepay)
        external
        returns (uint256 repaid, uint256 seized, uint256 protocolFee);
    function enlistToCross(address user, address asset) external returns (Lot memory lot);
    function settleFromCross(address user, address asset, uint256 usdcProceeds, uint256 collateralReturned) external;

    // ------------------------------------------------------------------ views
    function positionOf(address user) external view returns (Position memory);
    function borrowers() external view returns (address[] memory);
    function healthFactor(address user) external view returns (uint256);
    function riskHealthFactor(address user) external view returns (uint256);
    function collateralAssets() external view returns (address[] memory);
    function collateralConfig(address asset) external view returns (CollateralConfig memory);
    function lotOf(address user, address asset) external view returns (Lot memory);
    function supplyBalanceOf(address lender) external view returns (uint256);
    function availableLiquidity() external view returns (uint256);
    function crossVenue() external view returns (address);
    function openLots() external view returns (uint256);
}
