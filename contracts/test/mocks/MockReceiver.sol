// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {ReportReceiver} from "../../src/cre/ReportReceiver.sol";

/// Minimal ReportReceiver that records what reached _handle.
contract MockReceiver is ReportReceiver {
    uint256 public handled;
    uint8 public lastKind;
    bytes public lastPayload;

    constructor(address forwarder_, uint64 selector_) ReportReceiver(forwarder_, selector_) {}

    function _handle(uint8 kind, bytes memory payload) internal override {
        handled += 1;
        lastKind = kind;
        lastPayload = payload;
    }
}
