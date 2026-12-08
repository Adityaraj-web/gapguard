// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {GapguardMarket} from "../../src/market/GapguardMarket.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";
import {MockStock} from "../mocks/MockStock.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {IGapguardOracle} from "../../src/interfaces/IGapguardOracle.sol";
import {MarketFixture} from "./utils/MarketFixture.sol";
import {AaveParams} from "./utils/AaveParams.sol";

contract GapguardMarketCoreTest is MarketFixture {
    // ------------------------------------------------------------------ deployment and listing

    function test_constructor_checks() public {
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(0)));
        new GapguardMarket(usdc, oracle, address(0), _cfg());
        LM.LiquidationConfig memory bad = _cfg();
        bad.targetHealthFactor = 0.99e18;
        vm.expectRevert(LM.InvalidLiquidationConfig.selector);
        new GapguardMarket(usdc, oracle, feeRecipient, bad);
        assertEq(market.stressCfMultiplierBps(), 8000);
        assertEq(market.DEBT_PRICE(), 1e8);
        assertEq(market.crossVenue(), address(0));
    }

    function test_constructor_zeroAddressesAndDecimals() public {
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(0)));
        new GapguardMarket(IERC20(address(0)), oracle, feeRecipient, _cfg());
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(0)));
        new GapguardMarket(usdc, IGapguardOracle(address(0)), feeRecipient, _cfg());
        MockStock d19 = new MockStock("D19", 19);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.BadDecimals.selector, uint8(19)));
        new GapguardMarket(IERC20(address(d19)), oracle, feeRecipient, _cfg());
    }

    function test_listCollateral_fromCsv() public view {
        // aave_reserves.csv: TSLAc CF 0.65, AMZNc 0.73, bonus 0.055, fee 0.1 (F05 spec §3)
        assertEq(pT.collateralFactor, 6500);
        assertEq(pA.collateralFactor, 7300);
        assertEq(pT.maxLiquidationBonus, 10_550);
        assertEq(pT.liquidationFee, 1000);
        IGapguardMarket.CollateralConfig memory c = market.collateralConfig(address(tsla));
        assertTrue(c.listed);
        assertEq(c.decimals, 18);
        assertEq(c.collateralFactor, 6500);
        assertEq(c.maxLiquidationBonus, 10_550);
        assertEq(c.liquidationFee, 1000);
        address[] memory a = market.collateralAssets();
        assertEq(a.length, 2);
        assertEq(a[0], address(tsla));
        assertEq(a[1], address(amzn));
    }

    function test_listCollateral_validation() public {
        MockStock x = new MockStock("X", 18);
        reg.addAsset(address(x));
        // no oracle feed yet: oracle.price reverts
        vm.expectRevert();
        market.listCollateral(address(x), 6500, 10_550, 1000);
        oracle.setFeed(address(x), address(feedTsla));
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.AlreadyListed.selector, address(tsla)));
        market.listCollateral(address(tsla), 6500, 10_550, 1000);
        vm.expectRevert(IGapguardMarket.InvalidConfig.selector); // cf 0 cannot back debt
        market.listCollateral(address(x), 0, 10_550, 1000);
        vm.expectRevert(LM.InvalidCollateralConfig.selector); // F20: maxBonus.percentMulUp(cf) >= 1e4
        market.listCollateral(address(x), 9500, 10_550, 1000);
        vm.expectRevert(LM.InvalidCollateralConfig.selector);
        market.listCollateral(address(x), 6500, 9_999, 1000);
        vm.expectRevert(LM.InvalidCollateralConfig.selector);
        market.listCollateral(address(x), 6500, 10_550, 10_001);
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, alice));
        market.listCollateral(address(x), 6500, 10_550, 1000);
        MockStock d19 = new MockStock("D19", 19);
        reg.addAsset(address(d19));
        oracle.setFeed(address(d19), address(feedTsla));
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.BadDecimals.selector, uint8(19)));
        market.listCollateral(address(d19), 6500, 10_550, 1000);
        market.listCollateral(address(x), 6500, 10_550, 1000);
        assertEq(market.collateralAssets().length, 3);
    }

    function test_setters() public {
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(0)));
        market.setFeeRecipient(address(0));
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(market)));
        market.setFeeRecipient(address(market));
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(0)));
        market.setCrossVenue(address(0));
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InvalidAddress.selector, address(market)));
        market.setCrossVenue(address(market));
        vm.expectRevert(IGapguardMarket.InvalidConfig.selector);
        market.setStressCfMultiplierBps(10_001);
        LM.LiquidationConfig memory bad = _cfg();
        bad.healthFactorForMaxBonus = 1e18;
        vm.expectRevert(LM.InvalidLiquidationConfig.selector);
        market.setLiquidationConfig(bad);

        address venue = makeAddr("venue");
        vm.expectEmit(address(market));
        emit IGapguardMarket.CrossVenueSet(venue);
        market.setCrossVenue(venue);
        assertEq(market.crossVenue(), venue);
        market.setFeeRecipient(bob);
        assertEq(market.feeRecipient(), bob);
        market.setStressCfMultiplierBps(5000);
        assertEq(market.stressCfMultiplierBps(), 5000);
        LM.LiquidationConfig memory c = _cfg();
        c.targetHealthFactor = 1.3e18;
        market.setLiquidationConfig(c);
        (uint256 t,,) = market.liquidationConfig();
        assertEq(t, 1.3e18);

        vm.startPrank(alice);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, alice));
        market.setCrossVenue(venue);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, alice));
        market.setFeeRecipient(alice);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, alice));
        market.setStressCfMultiplierBps(1);
        vm.expectRevert(abi.encodeWithSelector(Ownable.OwnableUnauthorizedAccount.selector, alice));
        market.setLiquidationConfig(c);
        vm.stopPrank();
    }

    // ------------------------------------------------------------------ lenders

    function test_supply_withdraw() public {
        assertEq(market.supplyBalanceOf(lender), 1_000_000e6);
        assertEq(market.totalSupplied(), 1_000_000e6);
        vm.prank(lender);
        vm.expectEmit(address(market));
        emit IGapguardMarket.Withdrawn(lender, 400e6);
        market.withdraw(400e6);
        assertEq(usdc.balanceOf(lender), 400e6);
        assertEq(market.supplyBalanceOf(lender), 1_000_000e6 - 400e6);
        assertEq(market.totalWithdrawn(), 400e6);
        vm.prank(lender);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InsufficientBalance.selector, 999_600e6));
        market.withdraw(999_600e6 + 1);
        vm.prank(lender);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.withdraw(0);
        vm.prank(lender);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.supply(0);
    }

    function test_withdraw_insufficientLiquidity() public {
        _deposit(alice, tsla, 10_000e18);
        _borrow(alice, 900_000e6);
        assertEq(market.availableLiquidity(), 100_000e6);
        vm.prank(lender);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InsufficientLiquidity.selector, 100_000e6));
        market.withdraw(100_000e6 + 1);
        vm.prank(lender);
        market.withdraw(100_000e6);
        assertEq(market.availableLiquidity(), 0);
    }

    // ------------------------------------------------------------------ collateral

    function test_deposit_withdrawCollateral() public {
        _deposit(alice, tsla, 10e18);
        assertEq(market.collateralOf(alice, address(tsla)), 10e18);
        assertEq(market.totalCollateral(address(tsla)), 10e18);
        assertEq(tsla.balanceOf(address(market)), 10e18);
        vm.prank(alice);
        vm.expectEmit(address(market));
        emit IGapguardMarket.CollateralWithdrawn(alice, address(tsla), 4e18);
        market.withdrawCollateral(address(tsla), 4e18);
        assertEq(tsla.balanceOf(alice), 4e18);
        assertEq(market.collateralOf(alice, address(tsla)), 6e18);
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InsufficientBalance.selector, 6e18));
        market.withdrawCollateral(address(tsla), 6e18 + 1);
        vm.startPrank(alice);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.depositCollateral(address(tsla), 0);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.withdrawCollateral(address(tsla), 0);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.NotListed.selector, address(usdc)));
        market.depositCollateral(address(usdc), 1);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.NotListed.selector, address(usdc)));
        market.withdrawCollateral(address(usdc), 1);
        vm.stopPrank();
    }

    function test_withdrawCollateral_hfCheck_reverts() public {
        _deposit(alice, tsla, 10e18);
        uint256 debt = _maxDebt(5e18, P_TSLA, 6500);
        _borrow(alice, debt);
        vm.prank(alice);
        vm.expectRevert(); // HF < 1 after
        market.withdrawCollateral(address(tsla), 5e18 + 1);
        vm.prank(alice);
        market.withdrawCollateral(address(tsla), 5e18);
        assertGe(market.riskHealthFactor(alice), 1e18);
    }

    // ------------------------------------------------------------------ borrow and repay

    function test_open_borrowAtPrice_exactLimit() public {
        _deposit(alice, tsla, 10e18);
        uint256 max = _maxDebt(10e18, P_TSLA, 6500);
        assertEq(max, 2_638_246_000); // 10 * 405.884 * 0.65 = 2,638.246 USDC
        vm.prank(alice);
        vm.expectRevert(
            abi.encodeWithSelector(IGapguardMarket.HealthFactorBelowOne.selector, uint256(999_999_999_620_960_289))
        ); // F4 by hand: floor(6500e14 * 10e18 * P / ((max+1) * 1e20))
        market.borrow(max + 1);
        vm.prank(alice);
        vm.expectEmit(address(market));
        emit IGapguardMarket.Borrowed(alice, max);
        market.borrow(max);
        assertEq(market.debtOf(alice), max);
        assertEq(market.totalDebt(), max);
        assertEq(usdc.balanceOf(alice), max);
        assertEq(market.riskHealthFactor(alice), 1e18);
        assertEq(market.healthFactor(alice), 1e18);
    }

    function test_borrow_checks() public {
        vm.prank(alice);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.borrow(0);
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.HealthFactorBelowOne.selector, uint256(0)));
        market.borrow(1); // no collateral
        _deposit(alice, tsla, 1_000_000e18);
        vm.prank(alice);
        vm.expectRevert(abi.encodeWithSelector(IGapguardMarket.InsufficientLiquidity.selector, 1_000_000e6));
        market.borrow(1_000_000e6 + 1);
    }

    function test_multiCollateral_hf() public {
        _deposit(alice, tsla, 10e18);
        _deposit(alice, amzn, 10e18);
        uint256 max = _maxDebt(10e18, P_TSLA, 6500) + _maxDebt(10e18, P_AMZN, 7300);
        // the sum of two floors may be 1 unit below the joint limit; it must pass
        _borrow(alice, max);
        assertGe(market.riskHealthFactor(alice), 1e18);
    }

    function test_repay_partial_full_onBehalf() public {
        _deposit(alice, tsla, 10e18);
        _borrow(alice, 1_000e6);
        vm.startPrank(alice);
        usdc.approve(address(market), type(uint256).max);
        assertEq(market.repay(300e6, alice), 300e6);
        vm.stopPrank();
        assertEq(market.debtOf(alice), 700e6);
        // bob repays for alice, more than owed: capped at the debt
        usdc.mint(bob, 1_000e6);
        vm.startPrank(bob);
        usdc.approve(address(market), type(uint256).max);
        vm.expectEmit(address(market));
        emit IGapguardMarket.Repaid(bob, alice, 700e6);
        assertEq(market.repay(1_000e6, alice), 700e6);
        vm.expectRevert(IGapguardMarket.NoDebt.selector);
        market.repay(1, alice);
        vm.expectRevert(IGapguardMarket.InvalidAmount.selector);
        market.repay(0, alice);
        vm.stopPrank();
        assertEq(usdc.balanceOf(bob), 300e6);
        assertEq(market.debtOf(alice), 0);
        assertEq(market.totalDebt(), 0);
    }

    function test_borrowers_list() public {
        _deposit(alice, tsla, 10e18);
        _deposit(bob, tsla, 10e18);
        assertEq(market.borrowers().length, 0);
        _borrow(alice, 100e6);
        _borrow(bob, 100e6);
        _borrow(alice, 100e6);
        address[] memory b = market.borrowers();
        assertEq(b.length, 2);
        assertEq(b[0], alice);
        assertEq(b[1], bob);
        vm.startPrank(alice);
        usdc.approve(address(market), type(uint256).max);
        market.repay(200e6, alice); // full: swap-and-pop
        vm.stopPrank();
        b = market.borrowers();
        assertEq(b.length, 1);
        assertEq(b[0], bob);
        _borrow(alice, 1e6);
        b = market.borrowers();
        assertEq(b.length, 2);
        assertEq(b[1], alice);
    }

    function test_positionOf() public {
        _deposit(alice, amzn, 3e18);
        _borrow(alice, 10e6);
        IGapguardMarket.Position memory p = market.positionOf(alice);
        assertEq(p.debt, 10e6);
        assertEq(p.pending, 0);
        assertEq(p.surplus, 0);
        assertEq(p.assets.length, 2);
        assertEq(p.amounts[0], 0);
        assertEq(p.amounts[1], 3e18);
        assertEq(market.healthFactor(bob), type(uint256).max); // no debt
    }
}
