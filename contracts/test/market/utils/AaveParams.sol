// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Vm} from "forge-std/Vm.sol";

/// Base Aave V4 market parameters for the testnet collateral (F05 spec §3): TSLA and AMZN copy TSLAc and AMZNc from
/// research/spike/data/aave_reserves.csv (F01, block 65,965,204), converted to basis points. Never typed by hand.
library AaveParams {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    string internal constant CSV = "../research/spike/data/aave_reserves.csv";

    /// Aave V4 spoke liquidation config, read on chain in D2 (docs/notes/aave-v4-liquidation.md, block 65,944,386;
    /// CONTEXT): target HF 1.24, HF for max bonus 0.90, bonus factor 90%.
    uint256 internal constant TARGET_HF = 1.24e18;
    uint256 internal constant HF_FOR_MAX_BONUS = 0.9e18;
    uint256 internal constant BONUS_FACTOR = 9000;

    struct Reserve {
        uint256 collateralFactor; // bps
        uint256 maxLiquidationBonus; // bps, 10,000 + bonus
        uint256 liquidationFee; // bps
    }

    function reserve(string memory symbol) internal view returns (Reserve memory r) {
        string[] memory lines = vm.split(vm.readFile(CSV), "\n");
        for (uint256 i = 1; i < lines.length; ++i) {
            string[] memory f = vm.split(lines[i], ",");
            if (f.length < 8 || keccak256(bytes(f[0])) != keccak256(bytes(symbol))) continue;
            return Reserve(bps(f[5]), 10_000 + bps(f[6]), bps(f[7]));
        }
        revert("symbol not in aave_reserves.csv");
    }

    /// "0.055" -> 550; at most 4 decimals.
    function bps(string memory s) internal pure returns (uint256) {
        bytes memory b = bytes(s);
        uint256 v;
        uint256 dec;
        bool dot;
        for (uint256 i; i < b.length; ++i) {
            if (b[i] == ".") {
                dot = true;
                continue;
            }
            v = v * 10 + (uint8(b[i]) - 48);
            if (dot) ++dec;
        }
        require(dec <= 4, "more than 4 decimals");
        return v * 10 ** (4 - dec);
    }
}
