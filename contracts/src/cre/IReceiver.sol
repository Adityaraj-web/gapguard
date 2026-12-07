// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC165} from "@openzeppelin/contracts/utils/introspection/IERC165.sol";

/// @notice CRE consumer interface: the forwarder calls onReport with the workflow metadata and the report.
/// Source: docs.chain.link/cre/guides/workflow/using-evm-client/onchain-write/building-consumer-contracts (2026-12-07).
interface IReceiver is IERC165 {
    function onReport(bytes calldata metadata, bytes calldata report) external;
}
