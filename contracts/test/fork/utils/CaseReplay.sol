// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test, Vm, console2} from "forge-std/Test.sol";
import {VmSafe} from "forge-std/Vm.sol";
import {LiquidationFixture} from "./AaveV4.sol";

/// Shared per-case replay for the F05 fork tests (docs/specs/F05-plan.md §8, D3 redesign). Each case runs in its own
/// forge invocation on a CLI fork at block N-1 with --network base (script/fork_parity.sh sets GG_CASE); the
/// Coinbase c-tokens (code 0xEF) only execute there. The helpers set the block env to N and replay block N's earlier
/// txs, so the state is the one the case met on chain.
abstract contract CaseReplay is Test {
    bytes32 internal constant EIP1967_IMPL = 0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc;

    /// The case named by GG_CASE, or skip.
    function _case() internal returns (LiquidationFixture.Case memory c, LiquidationFixture.Tx memory t) {
        string memory h = vm.envOr("GG_CASE", string(""));
        if (bytes(h).length == 0) vm.skip(true);
        c = LiquidationFixture.loadCase(vm.parseBytes32(h));
        LiquidationFixture.Tx[] memory txs = LiquidationFixture.load();
        for (uint256 i; i < txs.length; ++i) {
            if (txs[i].txHash == c.txHash) t = txs[i];
        }
        require(t.txHash == c.txHash, "case not in aave_liquidations.json");
    }

    /// (a) fork position and block env for block N (owner amendment 1).
    function _enterBlock(LiquidationFixture.Case memory c) internal {
        assertEq(block.chainid, 8453, "(a) chain id");
        assertEq(block.number, c.blockNumber - 1, "(a) CLI fork is at N-1");
        address spoke = LiquidationFixture.spoke();
        assertEq(
            address(uint160(uint256(vm.load(spoke, EIP1967_IMPL)))), LiquidationFixture.spokeImpl(), "(a) spoke impl"
        );
        vm.roll(c.header.number);
        vm.warp(c.header.timestamp);
        vm.fee(c.header.baseFee);
        vm.coinbase(c.header.coinbase);
        vm.prevrandao(c.header.prevrandao);
        assertEq(vm.getBlockNumber(), c.blockNumber, "(a) block.number = N");
        assertEq(vm.getBlockTimestamp(), c.header.timestamp, "(a) timestamp");
        assertEq(block.basefee, c.header.baseFee, "(a) basefee");
        assertEq(block.coinbase, c.header.coinbase, "(a) coinbase");
        assertEq(block.prevrandao, uint256(c.header.prevrandao), "(a) prevrandao");
    }

    /// Whether the top-level frame of a transacted tx reverted. The recording also holds access records on the
    /// cheatcode address itself (kind Extcodesize, depth 1, seen in the D3 diagnostic), so the tx's frame is the first
    /// Call or Create, off the cheatcode address, at the lowest depth.
    function _topReverted(Vm.AccountAccess[] memory acc) internal pure returns (bool) {
        uint256 top = type(uint256).max;
        for (uint256 i; i < acc.length; ++i) {
            if (acc[i].account == address(vm)) continue;
            if (acc[i].kind != VmSafe.AccountAccessKind.Call && acc[i].kind != VmSafe.AccountAccessKind.Create) {
                continue;
            }
            if (top == type(uint256).max || acc[i].depth < acc[top].depth) top = i;
        }
        require(top != type(uint256).max, "no top-level frame recorded");
        return acc[top].reverted;
    }

    /// (g) replay every earlier tx of block N in order; each must succeed or revert as its receipt says.
    function _replayPrior(LiquidationFixture.Case memory c) internal returns (uint256 mismatches) {
        uint256 reverted;
        for (uint256 i; i < c.priorHashes.length; ++i) {
            bool rev = this.replayOne(c.priorHashes[i]);
            if (rev != (c.priorStatus[i] == 0)) {
                console2.log("(g) STATUS MISMATCH at prior index", i);
                console2.logBytes32(c.priorHashes[i]);
                console2.log("  receipt status", c.priorStatus[i], "replay reverted", rev);
                ++mismatches;
            }
            if (rev) ++reverted;
        }
        console2.log("(g) prior txs replayed", c.priorHashes.length, "of which reverted (as on chain)", reverted);
    }

    /// Transact one tx and return whether its top frame reverted. An external self-call, so the decoded state diff
    /// lives in this frame's memory and is freed on return: in one frame, 318 decoded diffs ran the test into
    /// MemoryOOG at the 2^30 test gas limit (D3 run 1, case 0xc19f69a6).
    function replayOne(bytes32 h) external returns (bool) {
        vm.startStateDiffRecording();
        vm.transact(h);
        return _topReverted(vm.stopAndReturnStateDiff());
    }

    function _tail(bytes memory d) internal pure returns (bytes memory out) {
        out = new bytes(d.length - 4);
        for (uint256 i; i < out.length; ++i) {
            out[i] = d[i + 4];
        }
    }
}
