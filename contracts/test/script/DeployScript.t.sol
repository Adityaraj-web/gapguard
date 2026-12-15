// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {Deploy} from "../../script/Deploy.s.sol";
import {ScheduleScript} from "../../script/Schedule.s.sol";
import {Seed} from "../../script/Seed.s.sol";
import {BandRegistry} from "../../src/BandRegistry.sol";
import {GapguardOracle} from "../../src/GapguardOracle.sol";
import {GapguardMarket} from "../../src/market/GapguardMarket.sol";
import {OpeningCross} from "../../src/cross/OpeningCross.sol";
import {CrossKeeper} from "../../src/cross/CrossKeeper.sol";
import {ReplayFeed} from "../../src/ReplayFeed.sol";
import {IGapguardMarket} from "../../src/interfaces/IGapguardMarket.sol";
import {Window} from "../../src/lib/Types.sol";
import {DemoBase} from "../../script/DemoBase.sol";

/// F09 acceptance 1: Deploy, Schedule demo and Seed against an in-memory chain (31337); the wiring equals what
/// deployments/local.json says; the chain guard; an idempotent re-run.
contract DeployScriptTest is Test {
    string constant NET = "local";
    string OUT;
    address deployer = makeAddr("deployer");
    address fwd = makeAddr("forwarder");
    string j;

    function _new(DemoBase s) internal returns (DemoBase) {
        s.setDeploymentsPath(OUT);
        return s;
    }

    function setUp() public {
        vm.chainId(31337);
        vm.warp(1_797_000_000);
        OUT = string.concat("../deployments/test-", vm.toString(vm.randomUint()), ".json");
        vm.setEnv("GG_LOCAL_FORWARDER", vm.toString(fwd));
        vm.deal(deployer, 100 ether);
        Deploy d = Deploy(address(_new(new Deploy())));
        d.runAs(NET, deployer);
        j = vm.readFile(OUT);
    }

    function _a(string memory key) internal view returns (address) {
        return vm.parseJsonAddress(j, key);
    }

    function test_wiringReceivers() public view {
        BandRegistry reg = BandRegistry(_a(".contracts.BandRegistry.address"));
        BandRegistry shadow = BandRegistry(_a(".contracts.ShadowBandRegistry.address"));
        CrossKeeper keeper = CrossKeeper(_a(".contracts.CrossKeeper.address"));
        uint64 sel = uint64(vm.parseJsonUint(j, ".chainSelector"));
        assertEq(vm.parseJsonUint(j, ".chainId"), 31337);
        assertEq(_a(".deployer"), deployer);
        assertEq(_a(".forwarder"), fwd);
        assertEq(sel, 2032988798112970440);
        // registries and keeper → forwarder and selector; keeper → cross
        assertEq(reg.forwarder(), fwd);
        assertEq(shadow.forwarder(), fwd);
        assertEq(keeper.forwarder(), fwd);
        assertEq(reg.expectedChainSelector(), sel);
        assertEq(shadow.expectedChainSelector(), sel);
        assertEq(keeper.expectedChainSelector(), sel);
        assertEq(address(keeper.cross()), _a(".contracts.OpeningCross.address"));
        assertTrue(reg.isAsset(_a(".stocks.TSLA")) && reg.isAsset(_a(".stocks.AMZN")));
        assertEq(reg.owner(), deployer);
        assertEq(keeper.owner(), deployer);
    }

    function test_wiringOracleAndFeeds() public view {
        GapguardOracle oracle = GapguardOracle(_a(".contracts.GapguardOracle.address"));
        assertEq(address(oracle.registry()), _a(".contracts.BandRegistry.address"));
        assertEq(address(oracle.feedOf(_a(".stocks.TSLA"))), _a(".contracts.FeedTSLA.address"));
        assertEq(address(oracle.feedOf(_a(".stocks.AMZN"))), _a(".contracts.FeedAMZN.address"));
        assertEq(ReplayFeed(_a(".contracts.FeedTSLA.address")).owner(), deployer);
        assertEq(ReplayFeed(_a(".contracts.FeedAMZN.address")).owner(), deployer);
    }

    function test_wiringMarket() public view {
        GapguardMarket market = GapguardMarket(_a(".contracts.GapguardMarket.address"));
        assertEq(address(market.oracle()), _a(".contracts.GapguardOracle.address"));
        assertEq(address(market.usdc()), _a(".contracts.MockUSDC.address"));
        assertEq(market.crossVenue(), _a(".contracts.OpeningCross.address"));
        assertEq(market.feeRecipient(), deployer);
        assertEq(market.owner(), deployer);
        string memory m = vm.readFile("script/config/market.json");
        _checkListing(market, m, "TSLA");
        _checkListing(market, m, "AMZN");
        (uint256 t, uint256 h, uint256 b) = market.liquidationConfig();
        assertEq(t, vm.parseJsonUint(m, ".liquidationConfig.targetHealthFactor"));
        assertEq(h, vm.parseJsonUint(m, ".liquidationConfig.healthFactorForMaxBonus"));
        assertEq(b, vm.parseJsonUint(m, ".liquidationConfig.liquidationBonusFactor"));
    }

    function _checkListing(GapguardMarket market, string memory m, string memory tk) internal view {
        IGapguardMarket.CollateralConfig memory c = market.collateralConfig(_a(string.concat(".stocks.", tk)));
        string memory p = string.concat(".collateral.", tk);
        assertTrue(c.listed);
        assertEq(c.decimals, 18);
        assertEq(c.collateralFactor, vm.parseJsonUint(m, string.concat(p, ".collateralFactor")));
        assertEq(c.maxLiquidationBonus, vm.parseJsonUint(m, string.concat(p, ".maxLiquidationBonus")));
        assertEq(c.liquidationFee, vm.parseJsonUint(m, string.concat(p, ".liquidationFee")));
    }

    function test_wiringCross() public view {
        OpeningCross cross = OpeningCross(_a(".contracts.OpeningCross.address"));
        assertEq(address(cross.market()), _a(".contracts.GapguardMarket.address"));
        assertEq(address(cross.registry()), _a(".contracts.BandRegistry.address"));
        assertEq(address(cross.oracle()), _a(".contracts.GapguardOracle.address"));
        assertEq(address(cross.usdc()), _a(".contracts.MockUSDC.address"));
        assertEq(cross.feeRecipient(), deployer);
        assertEq(cross.owner(), deployer);
    }

    function test_codeHashesRecorded() public view {
        string[9] memory names = ["MockUSDC", "FeedTSLA", "FeedAMZN", "BandRegistry", "GapguardOracle",
            "GapguardMarket", "OpeningCross", "CrossKeeper", "ShadowBandRegistry"];
        for (uint256 i; i < names.length; ++i) {
            address a = _a(string.concat(".contracts.", names[i], ".address"));
            assertGt(a.code.length, 0, names[i]);
            assertEq(a.codehash, vm.parseJsonBytes32(j, string.concat(".contracts.", names[i], ".codehash")), names[i]);
        }
    }

    function test_rerunIsIdempotent() public {
        address before = _a(".contracts.GapguardMarket.address");
        uint256 n = vm.getNonce(deployer);
        Deploy d = Deploy(address(_new(new Deploy())));
        d.runAs(NET, deployer);
        string memory j2 = vm.readFile(OUT);
        assertEq(vm.parseJsonAddress(j2, ".contracts.GapguardMarket.address"), before);
        assertEq(vm.getNonce(deployer), n, "a re-run deploys nothing and sends nothing");
    }

    function test_guardRefusesOtherChains() public {
        Deploy d = Deploy(address(_new(new Deploy())));
        uint256[3] memory bad = [uint256(1), 8453, 4663];
        for (uint256 i; i < bad.length; ++i) {
            vm.chainId(bad[i]);
            vm.expectRevert(bytes("Guard: chain id must be 31337 or 46630 (D-019)"));
            d.runAs(NET, deployer);
        }
        vm.chainId(31337);
        vm.expectRevert(bytes("Guard: network robinhood-testnet needs chain 46630"));
        d.runAs("robinhood-testnet", deployer);
        vm.chainId(46630);
        vm.expectRevert(bytes("Guard: network local needs chain 31337"));
        d.runAs("local", deployer);
        vm.expectRevert(bytes("Guard: unknown network"));
        d.runAs("mainnet", deployer);
    }

    function test_scheduleDemoAndSeed() public {
        ScheduleScript s = ScheduleScript(address(_new(new ScheduleScript())));
        BandRegistry reg = BandRegistry(_a(".contracts.BandRegistry.address"));
        uint64 t0 = uint64(block.timestamp);
        Window memory w = Window(90_000_001, t0 + 300, t0 + 1500, t0 + 2700);
        s.demoAs(NET, deployer, w);
        assertEq(reg.windowCount(), 1);
        Window memory got = reg.windowAtIndex(0);
        assertEq(got.closureId, w.closureId);
        assertEq(got.crossEndsAt, w.crossEndsAt);
        // reserved range and timing
        vm.expectRevert(bytes("Schedule: demo closureId must be in [90000000, 99999999]"));
        s.demoAs(NET, deployer, Window(20_261_218, t0 + 4000, t0 + 5000, t0 + 6000));
        vm.expectRevert(bytes("Schedule: freezeStart must be in the future"));
        s.demoAs(NET, deployer, Window(90_000_002, t0, t0 + 5000, t0 + 6000));
        vm.expectRevert(bytes("Schedule: resume window must exceed the settle buffer"));
        s.demoAs(NET, deployer, Window(90_000_002, t0 + 4000, t0 + 5000, t0 + 5500));

        // seed: lender, 2 positions, test borrower (MockStock on 31337 is minted to the deployer first)
        address lender = makeAddr("lender");
        address b1 = makeAddr("b1");
        address b2 = makeAddr("b2");
        address tb = makeAddr("tb");
        string memory plan = _plan(lender, b1, b2, tb);
        Seed sd = Seed(address(_new(new Seed())));
        sd.runAs(NET, deployer, plan);
        GapguardMarket market = GapguardMarket(_a(".contracts.GapguardMarket.address"));
        address tsla = _a(".stocks.TSLA");
        address amzn = _a(".stocks.AMZN");
        assertEq(market.supplyBalanceOf(lender), 100_000e6);
        assertEq(market.collateralOf(b1, tsla), 1.5e18);
        assertEq(market.debtOf(b1), 300e6);
        assertEq(market.collateralOf(b2, amzn), 1e18);
        assertEq(market.debtOf(b2), 120e6);
        assertEq(market.collateralOf(tb, tsla), 0.5e18);
        assertEq(market.debtOf(tb), 0);
        assertEq(IERC20(_a(".contracts.MockUSDC.address")).balanceOf(b1), 300e6);
        // one position per address: seeding again refuses
        vm.expectRevert(bytes("Seed: address already has a position (reset first)"));
        sd.runAs(NET, deployer, plan);
    }

    function _plan(address lender, address b1, address b2, address tb) internal returns (string memory path) {
        path = string.concat(OUT, ".seed.json");
        string memory p1 = string.concat('{"who":"', vm.toString(b1), '","asset":"TSLA","amount":"1500000000000000000","debt":"300000000"}');
        string memory p2 = string.concat('{"who":"', vm.toString(b2), '","asset":"AMZN","amount":"1000000000000000000","debt":"120000000"}');
        string memory s = string.concat(
            '{"lender":"', vm.toString(lender), '","supply":"100000000000","positions":[', p1, ",", p2,
            '],"testBorrower":{"who":"', vm.toString(tb), '","asset":"TSLA","amount":"500000000000000000"}}'
        );
        vm.writeFile(path, s);
    }
}

