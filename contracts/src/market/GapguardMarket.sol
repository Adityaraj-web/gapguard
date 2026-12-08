// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IERC20Metadata} from "@openzeppelin/contracts/token/ERC20/extensions/IERC20Metadata.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {IGapguardMarket} from "../interfaces/IGapguardMarket.sol";
import {ICrossVenue} from "../interfaces/ICrossVenue.sol";
import {IGapguardOracle} from "../interfaces/IGapguardOracle.sol";
import {Phase, Quote, RiskLevel} from "../lib/Types.sol";
import {LiquidationMath as LM} from "./LiquidationMath.sol";

/// @title GapguardMarket — minimal USDC lending market with weekend risk mode (F05 L4)
/// @notice Lenders supply USDC (1 unit = 1 USDC, no interest, D-017). Borrowers post listed stock tokens and borrow
///         USDC. Health factors use LiquidationMath (the Aave V4 mirror proven on a Base fork, F05 L3):
///         - borrow and withdraw checks: GapguardOracle borrowPrice, debt + pending debt, HF >= 1 after the action;
///         - liquidation: liquidationPrice and normal debt only.
///         Debt is valued at a constant DEBT_PRICE (Q3).
contract GapguardMarket is IGapguardMarket, Ownable, ReentrancyGuard {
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

    mapping(address asset => CollateralConfig) internal _config;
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

    mapping(address user => mapping(address asset => Lot)) internal _lots;
    uint256 public openLots;

    address[] internal _borrowers;
    mapping(address user => uint256) internal _borrowerSlot; // index + 1

    constructor(IERC20 usdc_, IGapguardOracle oracle_, address feeRecipient_, LM.LiquidationConfig memory cfg)
        Ownable(msg.sender)
    {
        if (address(usdc_) == address(0)) revert InvalidAddress(address(0));
        if (address(oracle_) == address(0)) revert InvalidAddress(address(0));
        if (feeRecipient_ == address(0)) revert InvalidAddress(address(0));
        uint8 d = IERC20Metadata(address(usdc_)).decimals();
        if (d > 18) revert BadDecimals(d);
        LM.validateLiquidationConfig(cfg);
        usdc = usdc_;
        usdcDecimals = d;
        oracle = oracle_;
        feeRecipient = feeRecipient_;
        liquidationConfig = cfg;
        emit FeeRecipientSet(feeRecipient_);
        emit LiquidationConfigSet(cfg.targetHealthFactor, cfg.healthFactorForMaxBonus, cfg.liquidationBonusFactor);
    }

    // ------------------------------------------------------------------ owner

    /// @notice List a collateral asset. F20 reserve checks (Spoke._validateDynamicReserveConfig) plus cf > 0;
    ///         decimals are read once (<= 18, SpokeUtils.toValue); the oracle must already price the asset.
    function listCollateral(address asset, uint256 cf, uint256 maxBonus, uint256 liqFee)
        external
        onlyOwner
        nonReentrant
    {
        if (_config[asset].listed) revert AlreadyListed(asset);
        if (cf == 0) revert InvalidConfig();
        LM.validateCollateralConfig(cf, maxBonus, liqFee);
        uint8 d = IERC20Metadata(asset).decimals();
        if (d > 18) revert BadDecimals(d);
        oracle.price(asset); // reverts if the oracle has no feed for it
        _config[asset] = CollateralConfig(true, d, uint16(cf), uint16(maxBonus), uint16(liqFee));
        _assets.push(asset);
        emit CollateralListed(asset, d, cf, maxBonus, liqFee);
    }

    function setLiquidationConfig(LM.LiquidationConfig calldata cfg) external onlyOwner nonReentrant {
        LM.validateLiquidationConfig(cfg);
        liquidationConfig = cfg;
        emit LiquidationConfigSet(cfg.targetHealthFactor, cfg.healthFactorForMaxBonus, cfg.liquidationBonusFactor);
    }

    function setStressCfMultiplierBps(uint256 bps) external onlyOwner nonReentrant {
        if (bps > BPS) revert InvalidConfig();
        stressCfMultiplierBps = bps;
        emit StressCfMultiplierSet(bps);
    }

    /// @notice The opening-cross venue (F06). Never the market or address(0) (amendment 5); unset until first set.
    ///         It may replace one venue with another only while no lot is open (owner amendment; invariant I5).
    function setCrossVenue(address venue) external onlyOwner nonReentrant {
        _checkAccount(venue);
        if (openLots > 0 || totalPending > 0) revert VenueHasOpenLots(openLots);
        crossVenue = venue;
        emit CrossVenueSet(venue);
    }

    function setFeeRecipient(address recipient) external onlyOwner nonReentrant {
        _checkAccount(recipient);
        feeRecipient = recipient;
        emit FeeRecipientSet(recipient);
    }

    // ------------------------------------------------------------------ lenders

    function supply(uint256 amount) external nonReentrant {
        if (amount == 0) revert InvalidAmount();
        supplyBalanceOf[msg.sender] += amount;
        totalSupplied += amount;
        emit Supplied(msg.sender, amount);
        usdc.safeTransferFrom(msg.sender, address(this), amount);
    }

    /// @notice Withdraw supplied USDC, up to the caller's balance and the liquidity not owed to borrowers as surplus.
    function withdraw(uint256 amount) external nonReentrant {
        if (amount == 0) revert InvalidAmount();
        uint256 bal = supplyBalanceOf[msg.sender];
        if (amount > bal) revert InsufficientBalance(bal);
        _checkLiquidity(amount);
        supplyBalanceOf[msg.sender] = bal - amount;
        totalWithdrawn += amount;
        emit Withdrawn(msg.sender, amount);
        usdc.safeTransfer(msg.sender, amount);
    }

    // ------------------------------------------------------------------ borrowers

    function depositCollateral(address asset, uint256 amount) external nonReentrant {
        _checkListed(asset);
        if (amount == 0) revert InvalidAmount();
        collateralOf[msg.sender][asset] += amount;
        totalCollateral[asset] += amount;
        emit CollateralDeposited(msg.sender, asset, amount);
        IERC20(asset).safeTransferFrom(msg.sender, address(this), amount);
    }

    function withdrawCollateral(address asset, uint256 amount) external nonReentrant {
        _checkListed(asset);
        if (amount == 0) revert InvalidAmount();
        uint256 bal = collateralOf[msg.sender][asset];
        if (amount > bal) revert InsufficientBalance(bal);
        collateralOf[msg.sender][asset] = bal - amount;
        totalCollateral[asset] -= amount;
        _requireRiskHf(msg.sender);
        emit CollateralWithdrawn(msg.sender, asset, amount);
        IERC20(asset).safeTransfer(msg.sender, amount);
    }

    function borrow(uint256 amount) external nonReentrant {
        if (amount == 0) revert InvalidAmount();
        _checkLiquidity(amount);
        debtOf[msg.sender] += amount;
        totalDebt += amount;
        _requireRiskHf(msg.sender);
        _syncBorrower(msg.sender);
        emit Borrowed(msg.sender, amount);
        usdc.safeTransfer(msg.sender, amount);
    }

    /// @notice Repay up to `amount` of `onBehalfOf`'s debt (anyone may repay); returns what was repaid.
    function repay(uint256 amount, address onBehalfOf) external nonReentrant returns (uint256 repaid) {
        if (amount == 0) revert InvalidAmount();
        uint256 debt = debtOf[onBehalfOf];
        if (debt == 0) revert NoDebt();
        repaid = amount < debt ? amount : debt;
        debtOf[onBehalfOf] = debt - repaid;
        totalDebt -= repaid;
        _syncBorrower(onBehalfOf);
        emit Repaid(msg.sender, onBehalfOf, repaid);
        usdc.safeTransferFrom(msg.sender, address(this), repaid);
    }

    // ------------------------------------------------------------------ liquidation

    /// @notice Liquidate `user`'s `asset` collateral, repaying at most `maxRepay` USDC (Aave V4 liquidationCall with
    ///         receiveShares = false; LiquidationMath decides repay, seized, the liquidator's part and the fee).
    ///         OPEN and FROZEN: normal path at liquidationPrice. RESUMING: reverts UseOpeningCross when a cross venue
    ///         is set (the venue enlists instead); after crossEndsAt the phase is OPEN again and the normal path applies.
    function liquidate(address user, address asset, uint256 maxRepay)
        external
        nonReentrant
        returns (uint256 repaid, uint256 seized, uint256 protocolFee)
    {
        if (crossVenue != address(0) && oracle.phase() == Phase.RESUMING) {
            revert UseOpeningCross();
        }
        if (user == msg.sender) revert SelfLiquidation();
        if (maxRepay == 0) revert InvalidAmount();
        (LM.Amounts memory a, LM.AccountData memory acct) = _liquidationAmounts(user, asset, maxRepay);

        _takeCollateral(user, asset, a.seized);
        debtOf[user] -= a.repay;
        totalDebt -= a.repay;
        _recordBadDebt(user);
        _syncBorrower(user);
        emit Liquidated(
            user,
            asset,
            msg.sender,
            a.repay,
            a.seized,
            a.toLiquidator,
            a.protocolFee,
            a.liquidationBonus,
            acct.healthFactor
        );

        usdc.safeTransferFrom(msg.sender, address(this), a.repay);
        IERC20(asset).safeTransfer(msg.sender, a.toLiquidator);
        if (a.protocolFee > 0) IERC20(asset).safeTransfer(feeRecipient, a.protocolFee);
        return (a.repay, a.seized, a.protocolFee);
    }

    // ------------------------------------------------------------------ opening cross (F06 hooks)

    /// @notice Called by the cross venue during RESUMING: computes the liquidation at liquidationPrice with maxRepay =
    ///         max (the full Aave-mirror amount), moves `seized` (fee included, Q4) to the venue, marks `repay` as
    ///         pending debt, stores the lot, then calls venue.onEnlist (checks-effects-interactions).
    function enlistToCross(address user, address asset) external nonReentrant returns (Lot memory lot) {
        address venue = crossVenue;
        if (msg.sender != venue) revert NotCrossVenue();
        if (oracle.phase() != Phase.RESUMING) revert NotResuming();
        if (_lots[user][asset].venue != address(0)) revert AlreadyEnlisted();
        (LM.Amounts memory a, LM.AccountData memory acct) = _liquidationAmounts(user, asset, type(uint256).max);

        _takeCollateral(user, asset, a.seized);
        debtOf[user] -= a.repay;
        totalDebt -= a.repay;
        pendingOf[user] += a.repay;
        totalPending += a.repay;
        lot = Lot(venue, oracle.quote(asset).closureId, a.repay, a.seized, a.protocolFee);
        _lots[user][asset] = lot;
        ++openLots;
        emit Enlisted(user, asset, lot.closureId, a.repay, a.seized, a.protocolFee, acct.healthFactor);

        IERC20(asset).safeTransfer(venue, a.seized);
        ICrossVenue(venue).onEnlist(user, asset, lot.closureId, a.repay, a.seized);
    }

    /// @notice Called by the cross venue, in any phase, to close a lot: `usdcProceeds` repay the pending debt first and
    ///         any excess becomes the borrower's surplus; `collateralReturned` (<= lot.seized) goes back to the
    ///         position; unpaid pending debt returns to normal debt; then the bad-debt check.
    function settleFromCross(address user, address asset, uint256 usdcProceeds, uint256 collateralReturned)
        external
        nonReentrant
    {
        if (msg.sender != crossVenue) revert NotCrossVenue();
        Lot memory lot = _lots[user][asset];
        if (lot.venue == address(0)) revert NoLot();
        if (collateralReturned > lot.seized) revert BadSettlement();
        delete _lots[user][asset];
        --openLots;

        uint256 paid = usdcProceeds < lot.repay ? usdcProceeds : lot.repay;
        uint256 unpaid = lot.repay - paid;
        uint256 surplus = usdcProceeds - paid;
        pendingOf[user] -= lot.repay;
        totalPending -= lot.repay;
        debtOf[user] += unpaid;
        totalDebt += unpaid;
        surplusOf[user] += surplus;
        totalSurplus += surplus;
        collateralOf[user][asset] += collateralReturned;
        totalCollateral[asset] += collateralReturned;
        _recordBadDebt(user);
        _syncBorrower(user);
        emit Settled(user, asset, lot.closureId, usdcProceeds, collateralReturned, paid, unpaid, surplus);

        if (usdcProceeds > 0) usdc.safeTransferFrom(msg.sender, address(this), usdcProceeds);
        if (collateralReturned > 0) IERC20(asset).safeTransferFrom(msg.sender, address(this), collateralReturned);
    }

    /// @notice Withdraw the caller's surplus from cross settlements.
    function withdrawSurplus() external nonReentrant returns (uint256 amount) {
        amount = surplusOf[msg.sender];
        if (amount == 0) revert InvalidAmount();
        surplusOf[msg.sender] = 0;
        totalSurplus -= amount;
        emit SurplusWithdrawn(msg.sender, amount);
        usdc.safeTransfer(msg.sender, amount);
    }

    // ------------------------------------------------------------------ views

    function positionOf(address user) external view returns (Position memory p) {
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
            CollateralConfig memory c = _config[a];
            colls[i] =
                LM.MarketCollateral(amount, q.borrowPrice, c.decimals, _riskCf(c.collateralFactor, q.riskLevel), 0, 0);
        }
        return LM.marketAccountData(colls, debtOf[user] + pendingOf[user], DEBT_PRICE, usdcDecimals).healthFactor;
    }

    function lotOf(address user, address asset) external view returns (Lot memory) {
        return _lots[user][asset];
    }

    function collateralAssets() external view returns (address[] memory) {
        return _assets;
    }

    function collateralConfig(address asset) external view returns (CollateralConfig memory) {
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
            CollateralConfig memory c = _config[a];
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

    /// The checks of LL._validateLiquidationCall (F20: listed, supplied > 0, debt > 0; F5: HF < 1) and the amounts at
    /// liquidationPrice with normal debt only (Q5).
    function _liquidationAmounts(address user, address asset, uint256 maxRepay)
        internal
        view
        returns (LM.Amounts memory a, LM.AccountData memory acct)
    {
        _checkListed(asset);
        if (collateralOf[user][asset] == 0) revert NoCollateral();
        uint256 debt = debtOf[user];
        if (debt == 0) revert NoDebt();
        (LM.MarketCollateral[] memory colls, uint256 idx) = _liquidationCollaterals(user, asset);
        acct = LM.marketAccountData(colls, debt, DEBT_PRICE, usdcDecimals);
        if (acct.healthFactor >= LM.HEALTH_FACTOR_LIQUIDATION_THRESHOLD) {
            revert NotLiquidatable(acct.healthFactor);
        }
        (a,) = LM.marketLiquidation(colls, idx, debt, DEBT_PRICE, usdcDecimals, maxRepay, liquidationConfig);
    }

    function _takeCollateral(address user, address asset, uint256 amount) internal {
        collateralOf[user][asset] -= amount;
        totalCollateral[asset] -= amount;
    }

    /// Bad debt (F05 L4, F18): a position with debt left, no collateral in the market and no lot at the cross venue
    /// (pending == 0: a lot may still return collateral) moves its debt to badDebt. Not socialised (D-017).
    function _recordBadDebt(address user) internal {
        uint256 debt = debtOf[user];
        if (debt == 0 || pendingOf[user] != 0) return;
        for (uint256 i; i < _assets.length; ++i) {
            if (collateralOf[user][_assets[i]] != 0) return;
        }
        debtOf[user] = 0;
        totalDebt -= debt;
        badDebt += debt;
        emit BadDebtRecorded(user, debt);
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
        if (hf < LM.HEALTH_FACTOR_LIQUIDATION_THRESHOLD) revert HealthFactorBelowOne(hf);
    }

    function _checkLiquidity(uint256 amount) internal view {
        uint256 available = availableLiquidity();
        if (amount > available) revert InsufficientLiquidity(available);
    }

    function _checkListed(address asset) internal view {
        if (!_config[asset].listed) revert NotListed(asset);
    }

    function _checkAccount(address a) internal view {
        if (a == address(0) || a == address(this)) revert InvalidAddress(a);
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
