// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {MarketFixture} from "./utils/MarketFixture.sol";

/// Cross-user fuzz (F05 spec §6): no action other than liquidation or settlement changes another user's balances;
/// HF >= 1 after every accepted borrow or withdraw. Plus amendment 6: a direct USDC donation makes I1's left side
/// strictly greater, and nothing breaks.
contract GapguardMarketFuzzTest is MarketFixture {
    struct Snap {
        uint256 collT;
        uint256 collA;
        uint256 supplyBal;
        uint256 surplus;
        uint256 debt;
        uint256 pending;
        uint256 usdcBal;
        uint256 tslaBal;
    }

    function _snap(address u) internal view returns (Snap memory s) {
        s = Snap(
            market.collateralOf(u, address(tsla)),
            market.collateralOf(u, address(amzn)),
            market.supplyBalanceOf(u),
            market.surplusOf(u),
            market.debtOf(u),
            market.pendingOf(u),
            usdc.balanceOf(u),
            tsla.balanceOf(u)
        );
    }

    function _eq(Snap memory a, Snap memory b) internal pure {
        assertEq(a.collT, b.collT, "collateral TSLA");
        assertEq(a.collA, b.collA, "collateral AMZN");
        assertEq(a.supplyBal, b.supplyBal, "supply balance");
        assertEq(a.surplus, b.surplus, "surplus");
        assertEq(a.debt, b.debt, "debt");
        assertEq(a.pending, b.pending, "pending");
        assertEq(a.usdcBal, b.usdcBal, "USDC wallet");
        assertEq(a.tslaBal, b.tslaBal, "TSLA wallet");
    }

    function testFuzz_otherUsersBalancesUnchanged(uint8 action, uint256 amount, uint256 phaseSeed) public {
        // bob: a lender, a borrower, collateral in both assets
        _supply(bob, 5_000e6);
        _deposit(bob, tsla, 3e18);
        _deposit(bob, amzn, 2e18);
        _borrow(bob, 500e6);
        // alice has her own position
        _deposit(alice, tsla, 5e18);
        _borrow(alice, 300e6);
        uint256 ph = phaseSeed % 3;
        if (ph == 1) vm.warp(w.freezeStart);
        if (ph == 2) vm.warp(w.resumeAt);
        Snap memory before = _snap(bob);

        amount = bound(amount, 1, 5_000e6);
        usdc.mint(alice, amount);
        tsla.mint(alice, 1e18);
        vm.startPrank(alice);
        usdc.approve(address(market), type(uint256).max);
        tsla.approve(address(market), type(uint256).max);
        uint8 a = action % 8;
        if (a == 0) {
            market.supply(amount);
        } else if (a == 1) {
            try market.withdraw(amount) {} catch {}
        } else if (a == 2) {
            market.depositCollateral(address(tsla), 1e18);
        } else if (a == 3) {
            try market.withdrawCollateral(address(tsla), bound(amount, 1, 5e18)) {} catch {}
        } else if (a == 4) {
            try market.borrow(amount) {} catch {}
        } else if (a == 5) {
            try market.repay(amount, alice) {} catch {}
        } else if (a == 6) {
            try market.withdrawSurplus() {} catch {}
        } else {
            market.repay(bound(amount, 1, 500e6), bob); // repaying for bob lowers his debt: his balances change by design
        }
        vm.stopPrank();

        Snap memory afterS = _snap(bob);
        if (a == 7) {
            // only bob's debt changes, by exactly what alice paid
            assertEq(before.debt - afterS.debt, bound(amount, 1, 500e6));
            afterS.debt = before.debt;
        }
        _eq(before, afterS);
    }

    function testFuzz_hfAtLeastOneAfterBorrowOrWithdraw(
        uint256 collT,
        uint256 collA,
        uint256 priceT,
        uint256 borrowAmt,
        uint256 withdrawAmt,
        uint8 phaseSeed,
        uint8 mode
    ) public {
        collT = bound(collT, 0, 100e18);
        collA = bound(collA, 0, 100e18);
        if (collT > 0) _deposit(alice, tsla, collT);
        if (collA > 0) _deposit(alice, amzn, collA);
        _priceTsla(bound(priceT, 1e8, 2 * P_TSLA));
        uint256 ph = phaseSeed % 3;
        if (ph > 0) {
            vm.warp(ph == 1 ? w.freezeStart : w.resumeAt);
            if (mode % 3 < 2) _band(address(tsla), P_TSLA, LO, HI, FB, mode % 2);
        }
        vm.prank(alice);
        try market.borrow(bound(borrowAmt, 1, 100_000e6)) {
            assertGe(market.riskHealthFactor(alice), 1e18, "HF >= 1 after borrow");
        } catch {}
        vm.prank(alice);
        try market.withdrawCollateral(address(tsla), bound(withdrawAmt, 1, collT + 1)) {
            if (market.debtOf(alice) > 0) assertGe(market.riskHealthFactor(alice), 1e18, "HF >= 1 after withdraw");
        } catch {}
    }

    /// Amendment 6: I1 is exact under the handler; a direct donation only makes the left side strictly greater.
    function test_donation_lhsStrictlyGreater_nothingBreaks() public {
        _deposit(alice, tsla, 10e18);
        _borrow(alice, 1_000e6);
        uint256 rhs = market.totalSupplied() - market.totalWithdrawn();
        assertEq(_lhs(), rhs);
        usdc.mint(address(market), 123e6); // donation
        assertEq(_lhs(), rhs + 123e6);
        assertGt(_lhs(), rhs);
        // nothing breaks: the donation is just extra liquidity, never anyone's balance
        assertEq(market.supplyBalanceOf(lender), 1_000_000e6);
        vm.prank(lender);
        market.withdraw(999_000e6);
        vm.startPrank(alice);
        usdc.approve(address(market), type(uint256).max);
        market.repay(1_000e6, alice);
        market.withdrawCollateral(address(tsla), 10e18);
        vm.stopPrank();
        assertEq(_lhs(), market.totalSupplied() - market.totalWithdrawn() + 123e6);
    }

    function _lhs() internal view returns (uint256) {
        return usdc.balanceOf(address(market)) + market.totalDebt() + market.totalPending() + market.badDebt()
            - market.totalSurplus();
    }
}
