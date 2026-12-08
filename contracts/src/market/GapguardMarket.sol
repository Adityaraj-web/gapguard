// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {IGapguardMarket} from "../interfaces/IGapguardMarket.sol";
import {IGapguardOracle} from "../interfaces/IGapguardOracle.sol";
import {Quote, RiskLevel} from "../lib/Types.sol";
import {LiquidationMath as LM} from "./LiquidationMath.sol";

/// @title GapguardMarket — minimal USDC lending market with weekend risk mode (F05 L4)
/// @notice Lenders supply USDC (1 unit = 1 USDC, no interest, D-017). Borrowers post listed stock tokens and borrow
///         USDC. Health factors use LiquidationMath (the Aave V4 mirror proven on a Base fork, F05 L3):
///         - borrow and withdraw checks: GapguardOracle borrowPrice, debt + pending debt, HF >= 1 after the action;
///         - liquidation: liquidationPrice and normal debt only.
///         Debt is valued at a constant DEBT_PRICE (Q3).
contract GapguardMarket is Ownable, ReentrancyGuard {
    using SafeERC20 for IERC20;

    uint256 public constant DEBT_PRICE = 1e8; // MockUSDC at $1 (Q3; Aave uses the capped USDC/USD feed)
    uint256 private constant BPS = 10_000;

    IERC20 public immutable usdc;
    uint8 public immutable usdcDecimals;
    IGapguardOracle public immutable oracle;

    address public feeRecipient;
    address public crossVenue;
    LM.LiquidationConfig public liquidationConfig;
    uint256 public stressCfMultiplierBps = 8000;

    mapping(address asset => IGapguardMarket.CollateralConfig) internal _config;
    address[] internal _assets;

    mapping(address user => mapping(address asset => uint256)) public collateralOf;
    mapping(address asset => uint256) public totalCollateral;
    mapping(address user => uint256) public debtOf;
    mapping(address user => uint256) public pendingOf;
    mapping(address user => uint256) public surplusOf;
    mapping(address lender => uint256) public supplyBalanceOf;

    uint256 public totalSupplied;
    uint256 public totalWithdrawn;
    uint256 public totalDebt;
    uint256 public totalPending;
    uint256 public badDebt;
    uint256 public totalSurplus;

    address[] internal _borrowers;
    mapping(address user => uint256) internal _borrowerSlot; // index + 1

    constructor(IERC20 usdc_, IGapguardOracle oracle_, address feeRecipient_, LM.LiquidationConfig memory cfg)
        Ownable(msg.sender)
    {
        if (address(usdc_) == address(0)) revert IGapguardMarket.InvalidAddress(address(0));
        if (address(oracle_) == address(0)) revert IGapguardMarket.InvalidAddress(address(0));
        if (feeRecipient_ == address(0)) revert IGapguardMarket.InvalidAddress(address(0));
        uint8 d = IERC20Metadata(address(usdc_)).decimals();
        if (d > 18) revert IGapguardMarket.BadDecimals(d);
        LM.validateLiquidationConfig(cfg);
        usdc = usdc_;
        usdcDecimals = d;
        oracle = oracle_;
        feeRecipient = feeRecipient_;
        liquidationConfig = cfg;
        emit IGapguardMarket.FeeRecipientSet(feeRecipient_);
        emit IGapguardMarket.LiquidationConfigSet(
            cfg.targetHealthFactor, cfg.healthFactorForMaxBonus, cfg.liquidationBonusFactor
        );
    }

    // ------------------------------------------------------------------ owner

    /// @notice List a collateral asset. F20 reserve checks (Spoke._validateDynamicReserveConfig) plus cf > 0;
    ///         decimals are read once (<= 18, SpokeUtils.toValue); the oracle must already price the asset.
    function listCollateral(address asset, uint256 cf, uint256 maxBonus, uint256 liqFee)
        external
        onlyOwner
        nonReentrant
    {
        if (_config[asset].listed) revert IGapguardMarket.AlreadyListed(asset);
        if (cf == 0) revert IGapguardMarket.InvalidConfig();
        LM.validateCollateralConfig(cf, maxBonus, liqFee);
        uint8 d = IERC20Metadata(asset).decimals();
        if (d > 18) revert IGapguardMarket.BadDecimals(d);
        oracle.price(asset); // reverts if the oracle has no feed for it
        _config[asset] = IGapguardMarket.CollateralConfig(true, d, uint16(cf), uint16(maxBonus), uint16(liqFee));
        _assets.push(asset);
        emit IGapguardMarket.CollateralListed(asset, d, cf, maxBonus, liqFee);
    }

    function setLiquidationConfig(LM.LiquidationConfig calldata cfg) external onlyOwner nonReentrant {
        LM.validateLiquidationConfig(cfg);
        liquidationConfig = cfg;
        emit IGapguardMarket.LiquidationConfigSet(
            cfg.targetHealthFactor, cfg.healthFactorForMaxBonus, cfg.liquidationBonusFactor
        );
    }

    function setStressCfMultiplierBps(uint256 bps) external onlyOwner nonReentrant {
        if (bps > BPS) revert IGapguardMarket.InvalidConfig();
        stressCfMultiplierBps = bps;
        emit IGapguardMarket.StressCfMultiplierSet(bps);
    }

    /// @notice The opening-cross venue (F06). Never the market or address(0) (amendment 5); unset until first set.
    function setCrossVenue(address venue) external onlyOwner nonReentrant {
        _checkAccount(venue);
        crossVenue = venue;
        emit IGapguardMarket.CrossVenueSet(venue);
    }

    function setFeeRecipient(address recipient) external onlyOwner nonReentrant {
        _checkAccount(recipient);
        feeRecipient = recipient;
        emit IGapguardMarket.FeeRecipientSet(recipient);
    }

    // ------------------------------------------------------------------ lenders

    function supply(uint256 amount) external nonReentrant {
        if (amount == 0) revert IGapguardMarket.InvalidAmount();
        supplyBalanceOf[msg.sender] += amount;
        totalSupplied += amount;
        emit IGapguardMarket.Supplied(msg.sender, amount);
        usdc.safeTransferFrom(msg.sender, address(this), amount);
    }

    /// @notice Withdraw supplied USDC, up to the caller's balance and the liquidity not owed to borrowers as surplus.
    function withdraw(uint256 amount) external nonReentrant {
        if (amount == 0) revert IGapguardMarket.InvalidAmount();
        uint256 bal = supplyBalanceOf[msg.sender];
        if (amount > bal) revert IGapguardMarket.InsufficientBalance(bal);
        _checkLiquidity(amount);
        supplyBalanceOf[msg.sender] = bal - amount;
        totalWithdrawn += amount;
        emit IGapguardMarket.Withdrawn(msg.sender, amount);
        usdc.safeTransfer(msg.sender, amount);
    }

    // ------------------------------------------------------------------ borrowers

    function depositCollateral(address asset, uint256 amount) external nonReentrant {
        _checkListed(asset);
        if (amount == 0) revert IGapguardMarket.InvalidAmount();
        collateralOf[msg.sender][asset] += amount;
        totalCollateral[asset] += amount;
        emit IGapguardMarket.CollateralDeposited(msg.sender, asset, amount);
        IERC20(asset).safeTransferFrom(msg.sender, address(this), amount);
    }

    function withdrawCollateral(address asset, uint256 amount) external nonReentrant {
        _checkListed(asset);
        if (amount == 0) revert IGapguardMarket.InvalidAmount();
        uint256 bal = collateralOf[msg.sender][asset];
        if (amount > bal) revert IGapguardMarket.InsufficientBalance(bal);
        collateralOf[msg.sender][asset] = bal - amount;
        totalCollateral[asset] -= amount;
        _requireRiskHf(msg.sender);
        emit IGapguardMarket.CollateralWithdrawn(msg.sender, asset, amount);
        IERC20(asset).safeTransfer(msg.sender, amount);
    }

    function borrow(uint256 amount) external nonReentrant {
        if (amount == 0) revert IGapguardMarket.InvalidAmount();
        _checkLiquidity(amount);
        debtOf[msg.sender] += amount;
        totalDebt += amount;
        _requireRiskHf(msg.sender);
        _syncBorrower(msg.sender);
        emit IGapguardMarket.Borrowed(msg.sender, amount);
        usdc.safeTransfer(msg.sender, amount);
    }

    /// @notice Repay up to `amount` of `onBehalfOf`'s debt (anyone may repay); returns what was repaid.
    function repay(uint256 amount, address onBehalfOf) external nonReentrant returns (uint256 repaid) {
        if (amount == 0) revert IGapguardMarket.InvalidAmount();
        uint256 debt = debtOf[onBehalfOf];
        if (debt == 0) revert IGapguardMarket.NoDebt();
        repaid = amount < debt ? amount : debt;
        debtOf[onBehalfOf] = debt - repaid;
        totalDebt -= repaid;
        _syncBorrower(onBehalfOf);
        emit IGapguardMarket.Repaid(msg.sender, onBehalfOf, repaid);
        usdc.safeTransferFrom(msg.sender, address(this), repaid);
    }

    // ------------------------------------------------------------------ views

    function positionOf(address user) external view returns (IGapguardMarket.Position memory p) {
        p.debt = debtOf[user];
        p.pending = pendingOf[user];
        p.surplus = surplusOf[user];
        p.assets = _assets;
        p.amounts = new uint256[](_assets.length);
        for (uint256 i; i < _assets.length; ++i) {
            p.amounts[i] = collateralOf[user][_assets[i]];
        }
    }

    function borrowers() external view returns (address[] memory) {
        return _borrowers;
    }

    /// @notice Liquidation health factor (WAD): liquidationPrice, full collateral factors, normal debt only (Q5).
    function healthFactor(address user) external view returns (uint256) {
        return _liquidationAccount(user).healthFactor;
    }

    /// @notice Risk health factor (WAD) for borrow and withdraw checks: borrowPrice, the CF of the asset's risk level
    ///         (STRESS: x stressCfMultiplierBps; PAUSED: 0), debt + pending debt.
    function riskHealthFactor(address user) public view returns (uint256) {
        LM.MarketCollateral[] memory colls = new LM.MarketCollateral[](_assets.length);
        for (uint256 i; i < _assets.length; ++i) {
            address a = _assets[i];
            uint256 amount = collateralOf[user][a];
            if (amount == 0) continue;
            Quote memory q = oracle.quote(a);
            IGapguardMarket.CollateralConfig memory c = _config[a];
            colls[i] =
                LM.MarketCollateral(amount, q.borrowPrice, c.decimals, _riskCf(c.collateralFactor, q.riskLevel), 0, 0);
        }
        return LM.marketAccountData(colls, debtOf[user] + pendingOf[user], DEBT_PRICE, usdcDecimals).healthFactor;
    }

    function collateralAssets() external view returns (address[] memory) {
        return _assets;
    }

    function collateralConfig(address asset) external view returns (IGapguardMarket.CollateralConfig memory) {
        return _config[asset];
    }

    /// @notice USDC the market can lend or pay out to lenders: its balance minus borrowers' surplus.
    function availableLiquidity() public view returns (uint256) {
        uint256 bal = usdc.balanceOf(address(this));
        return bal > totalSurplus ? bal - totalSurplus : 0;
    }

    // ------------------------------------------------------------------ internal

    function _liquidationAccount(address user) internal view returns (LM.AccountData memory) {
        (LM.MarketCollateral[] memory colls,) = _liquidationCollaterals(user, address(0));
        return LM.marketAccountData(colls, debtOf[user], DEBT_PRICE, usdcDecimals);
    }

    /// The user's collaterals at liquidationPrice with their full configs; `index` is `asset`'s position.
    function _liquidationCollaterals(address user, address asset)
        internal
        view
        returns (LM.MarketCollateral[] memory colls, uint256 index)
    {
        colls = new LM.MarketCollateral[](_assets.length);
        for (uint256 i; i < _assets.length; ++i) {
            address a = _assets[i];
            if (a == asset) index = i;
            uint256 amount = collateralOf[user][a];
            if (amount == 0) continue;
            IGapguardMarket.CollateralConfig memory c = _config[a];
            colls[i] = LM.MarketCollateral(
                amount,
                oracle.liquidationPrice(a),
                c.decimals,
                c.collateralFactor,
                c.maxLiquidationBonus,
                c.liquidationFee
            );
        }
    }

    /// Risk mode (F05 L4): NORMAL counts the full CF, STRESS cf * stressCfMultiplierBps / 1e4 (floor), PAUSED 0 (an
    /// asset with CF 0 is left out of the sum, F2). For borrow and withdraw checks only.
    function _riskCf(uint256 cf, RiskLevel level) internal view returns (uint256) {
        if (level == RiskLevel.NORMAL) return cf;
        if (level == RiskLevel.STRESS) return cf * stressCfMultiplierBps / BPS;
        return 0;
    }

    function _requireRiskHf(address user) internal view {
        if (debtOf[user] + pendingOf[user] == 0) return;
        uint256 hf = riskHealthFactor(user);
        if (hf < LM.HEALTH_FACTOR_LIQUIDATION_THRESHOLD) revert IGapguardMarket.HealthFactorBelowOne(hf);
    }

    function _checkLiquidity(uint256 amount) internal view {
        uint256 available = availableLiquidity();
        if (amount > available) revert IGapguardMarket.InsufficientLiquidity(available);
    }

    function _checkListed(address asset) internal view {
        if (!_config[asset].listed) revert IGapguardMarket.NotListed(asset);
    }

    function _checkAccount(address a) internal view {
        if (a == address(0) || a == address(this)) revert IGapguardMarket.InvalidAddress(a);
    }

    /// Keep `borrowers()` equal to the users with debt + pending > 0 (swap-and-pop on removal).
    function _syncBorrower(address user) internal {
        bool owes = debtOf[user] + pendingOf[user] > 0;
        uint256 slot = _borrowerSlot[user];
        if (owes && slot == 0) {
            _borrowers.push(user);
            _borrowerSlot[user] = _borrowers.length;
        } else if (!owes && slot != 0) {
            address last = _borrowers[_borrowers.length - 1];
            _borrowers[slot - 1] = last;
            _borrowerSlot[last] = slot;
            _borrowers.pop();
            delete _borrowerSlot[user];
        }
    }
}
