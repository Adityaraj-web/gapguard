// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {AggregatorV3Interface} from "./interfaces/AggregatorV3Interface.sol";

/// @title ReplayFeed — owner-driven AggregatorV3 mock (TEST FEED)
/// @notice Stands in for the Coinbase price sources on Robinhood Chain testnet, which has none (D-010), and in tests.
///         Every answer is set by the owner: it is not a market price.
contract ReplayFeed is AggregatorV3Interface, Ownable {
    struct Round {
        int256 answer;
        uint64 updatedAt;
    }

    error NoData();
    error UnknownRound(uint80 roundId);
    error FutureUpdatedAt(uint256 updatedAt);

    /// @dev Same shape as Chainlink's legacy AnswerUpdated event.
    event AnswerUpdated(int256 indexed current, uint256 indexed roundId, uint256 updatedAt);

    uint8 public constant decimals = 8;
    uint256 public constant version = 1;
    string private _description;
    uint80 public latestRound;
    mapping(uint80 => Round) private _rounds;

    constructor(string memory label) Ownable(msg.sender) {
        _description = string.concat("Gapguard ReplayFeed (TEST FEED, owner-set) ", label);
    }

    function description() external view returns (string memory) {
        return _description;
    }

    /// @notice New round with updatedAt = block.timestamp.
    function push(int256 answer) external onlyOwner {
        _push(answer, block.timestamp);
    }

    /// @notice New round with a chosen updatedAt (tests and replays only); updatedAt must not be in the future.
    function pushAt(int256 answer, uint256 updatedAt) external onlyOwner {
        if (updatedAt > block.timestamp) revert FutureUpdatedAt(updatedAt);
        _push(answer, updatedAt);
    }

    function getRoundData(uint80 roundId) external view returns (uint80, int256, uint256, uint256, uint80) {
        if (roundId == 0 || roundId > latestRound) revert UnknownRound(roundId);
        return _round(roundId);
    }

    function latestRoundData() external view returns (uint80, int256, uint256, uint256, uint80) {
        if (latestRound == 0) revert NoData();
        return _round(latestRound);
    }

    function _push(int256 answer, uint256 updatedAt) private {
        uint80 id = latestRound + 1;
        latestRound = id;
        _rounds[id] = Round(answer, uint64(updatedAt));
        emit AnswerUpdated(answer, id, updatedAt);
    }

    function _round(uint80 id) private view returns (uint80, int256, uint256, uint256, uint80) {
        Round memory r = _rounds[id];
        return (id, r.answer, r.updatedAt, r.updatedAt, id);
    }
}
