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

    /// (g) replay every earlier tx of block N in order; each must fail or succeed as its receipt status says. Also logs,
    /// as a diagnostic only (not a pass rule), how many replayed gasUsed values equal the receipts'.
    function _replayPrior(LiquidationFixture.Case memory c) internal returns (uint256 mismatches) {
        uint256 failed;
        uint256 gasEqual;
        uint256 gasUnknown;
        for (uint256 i; i < c.priorHashes.length; ++i) {
            (bool fail_, uint256 gasUsed, bool gasKnown, bool cTok) =
                this.replayOne(c.priorHashes[i], c.priorGasLimit[i]);
            if (fail_ != (c.priorStatus[i] == 0)) {
                console2.log("(g) STATUS MISMATCH at prior index", i);
                console2.logBytes32(c.priorHashes[i]);
                console2.log("  receipt status", c.priorStatus[i], "replay failed", fail_);
                ++mismatches;
            }
            if (fail_) ++failed;
            if (!gasKnown) ++gasUnknown;
            else if (gasUsed == c.priorGasUsed[i]) ++gasEqual;
            else _logGasDiff(c.priorHashes[i], c.priorGasUsed[i], gasUsed, cTok);
        }
        console2.log("(g) prior txs replayed", c.priorHashes.length, "of which failed (as on chain)", failed);
        console2.log(
            string.concat(
                "    diagnostic: replay gasUsed = receipt gasUsed for ",
                vm.toString(gasEqual),
                ", differ for ",
                vm.toString(c.priorHashes.length - gasEqual - gasUnknown),
                ", no frame gas (contract creation: revert check only, no halt check) for ",
                vm.toString(gasUnknown)
            )
        );
    }

    /// Transact one tx. It failed if its top frame reverted (state diff) or halted: an exceptional halt (out of gas,
    /// invalid opcode) consumes all the frame's gas, so a frame that had execution gas ends with 0 remaining. A frame
    /// with no execution gas (a plain transfer whose gas limit is exactly the 21,000 intrinsic gas) also ends at 0 and
    /// succeeded: "gas used == gas limit" alone read 5 such transfers in block 53,257,370 as failed (fix diagnostic,
    /// 2026-12-08), so the rule requires frame gas > 0. A success that spends exactly all of a non-zero frame would
    /// still read as failed: a false (g) mismatch, never a silent pass. Foundry's state diff does not flag halts (D3: 0x6f1218a7, an on-chain out-of-gas, read as a success);
    /// vm.lastCallGas() after vm.transact reports the tx's top frame (D3 fix diagnostic: frame gas limit = tx gas
    /// limit - intrinsic gas). Also returns the replay's gasUsed estimate (tx gas limit - remaining, less the refund,
    /// capped at 1/5), for the diagnostic only. An external self-call, so the decoded state diff lives in this frame's
    /// memory and is freed on return (318 diffs in one frame ran into MemoryOOG, case 0xc19f69a6).
    function replayOne(bytes32 h, uint256 txGasLimit)
        external
        returns (bool failed, uint256 gasUsed, bool gasKnown, bool touchesCToken)
    {
        vm.startStateDiffRecording();
        vm.transact(h);
        Vm.Gas memory g = vm.lastCallGas();
        Vm.AccountAccess[] memory acc = vm.stopAndReturnStateDiff();
        bool reverted = _topReverted(acc);
        touchesCToken = _touchesCToken(acc);
        // lastCallGas records calls, not creates: after a contract-creation tx it still holds the test's previous call
        // (fix diagnostic: 0xa2e94fe0…, block 52,916,796, frame limit 9.08e18 for a 3,000,000-gas tx). The tx's frame
        // gets its gas limit minus intrinsic gas, so a frame larger than the tx limit is not the tx's.
        gasKnown = g.gasLimit < txGasLimit;
        failed = reverted || (gasKnown && g.gasLimit > 0 && g.gasRemaining == 0);
        if (gasKnown) {
            uint256 spent = txGasLimit - g.gasRemaining;
            uint256 refund = g.gasRefunded > 0 ? uint256(uint64(g.gasRefunded)) : 0;
            gasUsed = spent - (refund < spent / 5 ? refund : spent / 5);
        }
    }

    /// Diagnostic only (not a pass rule): one GASDIFF line per earlier tx whose replay gasUsed differs from its receipt.
    function _logGasDiff(bytes32 h, uint256 receipt, uint256 replay, bool cTok) internal pure {
        console2.log(
            string.concat(
                "    GASDIFF ",
                vm.toString(h),
                " receipt=",
                vm.toString(receipt),
                " replay=",
                vm.toString(replay),
                " diff=",
                vm.toString(int256(replay) - int256(receipt)),
                " cToken=",
                cTok ? "yes" : "no"
            )
        );
    }

    /// Whether the tx touched a c-token: an account whose code is the single byte 0xEF (Base-native token, CONTEXT).
    function _touchesCToken(Vm.AccountAccess[] memory acc) internal view returns (bool) {
        for (uint256 i; i < acc.length; ++i) {
            bytes memory code = acc[i].account.code;
            if (code.length == 1 && code[0] == 0xEF) return true;
        }
        return false;
    }

    function _tail(bytes memory d) internal pure returns (bytes memory out) {
        out = new bytes(d.length - 4);
        for (uint256 i; i < out.length; ++i) {
            out[i] = d[i + 4];
        }
    }
}
