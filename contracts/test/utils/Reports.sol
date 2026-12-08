// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {BandUpdate} from "../../src/lib/Types.sol";

/// Builds report envelopes exactly as F07 will: abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload).
library Reports {
    uint64 internal constant RH_TESTNET_SELECTOR = 2032988798112970440; // contracts/README.md "Diagnostics" (D3)

    function envelope(uint8 kind, uint64 selector, uint64 scheduledAt, bytes memory payload)
        internal
        pure
        returns (bytes memory)
    {
        return abi.encode(kind, selector, scheduledAt, payload);
    }

    function band(uint64 selector, uint64 scheduledAt, BandUpdate[] memory updates) internal pure returns (bytes memory) {
        return envelope(1, selector, scheduledAt, abi.encode(updates));
    }

    function one(BandUpdate memory u) internal pure returns (BandUpdate[] memory a) {
        a = new BandUpdate[](1);
        a[0] = u;
    }

    /// 62-byte CRE metadata (abi.encodePacked(workflowId, workflowName, workflowOwner)), optional 2-byte reportId tail.
    function metadata(bytes32 id, bytes10 name, address owner, bool withReportId) internal pure returns (bytes memory) {
        bytes memory m = abi.encodePacked(id, name, owner);
        return withReportId ? abi.encodePacked(m, bytes2(0x0001)) : m;
    }
}