import {Fund} from "../../script/Fund.s.sol";
import {Demo} from "../../script/Demo.s.sol";

/// F09: live schedule (shadow registry only, Q7), funding guard, and a reset that returns every token.
contract DemoScriptsTest is Test {
    string constant NET = "local";
    string OUT;
    address deployer = makeAddr("deployer");
    string j;

    function _new(DemoBase s) internal returns (DemoBase) {
        s.setDeploymentsPath(OUT);
        return s;
    }

    function setUp() public {
        vm.chainId(31337);
        vm.warp(1_796_000_000); // 2026-12-03: before the first closure in closures_upcoming.json
        OUT = string.concat("../deployments/test-", vm.toString(vm.randomUint()), ".json");
        vm.setEnv("GG_LOCAL_FORWARDER", vm.toString(makeAddr("forwarder")));
        vm.deal(deployer, 1 ether);
        Deploy(address(_new(new Deploy()))).runAs(NET, deployer);
        j = vm.readFile(OUT);
    }

    function test_liveGoesToShadowOnlyAndIsIdempotent() public {
        ScheduleScript s = ScheduleScript(address(_new(new ScheduleScript())));
        assertEq(s.liveAs(NET, deployer), 8);
        BandRegistry shadow = BandRegistry(vm.parseJsonAddress(j, ".contracts.ShadowBandRegistry.address"));
        BandRegistry reg = BandRegistry(vm.parseJsonAddress(j, ".contracts.BandRegistry.address"));
        assertEq(shadow.windowCount(), 8);
        assertEq(reg.windowCount(), 0, "the demo registry gets no live windows (Q7)");
        assertEq(shadow.windowAtIndex(0).closureId, 20_261_204);
        assertEq(s.liveAs(NET, deployer), 0);
        assertEq(shadow.windowCount(), 8);
    }

    function test_fundTopsUpAndRefusesShortfall() public {
        Fund f = Fund(address(_new(new Fund())));
        address[] memory w = new address[](2);
        w[0] = makeAddr("w0");
        w[1] = makeAddr("w1");
        vm.deal(w[1], 0.3 ether);
        uint256[] memory t = new uint256[](2);
        t[0] = 0.2 ether;
        t[1] = 0.25 ether;
        assertEq(f.runAs(NET, deployer, w, t, 0.1 ether), 0.2 ether);
        assertEq(w[0].balance, 0.2 ether);
        assertEq(w[1].balance, 0.3 ether);
        t[0] = 5 ether;
        vm.expectRevert();
        f.runAs(NET, deployer, w, t, 0);
    }

    function test_resetReturnsEveryToken() public {
        address b1 = makeAddr("b1");
        address tb = makeAddr("tb");
        string memory plan = string.concat(OUT, ".seed.json");
        vm.writeFile(plan, string.concat('{"lender":"', vm.toString(makeAddr("lender")), '","supply":"100000000000",',
            '"positions":[{"who":"', vm.toString(b1), '","asset":"TSLA","amount":"1000000000000000000","debt":"200000000"}],',
            '"testBorrower":{"who":"', vm.toString(tb), '","asset":"AMZN","amount":"500000000000000000"}}'));
        Seed(address(_new(new Seed()))).runAs(NET, deployer, plan);
        IERC20 tsla = IERC20(vm.parseJsonAddress(j, ".stocks.TSLA"));
        IERC20 amzn = IERC20(vm.parseJsonAddress(j, ".stocks.AMZN"));
        assertEq(tsla.balanceOf(deployer), 0);
        address[] memory bs = new address[](2);
        bs[0] = b1;
        bs[1] = tb;
        Demo(address(_new(new Demo()))).resetAs(NET, deployer, bs, new address[](0));
        GapguardMarket market = GapguardMarket(vm.parseJsonAddress(j, ".contracts.GapguardMarket.address"));
        assertEq(market.debtOf(b1), 0);
        assertEq(market.collateralOf(b1, address(tsla)), 0);
        assertEq(tsla.balanceOf(deployer), 1e18);
        assertEq(amzn.balanceOf(deployer), 0.5e18);
        Seed(address(_new(new Seed()))).runAs(NET, deployer, plan); // the same addresses can be seeded again
        assertEq(market.debtOf(b1), 200e6);
    }
}
