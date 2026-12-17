// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {DemoBase} from "./DemoBase.sol";
import {MockUSDC} from "../src/mocks/MockUSDC.sol";
import {ReplayFeed} from "../src/ReplayFeed.sol";
import {BandRegistry} from "../src/BandRegistry.sol";
import {GapguardOracle} from "../src/GapguardOracle.sol";
import {GapguardMarket} from "../src/market/GapguardMarket.sol";
import {LiquidationMath as LM} from "../src/market/LiquidationMath.sol";
import {OpeningCross} from "../src/cross/OpeningCross.sol";
import {CrossKeeper} from "../src/cross/CrossKeeper.sol";
import {MockStock} from "../test/mocks/MockStock.sol";

/// F09 T1: deploy and wire every contract, write deployments/<network>.json (docs/specs/F09-plan.md §4).
///   forge script script/Deploy.s.sol --sig "run(string)" <network> --rpc-url … [--broadcast] (owner only on 46630)
/// Listing parameters come from script/config/market.json (generated from aave_reserves.csv), never typed here.
/// Idempotent: a contract whose recorded address holds the recorded code hash, and whose init code (creation code +
/// constructor args) hashes to the recorded initCodeHash, is reused; wiring calls are made only when state differs.
contract Deploy is DemoBase {
    struct Rec {
        address addr;
        bytes32 initCodeHash;
        bytes32 codehash;
        string args;
    }

    string internal _prev; // previous deployments JSON ("" if none)
    string internal _out = "deployment";
    string internal _contracts = "contracts";

    function run(string memory network) external {
        runAs(network, msg.sender);
    }

    struct Addrs {
        address deployer;
        address fwd;
        uint64 sel;
        address tsla;
        address amzn;
        address usdc;
        address feedT;
        address feedA;
        address reg;
        address oracle;
        address market;
        address cross;
        address keeper;
        address shadow;
    }

    Addrs internal A;

    function runAs(string memory network, address deployer) public {
        _guard(network);
        string memory c = _chainConfig();
        string memory m = _marketConfig();
        string memory path = _deploymentsPath(network);
        _prev = vm.exists(path) ? vm.readFile(path) : "";
        _contractsJson = "{}";
        A.deployer = deployer;
        A.fwd = _isLocal(network) ? vm.envAddress("GG_LOCAL_FORWARDER") : _addr(c, ".forwarder");
        A.sel = uint64(vm.parseJsonUint(c, ".chainSelector"));
        require(A.fwd != address(0), "Deploy: no forwarder");

        vm.startBroadcast(deployer);
        _stocks(network, c);
        _core(m);
        _wire(m, c);
        vm.stopBroadcast();
        _write(network, path, m, c);
    }

    function _stocks(string memory network, string memory c) internal {
        if (_isLocal(network)) {
            A.tsla = _deploy("StockTSLA", abi.encodePacked(type(MockStock).creationCode, abi.encode("TSLA", uint8(18))), "TSLA,18");
            A.amzn = _deploy("StockAMZN", abi.encodePacked(type(MockStock).creationCode, abi.encode("AMZN", uint8(18))), "AMZN,18");
        } else {
            A.tsla = _addr(c, ".stocks.TSLA");
            A.amzn = _addr(c, ".stocks.AMZN");
            require(A.tsla.code.length > 0 && A.amzn.code.length > 0, "Deploy: faucet stock token has no code");
        }
    }

    function _core(string memory m) internal {
        string memory fs = string.concat(vm.toString(A.fwd), ",", vm.toString(A.sel));
        A.usdc = _deploy("MockUSDC", type(MockUSDC).creationCode, "");
        A.feedT = _deploy("FeedTSLA", abi.encodePacked(type(ReplayFeed).creationCode, abi.encode("TSLA")), "TSLA");
        A.feedA = _deploy("FeedAMZN", abi.encodePacked(type(ReplayFeed).creationCode, abi.encode("AMZN")), "AMZN");
        A.reg = _deploy("BandRegistry", abi.encodePacked(type(BandRegistry).creationCode, abi.encode(A.fwd, A.sel)), fs);
        A.oracle = _deploy("GapguardOracle", abi.encodePacked(type(GapguardOracle).creationCode, abi.encode(A.reg)),
            vm.toString(A.reg));
        LM.LiquidationConfig memory cfg = LM.LiquidationConfig(
            vm.parseJsonUint(m, ".liquidationConfig.targetHealthFactor"),
            vm.parseJsonUint(m, ".liquidationConfig.healthFactorForMaxBonus"),
            vm.parseJsonUint(m, ".liquidationConfig.liquidationBonusFactor")
        );
        A.market = _deploy("GapguardMarket",
            abi.encodePacked(type(GapguardMarket).creationCode, abi.encode(A.usdc, A.oracle, A.deployer, cfg)),
            string.concat(vm.toString(A.usdc), ",", vm.toString(A.oracle), ",", vm.toString(A.deployer), ",(",
                vm.toString(cfg.targetHealthFactor), ",", vm.toString(cfg.healthFactorForMaxBonus), ",",
                vm.toString(cfg.liquidationBonusFactor), ")"));
        A.cross = _deploy("OpeningCross",
            abi.encodePacked(type(OpeningCross).creationCode, abi.encode(A.market, A.reg, A.oracle, A.usdc, A.deployer)),
            string.concat(vm.toString(A.market), ",", vm.toString(A.reg), ",", vm.toString(A.oracle), ",",
                vm.toString(A.usdc), ",", vm.toString(A.deployer)));
        A.keeper = _deploy("CrossKeeper",
            abi.encodePacked(type(CrossKeeper).creationCode, abi.encode(A.fwd, A.sel, A.cross)),
            string.concat(fs, ",", vm.toString(A.cross)));
        // the shadow registry has the same constructor args; a salt-free second deployment (its own address)
        A.shadow = _deploy("ShadowBandRegistry",
            abi.encodePacked(type(BandRegistry).creationCode, abi.encode(A.fwd, A.sel)), string.concat(fs, " (shadow)"));
    }

    function _wire(string memory m, string memory c) internal {
        _wireAsset(BandRegistry(A.reg), A.tsla);
        _wireAsset(BandRegistry(A.reg), A.amzn);
        _wireFeed(GapguardOracle(A.oracle), ReplayFeed(A.feedT), A.tsla, vm.parseJsonUint(m, ".collateral.TSLA.initialPrice"));
        _wireFeed(GapguardOracle(A.oracle), ReplayFeed(A.feedA), A.amzn, vm.parseJsonUint(m, ".collateral.AMZN.initialPrice"));
        _list(GapguardMarket(A.market), A.tsla, m, "TSLA");
        _list(GapguardMarket(A.market), A.amzn, m, "AMZN");
        if (GapguardMarket(A.market).crossVenue() != A.cross) GapguardMarket(A.market).setCrossVenue(A.cross);
        address[] memory sa = vm.parseJsonAddressArray(c, ".shadowAssets");
        for (uint256 i; i < sa.length; ++i) {
            _wireAsset(BandRegistry(A.shadow), sa[i]);
        }
    }

    function _write(string memory network, string memory path, string memory m, string memory c) internal {
        vm.serializeString(_out, "network", network);
        vm.serializeUint(_out, "chainId", block.chainid);
        vm.serializeAddress(_out, "deployer", A.deployer);
        vm.serializeAddress(_out, "forwarder", A.fwd);
        vm.serializeUint(_out, "chainSelector", A.sel);
        string memory st = vm.serializeAddress("stocks", "TSLA", A.tsla);
        st = vm.serializeAddress("stocks", "AMZN", A.amzn);
        vm.serializeString(_out, "stocks", st);
        vm.serializeAddress(_out, "shadowAssets", vm.parseJsonAddressArray(c, ".shadowAssets"));
        vm.serializeString(_out, "marketConfig", m);
        string memory json = vm.serializeString(_out, "contracts", _contractsJson);
        vm.writeJson(json, path);
    }

    string internal _contractsJson = "{}";

    function _deploy(string memory name, bytes memory initCode, string memory args) internal returns (address a) {
        bytes32 ih = keccak256(initCode);
        string memory key = string.concat(".contracts.", name);
        if (bytes(_prev).length > 0 && vm.keyExistsJson(_prev, key)) {
            address old = vm.parseJsonAddress(_prev, string.concat(key, ".address"));
            bytes32 oldIh = vm.parseJsonBytes32(_prev, string.concat(key, ".initCodeHash"));
            bytes32 oldCh = vm.parseJsonBytes32(_prev, string.concat(key, ".codehash"));
            if (old.code.length > 0 && old.codehash == oldCh && oldIh == ih) a = old;
        }
        if (a == address(0)) {
            assembly {
                a := create(0, add(initCode, 0x20), mload(initCode))
            }
            require(a != address(0), string.concat("Deploy: create failed ", name));
        }
        string memory r = vm.serializeAddress(name, "address", a);
        r = vm.serializeBytes32(name, "initCodeHash", ih);
        r = vm.serializeBytes32(name, "codehash", a.codehash);
        r = vm.serializeString(name, "args", args);
        _contractsJson = vm.serializeString(_contracts, name, r);
    }

    function _wireAsset(BandRegistry reg, address asset) internal {
        if (!reg.isAsset(asset)) reg.addAsset(asset);
    }

    function _wireFeed(GapguardOracle oracle, ReplayFeed feed, address asset, uint256 initialPrice) internal {
        if (feed.latestRound() == 0) feed.push(int256(initialPrice));
        if (address(oracle.feedOf(asset)) != address(feed)) oracle.setFeed(asset, address(feed));
    }

    function _list(GapguardMarket market, address asset, string memory m, string memory t) internal {
        if (market.collateralConfig(asset).listed) return;
        string memory p = string.concat(".collateral.", t);
        market.listCollateral(asset, vm.parseJsonUint(m, string.concat(p, ".collateralFactor")),
            vm.parseJsonUint(m, string.concat(p, ".maxLiquidationBonus")),
            vm.parseJsonUint(m, string.concat(p, ".liquidationFee")));
    }
}
