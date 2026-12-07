// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test, console2} from "forge-std/Test.sol";
import {BandRegistry} from "../../src/BandRegistry.sol";
import {GapguardOracle} from "../../src/GapguardOracle.sol";
import {AggregatorV3Interface} from "../../src/interfaces/AggregatorV3Interface.sol";
import {Reports} from "../utils/Reports.sol";

interface IAaveOracleV4 {
    function getReservePrice(uint256 reserveId) external view returns (uint256);
    function getReserveSource(uint256 reserveId) external view returns (address);
}

interface ISpokeOracle {
    function ORACLE() external view returns (address);
}

/// F04 §7.2: on a Base fork at the F01 verification block, GapguardOracle.price(TSLAc) equals the Coinbase source's
/// latestRoundData answer and AaveOracle.getReservePrice. Addresses come from the committed config files.
/// Run: set -a && . ../.env && set +a && FOUNDRY_PROFILE=fork forge test -vv
contract CoinbaseFeedForkTest is Test {
    /// F01 verification block (docs/CONTEXT.md, "Verified 2026-12-04 (F01, Base block 65,944,386)").
    uint256 constant FORK_BLOCK = 65_944_386;
    /// TSLAc reserve id on the "Coinbase Stocks" spoke (docs/CONTEXT.md, F01: AAPLc 0 … TSLAc 6).
    uint256 constant TSLAC_RESERVE_ID = 6;

    address aaveOracle;
    address spoke;
    address tslac;
    address source;
    GapguardOracle oracle;

    function setUp() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"), FORK_BLOCK);
        string memory spikeCfg = vm.readFile("../research/spike/config/addresses.json");
        string memory pyCfg = vm.readFile("../py/config/addresses.json");
        aaveOracle = vm.parseJsonAddress(spikeCfg, ".aave_oracle.address");
        spoke = vm.parseJsonAddress(spikeCfg, ".aave_spoke_coinbase_stocks.address");
        tslac = vm.parseJsonAddress(spikeCfg, ".TSLAc.address");
        source = vm.parseJsonAddress(pyCfg, ".price_source_TSLAc.address");

        BandRegistry reg = new BandRegistry(makeAddr("forwarder"), Reports.RH_TESTNET_SELECTOR);
        reg.addAsset(tslac);
        oracle = new GapguardOracle(reg);
        oracle.setFeed(tslac, source);
    }

    function test_priceMatchesCoinbaseSourceAndAaveOracle() public view {
        // config <-> chain bindings
        assertEq(ISpokeOracle(spoke).ORACLE(), aaveOracle, "spoke.ORACLE()");
        assertEq(IAaveOracleV4(aaveOracle).getReserveSource(TSLAC_RESERVE_ID), source, "getReserveSource(6)");
        AggregatorV3Interface src = AggregatorV3Interface(source);
        assertEq(src.decimals(), 8);
        assertTrue(vm.contains(src.description(), "Coinbase TSLA"), "description");

        (uint80 roundId, int256 answer,, uint256 updatedAt,) = src.latestRoundData();
        uint256 viaGapguard = oracle.price(tslac);
        uint256 viaAave = IAaveOracleV4(aaveOracle).getReservePrice(TSLAC_RESERVE_ID);

        console2.log("block", block.number, "timestamp", block.timestamp);
        console2.log("source", source, src.description());
        console2.log("roundId", uint256(roundId), "updatedAt", updatedAt);
        console2.log("GapguardOracle.price(TSLAc)       ", viaGapguard);
        console2.log("source.latestRoundData().answer   ", uint256(answer));
        console2.log("AaveOracle.getReservePrice(6)     ", viaAave);

        assertEq(viaGapguard, uint256(answer), "GapguardOracle vs source");
        assertEq(viaGapguard, viaAave, "GapguardOracle vs AaveOracle");
        assertEq(oracle.liquidationPrice(tslac), viaAave);
    }
}
