// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {BandRegistry} from "../../../src/BandRegistry.sol";
import {GapguardOracle} from "../../../src/GapguardOracle.sol";
import {ReplayFeed} from "../../../src/ReplayFeed.sol";
import {GapguardMarket} from "../../../src/market/GapguardMarket.sol";
import {LiquidationMath as LM} from "../../../src/market/LiquidationMath.sol";
import {MockUSDC} from "../../../src/mocks/MockUSDC.sol";
import {BandUpdate, Window} from "../../../src/lib/Types.sol";
import {MockStock} from "../../mocks/MockStock.sol";
import {Reports} from "../../utils/Reports.sol";
import {Schedule} from "../../utils/Schedule.sol";
import {AaveParams} from "./AaveParams.sol";

/// The real F04 stack (BandRegistry, GapguardOracle, ReplayFeed; windows from py/schedule, bands through onReport)
/// plus GapguardMarket with TSLA and AMZN listed at Base's TSLAc/AMZNc parameters.
abstract contract MarketFixture is Test {
    uint64 constant SEL = Reports.RH_TESTNET_SELECTOR;
    uint64 constant CID = 20261204; // closure 2026-12-04_07 (py/schedule/closures_upcoming.json)
    // F03 vector freeze-normal-fallback-dex_outside-min_width_off (TSLA, shipped params), as in F04's tests
    uint256 constant P_TSLA = 40_588_400_000;
    uint256 constant LO = 37_448_630_613;
    uint256 constant HI = 42_446_902_477;
    uint256 constant FB = 34_928_941_043;
    uint256 constant P_AMZN = 25_590_000_000; // aave_reserves.csv AMZNc price_usd 255.9

    address forwarder = makeAddr("forwarder");
    address feeRecipient = makeAddr("feeRecipient");
    address lender = makeAddr("lender");
    address alice = makeAddr("alice");
    address bob = makeAddr("bob");
    address liquidator = makeAddr("liquidator");

    MockUSDC usdc;
    MockStock tsla;
    MockStock amzn;
    BandRegistry reg;
    GapguardOracle oracle;
    ReplayFeed feedTsla;
    ReplayFeed feedAmzn;
    GapguardMarket market;
    Window w;
    AaveParams.Reserve pT;
    AaveParams.Reserve pA;

    function setUp() public virtual {
        vm.warp(1_796_000_000);
        usdc = new MockUSDC();
        tsla = new MockStock("TSLA", 18);
        amzn = new MockStock("AMZN", 18);
        reg = new BandRegistry(forwarder, SEL);
        Window[] memory ws = Schedule.load();
        (w,) = Schedule.find(ws, CID);
        Window[] memory b = new Window[](2);
        b[0] = ws[0];
        b[1] = ws[1];
        reg.addWindows(b);
        reg.addAsset(address(tsla));
        reg.addAsset(address(amzn));
        oracle = new GapguardOracle(reg);
        feedTsla = new ReplayFeed("TSLA");
        feedTsla.push(int256(P_TSLA));
        feedAmzn = new ReplayFeed("AMZN");
        feedAmzn.push(int256(P_AMZN));
        oracle.setFeed(address(tsla), address(feedTsla));
        oracle.setFeed(address(amzn), address(feedAmzn));

        market = new GapguardMarket(usdc, oracle, feeRecipient, _cfg());
        pT = AaveParams.reserve("TSLAc");
        pA = AaveParams.reserve("AMZNc");
        market.listCollateral(address(tsla), pT.collateralFactor, pT.maxLiquidationBonus, pT.liquidationFee);
        market.listCollateral(address(amzn), pA.collateralFactor, pA.maxLiquidationBonus, pA.liquidationFee);

        _supply(lender, 1_000_000e6);
    }

    function _cfg() internal pure returns (LM.LiquidationConfig memory) {
        return LM.LiquidationConfig(AaveParams.TARGET_HF, AaveParams.HF_FOR_MAX_BONUS, AaveParams.BONUS_FACTOR);
    }

    // ------------------------------------------------------------------ actions

    function _supply(address who, uint256 amount) internal {
        usdc.mint(who, amount);
        vm.startPrank(who);
        usdc.approve(address(market), amount);
        market.supply(amount);
        vm.stopPrank();
    }

    function _deposit(address who, MockStock t, uint256 amount) internal {
        t.mint(who, amount);
        vm.startPrank(who);
        t.approve(address(market), amount);
        market.depositCollateral(address(t), amount);
        vm.stopPrank();
    }

    function _borrow(address who, uint256 amount) internal {
        vm.prank(who);
        market.borrow(amount);
    }

    /// Largest debt (USDC units) with HF >= 1 for `amount` of one collateral at `price` and `cf` (bps), by F4.
    function _maxDebt(uint256 amount, uint256 price, uint256 cf) internal pure returns (uint256) {
        // HF = floor(cf.bpsToWad() * value * RAY / (debt * RAY * 1e8 * 1e12)) >= 1e18  <=>  debt * 1e20 * 1e4 <= cf * value
        return amount * price * cf / (1e20 * 1e4);
    }

    // ------------------------------------------------------------------ oracle

    function _priceTsla(uint256 p) internal {
        feedTsla.push(int256(p));
    }

    function _priceAmzn(uint256 p) internal {
        feedAmzn.push(int256(p));
    }

    function _band(address asset, uint256 anchor, uint256 lo, uint256 hi, uint256 fb, uint8 mode) internal {
        BandUpdate memory u = BandUpdate(asset, CID, anchor, lo, hi, fb, mode, 0, false);
        vm.prank(forwarder);
        reg.onReport("", Reports.band(SEL, uint64(block.timestamp), Reports.one(u)));
    }
}
