// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {ReportReceiver} from "../cre/ReportReceiver.sol";
import {IOpeningCross} from "../interfaces/IOpeningCross.sol";
import {CrossMath as CM} from "./CrossMath.sol";

/// @title CrossKeeper — CRE receiver that enlists and clears the opening cross (F06 X2, D-015)
/// @notice F04's envelope checks and replay protection (ReportReceiver), with two report kinds for F07's keeper handler:
///         - kind 2 ENLIST: payload abi.encode(address asset, address[] users), 1..32 users → OpeningCross.enlistMany
///           (ineligible users, including PriceNotReopened before the feed's first post-resume round, are skipped);
///         - kind 3 CLEAR: payload abi.encode(address asset, uint64 closureId) → clear() if the cross is not cleared
///           and its window is still running, then settleLots in batches of 8 while gasleft() > settleGasReserve.
///         Every function it calls is permissionless on OpeningCross, so nothing depends on CRE.
contract CrossKeeper is ReportReceiver, ReentrancyGuard {
    uint8 public constant KIND_ENLIST = 2;
    uint8 public constant KIND_CLEAR = 3;
    uint256 public constant MAX_USERS = 32;
    uint256 public constant SETTLE_BATCH = 8;

    IOpeningCross public immutable cross;
    uint256 public settleGasReserve = 300_000;

    error UnsupportedKind(uint8 kind);
    error BadBatchSize(uint256 size);
    error NoCross(address asset, uint64 closureId);

    event KeeperEnlist(address indexed asset, uint256 enlisted, uint256 skipped);
    event KeeperClear(address indexed asset, uint64 indexed closureId, bool cleared, uint256 settled, uint256 remaining);
    event SettleGasReserveSet(uint256 reserve);

    constructor(address forwarder_, uint64 chainSelector_, IOpeningCross cross_) ReportReceiver(forwarder_, chainSelector_) {
        if (address(cross_) == address(0)) revert ZeroAddress();
        cross = cross_;
    }

    function setSettleGasReserve(uint256 reserve) external onlyOwner {
        settleGasReserve = reserve;
        emit SettleGasReserveSet(reserve);
    }

    function _handle(uint8, bytes memory) internal override nonReentrant {
        revert("F06: CrossKeeper not implemented");
    }
}
