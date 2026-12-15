// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {DemoBase} from "./DemoBase.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {GapguardMarket} from "../src/market/GapguardMarket.sol";
import {MockUSDC} from "../src/mocks/MockUSDC.sol";
import {MockStock} from "../test/mocks/MockStock.sol";

/// F09 T3 (docs/specs/F09-plan.md §3–§4): lender supply, one borrower position per address, the test borrower's
/// collateral. Amounts come from the plan JSON written by `gg demo` (exact integers from gapguard.demo.book).
/// Stock tokens are the deployer's faucet tokens (46630) and are never minted there; on `local` the deployer mints
/// MockStock first. Plan: {"lender","supply","positions":[{"who","asset":"TSLA|AMZN","amount","debt"}],
/// "testBorrower":{"who","asset","amount"}} (integers as decimal strings).
///   forge script script/Seed.s.sol --sig "run(string,string)" <network> <plan.json> …
contract Seed is DemoBase {
    function run(string memory network, string memory planPath) external {
        runAs(network, msg.sender, planPath);
    }

    struct Pos {
        address who;
        address asset;
        uint256 amount;
        uint256 debt;
    }

    Pos[] internal _pos; // positions, then the test borrower (debt 0)
    GapguardMarket internal _market;
    MockUSDC internal _usdc;
    address internal _tsla;
    address internal _amzn;

    function runAs(string memory network, address deployer, string memory planPath) public {
        _guard(network);
        string memory d = _deployments(network);
        string memory p = vm.readFile(planPath);
        _market = GapguardMarket(_contract(d, "GapguardMarket"));
        _usdc = MockUSDC(_contract(d, "MockUSDC"));
        _tsla = _addr(d, ".stocks.TSLA");
        _amzn = _addr(d, ".stocks.AMZN");
        _load(d, p);
        _checkAndFund(network, deployer);
        address lender = vm.parseJsonAddress(p, ".lender");
        uint256 supply = vm.parseJsonUint(p, ".supply");
        vm.startBroadcast(deployer);
        if (supply > 0) _usdc.mint(lender, supply);
        for (uint256 i; i < _pos.length; ++i) {
            IERC20(_pos[i].asset).transfer(_pos[i].who, _pos[i].amount);
        }
        vm.stopBroadcast();
        if (supply > 0) {
            vm.startBroadcast(lender);
            _usdc.approve(address(_market), supply);
            _market.supply(supply);
            vm.stopBroadcast();
        }
        for (uint256 i; i < _pos.length; ++i) {
            Pos memory q = _pos[i];
            vm.startBroadcast(q.who);
            IERC20(q.asset).approve(address(_market), q.amount);
            _market.depositCollateral(q.asset, q.amount);
            if (q.debt > 0) _market.borrow(q.debt);
            vm.stopBroadcast();
        }
    }

    function _load(string memory d, string memory p) internal {
        delete _pos;
        for (uint256 i; vm.keyExistsJson(p, string.concat(".positions[", vm.toString(i), "]")); ++i) {
            string memory k = string.concat(".positions[", vm.toString(i), "]");
            _pos.push(Pos(vm.parseJsonAddress(p, string.concat(k, ".who")),
                _addr(d, string.concat(".stocks.", vm.parseJsonString(p, string.concat(k, ".asset")))),
                vm.parseJsonUint(p, string.concat(k, ".amount")), vm.parseJsonUint(p, string.concat(k, ".debt"))));
        }
        _pos.push(Pos(vm.parseJsonAddress(p, ".testBorrower.who"),
            _addr(d, string.concat(".stocks.", vm.parseJsonString(p, ".testBorrower.asset"))),
            vm.parseJsonUint(p, ".testBorrower.amount"), 0));
    }

    /// One position per address; the deployer must hold every token (never invented on 46630).
    function _checkAndFund(string memory network, address deployer) internal {
        uint256 needT;
        uint256 needA;
        for (uint256 i; i < _pos.length; ++i) {
            address w = _pos[i].who;
            require(_market.collateralOf(w, _tsla) == 0 && _market.collateralOf(w, _amzn) == 0
                    && _market.debtOf(w) == 0 && _market.pendingOf(w) == 0,
                "Seed: address already has a position (reset first)");
            if (_pos[i].asset == _tsla) needT += _pos[i].amount;
            else needA += _pos[i].amount;
        }
        if (_isLocal(network)) {
            vm.startBroadcast(deployer);
            MockStock(_tsla).mint(deployer, needT);
            MockStock(_amzn).mint(deployer, needA);
            vm.stopBroadcast();
        }
        require(IERC20(_tsla).balanceOf(deployer) >= needT, "Seed: deployer holds too few TSLA (claim the faucet; never invent tokens)");
        require(IERC20(_amzn).balanceOf(deployer) >= needA, "Seed: deployer holds too few AMZN (claim the faucet; never invent tokens)");
    }
}
