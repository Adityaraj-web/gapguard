// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {DemoBase} from "./DemoBase.sol";

/// F09 E6: the deployer tops up each demo wallet to its target ETH balance (from `gg demo budget`: Anvil gas per
/// wallet × live gas price × 3). Refuses if the deployer cannot cover the total plus its own target.
///   forge script script/Fund.s.sol --sig "run(string,address[],uint256[],uint256)" <network> "[w…]" "[target…]" <deployerTarget> …
contract Fund is DemoBase {
    function run(string memory network, address[] memory wallets, uint256[] memory targets, uint256 deployerTarget)
        external
    {
        runAs(network, msg.sender, wallets, targets, deployerTarget);
    }

    function runAs(
        string memory network,
        address deployer,
        address[] memory wallets,
        uint256[] memory targets,
        uint256 deployerTarget
    ) public returns (uint256 sent) {
        _guard(network);
        require(wallets.length == targets.length, "Fund: wallets and targets differ in length");
        uint256[] memory top = new uint256[](wallets.length);
        for (uint256 i; i < wallets.length; ++i) {
            if (wallets[i].balance < targets[i]) top[i] = targets[i] - wallets[i].balance;
            sent += top[i];
        }
        require(deployer.balance >= sent + deployerTarget,
            string.concat("Fund: deployer balance ", vm.toString(deployer.balance), " < needed ",
                vm.toString(sent + deployerTarget), " wei (stop: claim test ETH)"));
        vm.startBroadcast(deployer);
        for (uint256 i; i < wallets.length; ++i) {
            if (top[i] > 0) payable(wallets[i]).transfer(top[i]);
        }
        vm.stopBroadcast();
    }
}
