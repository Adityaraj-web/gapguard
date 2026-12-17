// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Script} from "forge-std/Script.sol";

/// Shared guard, paths and config reads for the F09 scripts (docs/specs/F09-plan.md §4).
///
/// Networks:
///   robinhood-testnet  chain 46630, the real testnet. Broadcast only by the owner (D-019).
///   local-fork         chain 46630, an Anvil fork at 127.0.0.1. `gg demo` checks the RPC is local (Solidity cannot).
///   local              chain 31337, in-memory tests and plain Anvil; MockStock tokens, forwarder from GG_LOCAL_FORWARDER.
/// Every other chain id is refused (D-019).
abstract contract DemoBase is Script {
    function _guard(string memory network) internal view {
        require(block.chainid == 31337 || block.chainid == 46630, "Guard: chain id must be 31337 or 46630 (D-019)");
        bytes32 n = keccak256(bytes(network));
        if (n == keccak256("robinhood-testnet") || n == keccak256("local-fork")) {
            require(block.chainid == 46630, string.concat("Guard: network ", network, " needs chain 46630"));
        } else if (n == keccak256("local")) {
            require(block.chainid == 31337, "Guard: network local needs chain 31337");
        } else {
            revert("Guard: unknown network");
        }
    }

    function _isLocal(string memory network) internal pure returns (bool) {
        return keccak256(bytes(network)) == keccak256("local");
    }

    string internal _pathOverride; // tests only: a private deployments file per test (parallel runs)

    function setDeploymentsPath(string memory path) external {
        _pathOverride = path;
    }

    function _deploymentsPath(string memory network) internal view returns (string memory) {
        if (bytes(_pathOverride).length > 0) return _pathOverride;
        return string.concat("../deployments/", network, ".json");
    }

    function _chainConfig() internal view returns (string memory) {
        return vm.readFile(string.concat("script/config/", vm.toString(block.chainid), ".json"));
    }

    function _marketConfig() internal view returns (string memory) {
        return vm.readFile("script/config/market.json");
    }

    function _deployments(string memory network) internal view returns (string memory) {
        return vm.readFile(_deploymentsPath(network));
    }

    function _addr(string memory j, string memory key) internal pure returns (address) {
        return vm.parseJsonAddress(j, key);
    }

    function _contract(string memory j, string memory name) internal pure returns (address) {
        return vm.parseJsonAddress(j, string.concat(".contracts.", name, ".address"));
    }
}
