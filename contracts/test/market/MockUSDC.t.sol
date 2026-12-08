// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {MockUSDC} from "../../src/mocks/MockUSDC.sol";

contract MockUSDCTest is Test {
    MockUSDC usdc;

    function setUp() public {
        usdc = new MockUSDC();
    }

    function test_metadata() public view {
        assertEq(usdc.name(), "Gapguard Test USDC");
        assertEq(usdc.symbol(), "gtUSDC");
        assertEq(usdc.decimals(), 6);
    }

    function test_mintIsOpen() public {
        address anyone = makeAddr("anyone");
        address to = makeAddr("to");
        vm.prank(anyone);
        usdc.mint(to, 1_000e6);
        assertEq(usdc.balanceOf(to), 1_000e6);
        assertEq(usdc.totalSupply(), 1_000e6);
    }

    function testFuzz_mintAndTransfer(address to, uint96 amount) public {
        vm.assume(to != address(0) && to != address(this));
        usdc.mint(address(this), amount);
        assertTrue(usdc.transfer(to, amount));
        assertEq(usdc.balanceOf(to), amount);
        assertEq(usdc.balanceOf(address(this)), 0);
    }
}
