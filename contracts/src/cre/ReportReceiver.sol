// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {IERC165} from "@openzeppelin/contracts/utils/introspection/IERC165.sol";
import {IReceiver} from "./IReceiver.sol";

/// @title ReportReceiver — CRE report consumer base with envelope checks and replay protection (F04 C1, reused by F06)
/// @notice Reports arrive only from `forwarder` (MockKeystoneForwarder for `cre workflow simulate --broadcast`,
///         KeystoneForwarder for deployed workflows; addresses in contracts/README.md, never in code).
///         Envelope: abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload).
///         Kind 1 = BAND (F04, BandRegistry); kinds 2 (ENLIST) and 3 (CLEAR) are handled by CrossKeeper (F06).
/// @dev Replay protection (F04 plan, amendment A2): per kind, scheduledAt may not go backwards, and the exact report
///      bytes are accepted once. Equal scheduledAt is allowed because one keeper run sends one report per asset.
abstract contract ReportReceiver is IReceiver, Ownable {
    /// abi.encode(uint8, uint64, uint64, bytes("")) is 5 words.
    uint256 private constant MIN_REPORT_LENGTH = 160;
    /// abi.encodePacked(bytes32 workflowId, bytes10 workflowName, address workflowOwner); the KeystoneForwarder
    /// passes 64 bytes (2-byte reportId tail). Source: CRE "Building Consumer Contracts", metadata length and layout.
    uint256 private constant MIN_METADATA_LENGTH = 62;

    address public forwarder;
    uint64 public expectedChainSelector;
    uint64 public maxFutureSkew = 300;
    uint64 public maxReportDelay = 1800;
    address public expectedWorkflowOwner;
    bytes10 public expectedWorkflowName;
    mapping(uint8 kind => uint64) public lastScheduledAt;
    mapping(bytes32 reportHash => bool) public seenReport;

    error ZeroAddress();
    error InvalidSender(address sender);
    error MetadataTooShort(uint256 length);
    error NameRequiresOwner();
    error WrongWorkflowOwner(address workflowOwner);
    error WrongWorkflowName(bytes10 workflowName);
    error MalformedReport();
    error UnknownKind(uint8 kind);
    error WrongChainSelector(uint64 chainSelector);
    error ReportFromFuture(uint64 scheduledAt);
    error ReportTooOld(uint64 scheduledAt);
    error StaleReport(uint8 kind, uint64 scheduledAt, uint64 lastScheduledAt);
    error ReplayedReport(bytes32 reportHash);

    event ReportAccepted(uint8 indexed kind, uint64 scheduledAt, bytes32 reportHash);
    event ForwarderSet(address forwarder);
    event ChainSelectorSet(uint64 chainSelector);
    event TimingSet(uint64 maxFutureSkew, uint64 maxReportDelay);
    event WorkflowIdentitySet(address workflowOwner, bytes10 workflowName);

    constructor(address forwarder_, uint64 chainSelector_) Ownable(msg.sender) {
        _setForwarder(forwarder_);
        expectedChainSelector = chainSelector_;
        emit ChainSelectorSet(chainSelector_);
    }

    // ------------------------------------------------------------------ report entry

    /// @inheritdoc IReceiver
    function onReport(bytes calldata metadata, bytes calldata report) external {
        if (msg.sender != forwarder) revert InvalidSender(msg.sender);
        _checkMetadata(metadata);
        if (report.length < MIN_REPORT_LENGTH) revert MalformedReport();
        (uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes memory payload) =
            abi.decode(report, (uint8, uint64, uint64, bytes));
        if (kind == 0) revert UnknownKind(kind);
        if (chainSelector != expectedChainSelector) revert WrongChainSelector(chainSelector);
        if (uint256(scheduledAt) > block.timestamp + maxFutureSkew) revert ReportFromFuture(scheduledAt);
        if (uint256(scheduledAt) + maxReportDelay < block.timestamp) revert ReportTooOld(scheduledAt);
        uint64 last = lastScheduledAt[kind];
        if (scheduledAt < last) revert StaleReport(kind, scheduledAt, last);
        bytes32 h = keccak256(report);
        if (seenReport[h]) revert ReplayedReport(h);

        lastScheduledAt[kind] = scheduledAt;
        seenReport[h] = true;
        _handle(kind, payload);
        emit ReportAccepted(kind, scheduledAt, h);
    }

    /// @dev Handle one accepted report. Revert with a custom error for an unsupported kind or invalid payload.
    function _handle(uint8 kind, bytes memory payload) internal virtual;

    // ------------------------------------------------------------------ admin

    function setForwarder(address forwarder_) external onlyOwner {
        _setForwarder(forwarder_);
    }

    function setExpectedChainSelector(uint64 chainSelector_) external onlyOwner {
        expectedChainSelector = chainSelector_;
        emit ChainSelectorSet(chainSelector_);
    }

    function setTiming(uint64 maxFutureSkew_, uint64 maxReportDelay_) external onlyOwner {
        maxFutureSkew = maxFutureSkew_;
        maxReportDelay = maxReportDelay_;
        emit TimingSet(maxFutureSkew_, maxReportDelay_);
    }

    /// @notice Optional workflow identity checks, off when zero. Simulation metadata may be empty, so keep them off for
    ///         `cre workflow simulate`. As in CRE's ReceiverTemplate, a name check requires an owner check (names are
    ///         unique per owner only and truncated to 10 bytes).
    function setWorkflowIdentity(address workflowOwner, bytes10 workflowName) external onlyOwner {
        if (workflowName != bytes10(0) && workflowOwner == address(0)) revert NameRequiresOwner();
        expectedWorkflowOwner = workflowOwner;
        expectedWorkflowName = workflowName;
        emit WorkflowIdentitySet(workflowOwner, workflowName);
    }

    function supportsInterface(bytes4 interfaceId) public view virtual returns (bool) {
        return interfaceId == type(IReceiver).interfaceId || interfaceId == type(IERC165).interfaceId;
    }

    // ------------------------------------------------------------------ internal

    function _setForwarder(address forwarder_) private {
        if (forwarder_ == address(0)) revert ZeroAddress();
        forwarder = forwarder_;
        emit ForwarderSet(forwarder_);
    }

    /// Layout per CRE ReceiverTemplate._decodeMetadata: workflowId [0,32), workflowName [32,42), workflowOwner [42,62).
    function _checkMetadata(bytes calldata metadata) private view {
        address wantOwner = expectedWorkflowOwner;
        if (wantOwner == address(0)) return;
        if (metadata.length < MIN_METADATA_LENGTH) revert MetadataTooShort(metadata.length);
        address gotOwner = address(bytes20(metadata[42:62]));
        if (gotOwner != wantOwner) revert WrongWorkflowOwner(gotOwner);
        bytes10 wantName = expectedWorkflowName;
        if (wantName != bytes10(0)) {
            bytes10 gotName = bytes10(metadata[32:42]);
            if (gotName != wantName) revert WrongWorkflowName(gotName);
        }
    }
}
