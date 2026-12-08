// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test, Vm, console2} from "forge-std/Test.sol";
import {VmSafe} from "forge-std/Vm.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {AaveV4, ISpokeV4, IAaveOracleV4Full, LiquidationFixture} from "./utils/AaveV4.sol";
import {CaseReplay} from "./utils/CaseReplay.sol";

/// F05 gate D3 (docs/specs/F05-plan.md §2 and §8, D3 redesign): the Foundry mechanics the parity test relies on.
///
/// The Coinbase c-tokens (0xB200…) carry the one-byte code 0xEF, a Base-native token. Foundry only executes them on a
/// CLI fork with `--network base`, not on a vm.createSelectFork fork. So every case runs in its own forge invocation,
/// driven by script/fork_parity.sh:
///   GG_CASE=<txHash> forge test --network base --fork-url $BASE_RPC_URL --fork-block-number <N-1> --match-test ^test_case_
/// The `test_case_*` tests skip when GG_CASE is unset, so the plain fork command (FOUNDRY_PROFILE=fork forge test) still
/// runs F04's fork tests and test_D3cd_dealAndMock as before.
///
/// Checks: (a) the CLI fork is at N-1 on chain 8453 and the block env is set to block N from the fixture header;
/// (b) transact(target) under state-diff recording exposes the inner spoke.liquidationCall calldata and emits
/// LiquidationCall, for direct and bot-routed txs; (c) deal() on Base USDC; (d) mockCall on a source's latestAnswer()
/// moves AaveOracle.getReservePrice; (e) peak RSS, measured outside with /usr/bin/time -v; (f) a c-token's balanceOf and
/// transfer execute; (g) every earlier tx of block N (type 0x7e deposits skipped) replays with its on-chain receipt
/// status; (h) the replayed LiquidationCall logs equal the on-chain receipt's logs byte for byte.
contract ForkMechanicsForkTest is CaseReplay {
    uint256 constant PIN = 65_944_386; // F01 verification block (CONTEXT)
    uint256 constant TSLAC = 6; // reserve ids: CONTEXT (F01) and D2
    uint256 constant USDC_RID = 7;

    /// Forge prints no logs for skipped tests, so this one line says what the plain fork command leaves out.
    function test_perCaseNotice() public view {
        if (bytes(vm.envOr("GG_CASE", string(""))).length == 0) {
            console2.log("GG_CASE unset: per-case replay and Aave parity NOT run (use script/fork_parity.sh)");
        }
    }

    function test_case_D3abgh_replay() public {
        (LiquidationFixture.Case memory c, LiquidationFixture.Tx memory t) = _case();
        address spoke = LiquidationFixture.spoke();
        _enterBlock(c);
        assertEq(_replayPrior(c), 0, "(g) prior tx statuses match receipts");

        vm.recordLogs();
        vm.startStateDiffRecording();
        vm.transact(c.txHash);
        Vm.AccountAccess[] memory acc = vm.stopAndReturnStateDiff();
        Vm.Log[] memory logs = vm.getRecordedLogs();
        assertEq(_topReverted(acc) ? 0 : 1, c.receiptStatus, "target status");

        uint256 calls;
        for (uint256 i; i < acc.length; ++i) {
            if (
                acc[i].account == spoke && acc[i].kind == VmSafe.AccountAccessKind.Call && acc[i].data.length >= 4
                    && bytes4(acc[i].data) == ISpokeV4.liquidationCall.selector && !acc[i].reverted
            ) {
                (uint256 coll, uint256 debt, address user, uint256 cover, bool shares) =
                    abi.decode(_tail(acc[i].data), (uint256, uint256, address, uint256, bool));
                console2.log("(b) liquidationCall coll", coll, "debt", debt);
                console2.log("    user", user, "debtToCover", cover);
                console2.log("    receiveShares", shares, "direct", t.to == spoke);
                assertEq(coll, t.collateralReserveId, "(b) collateral id = API");
                ++calls;
            }
        }
        assertEq(calls, c.liquidationLogCount, "(b) one captured liquidationCall per LiquidationCall log");

        uint256 n;
        for (uint256 i; i < logs.length; ++i) {
            if (logs[i].emitter != spoke || logs[i].topics[0] != AaveV4.LIQUIDATION_CALL_TOPIC) continue;
            assertEq(
                keccak256(abi.encode(logs[i].topics, logs[i].data)),
                LiquidationFixture.receiptLogHash(c.txHash, n),
                "(h) keccak(topics, data) = receipt"
            );
            ++n;
        }
        assertEq(n, c.liquidationLogCount, "(h) LiquidationCall log count = receipt");
        assertGt(n, 0, "(b) LiquidationCall emitted");
        console2.log("(h) LiquidationCall logs equal to receipt:", n);
    }

    /// Regression for the revert detector (_topReverted) on case 0xc19f69a6, block 51,778,182: earlier tx #0
    /// 0xc795ab7e… succeeded (receipt status 1, gasUsed 21,000 of 50,000) and #9 0x609e189d… reverted (status 0,
    /// gasUsed 33,290 of 243,288: a REVERT, not out of gas). Its first version read the cheatcode's own access record and
    /// called #9 a success. Known limit (D3 diagnostic, docs/notes/aave-v4-liquidation.md): a halt such as out of gas is
    /// not flagged, because Foundry's state diff marks only reverts.
    function test_case_D3_detectorRegression() public {
        (LiquidationFixture.Case memory c,) = _case();
        if (c.txHash != 0xc19f69a6f03bc7f2edd235e180fa1a1b4160c6547f06fe311c3a05c8d0997382) vm.skip(true);
        bytes32 ok = 0xc795ab7e568e0d9498dd54dc5166de61f31319f4a38203c5c97575bb22186ffa;
        bytes32 bad = 0x609e189d7adfe15ab7e483f352a00697266c601bbf31657bc310b121396d6b3e;
        assertEq(c.priorHashes[0], ok);
        assertEq(c.priorStatus[0], 1);
        assertEq(c.priorHashes[9], bad);
        assertEq(c.priorStatus[9], 0);
        _enterBlock(c);
        (bool f0,,,) = this.replayOne(ok, c.priorGasLimit[0]);
        assertFalse(f0, "known success read as success");
        for (uint256 i = 1; i < 9; ++i) {
            this.replayOne(c.priorHashes[i], c.priorGasLimit[i]);
        }
        (bool f9,,,) = this.replayOne(bad, c.priorGasLimit[9]);
        assertTrue(f9, "known revert read as failed");
    }

    /// Regression for halts (owner fix item 2): on case 0x469c7aa5, block 53,257,370, earlier tx #116 0x6f1218a7… ran
    /// out of gas on chain (gas limit = gasUsed = 42,000, status 0). The state diff does not flag it; the detector must
    /// read it as failed through the frame's remaining gas.
    function test_case_D3_detectorHaltRegression() public {
        (LiquidationFixture.Case memory c,) = _case();
        if (c.txHash != 0x469c7aa5ed8a92edd568ae04658bf845d2d6192bd627f8d466b023aee7ff7295) vm.skip(true);
        bytes32 oog = 0x6f1218a7b0c0232e587d9feef7b4e98f54325d936b126cd1dd474d4736a1040a;
        assertEq(c.priorHashes[116], oog);
        assertEq(c.priorStatus[116], 0);
        assertEq(c.priorGasLimit[116], 42_000);
        assertEq(c.priorGasUsed[116], 42_000);
        _enterBlock(c);
        for (uint256 i; i < 116; ++i) {
            this.replayOne(c.priorHashes[i], c.priorGasLimit[i]);
        }
        vm.startStateDiffRecording();
        vm.transact(oog);
        Vm.Gas memory g = vm.lastCallGas();
        assertFalse(_topReverted(vm.stopAndReturnStateDiff()), "the state diff alone does not flag the halt");
        assertEq(g.gasRemaining, 0, "the frame used all its gas");
        assertEq(g.gasLimit, 20_368, "frame gas = 42,000 - 21,632 intrinsic");
    }

    /// The same tx through replayOne reads as failed (run after the 116 earlier txs, in its own test).
    function test_case_D3_detectorHaltReadsFailed() public {
        (LiquidationFixture.Case memory c,) = _case();
        if (c.txHash != 0x469c7aa5ed8a92edd568ae04658bf845d2d6192bd627f8d466b023aee7ff7295) vm.skip(true);
        _enterBlock(c);
        for (uint256 i; i < 5; ++i) {
            this.replayOne(c.priorHashes[i], c.priorGasLimit[i]);
        }
        // #5 0x16d761d2…: a plain transfer, gas limit = gasUsed = 21,000 (no execution gas), status 1
        assertEq(c.priorHashes[5], 0x16d761d22c8612c212bb266d84dbe8006d7c0bc20ece1d45b746968abaab478d);
        assertEq(c.priorGasLimit[5], 21_000);
        (bool f5,,,) = this.replayOne(c.priorHashes[5], c.priorGasLimit[5]);
        assertFalse(f5, "a 21,000-gas transfer that used its whole limit reads as success");
        for (uint256 i = 6; i < 116; ++i) {
            this.replayOne(c.priorHashes[i], c.priorGasLimit[i]);
        }
        (bool failed, uint256 gasUsed, bool known,) = this.replayOne(c.priorHashes[116], 42_000);
        assertTrue(known, "frame gas known for a call tx");
        assertTrue(failed, "on-chain out-of-gas reads as failed");
        assertEq(gasUsed, 42_000, "replay gasUsed = receipt gasUsed");
    }

    /// (f) a c-token (code 0xEF) executes balanceOf and transfer on the CLI fork, at the case's pre-state.
    function test_case_D3f_cToken() public {
        (LiquidationFixture.Case memory c, LiquidationFixture.Tx memory t) = _case();
        _enterBlock(c);
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        AaveV4.Reserve memory r = spoke.getReserve(t.collateralReserveId);
        assertEq(r.underlying.code, hex"ef", "c-token code is 0xEF");
        uint256 bal = IERC20(r.underlying).balanceOf(r.hub);
        assertGt(bal, 0, "(f) c-token balanceOf executes");
        address to = makeAddr("d3f");
        vm.prank(r.hub);
        IERC20(r.underlying).transfer(to, 1);
        assertEq(IERC20(r.underlying).balanceOf(to), 1, "(f) c-token transfer executes");
        assertEq(IERC20(r.underlying).balanceOf(r.hub), bal - 1, "(f) sender debited");
    }

    /// (c), (d) on the CLI fork at the case's pre-state (Tier B runs there).
    function test_case_D3cd_dealAndMock() public {
        (LiquidationFixture.Case memory c, LiquidationFixture.Tx memory t) = _case();
        _enterBlock(c);
        _dealAndMock(t.collateralReserveId);
    }

    /// (c), (d) on a vm.createSelectFork fork (the plain fork command).
    function test_D3cd_dealAndMock() public {
        vm.createSelectFork(vm.envString("BASE_RPC_URL"), PIN);
        _dealAndMock(TSLAC);
    }

    function _dealAndMock(uint256 coll) internal {
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        address usdc = spoke.getReserve(USDC_RID).underlying;
        address a = makeAddr("d3");
        deal(usdc, a, 1_000e6);
        assertEq(IERC20(usdc).balanceOf(a), 1_000e6, "(c) deal");
        vm.prank(a);
        IERC20(usdc).transfer(address(0xBEEF), 1e6);
        assertEq(IERC20(usdc).balanceOf(a), 999e6, "(c) transfer");

        IAaveOracleV4Full o = IAaveOracleV4Full(spoke.ORACLE());
        address src = o.getReserveSource(coll);
        uint256 before = o.getReservePrice(coll);
        vm.mockCall(src, abi.encodeWithSignature("latestAnswer()"), abi.encode(int256(before / 2)));
        assertEq(o.getReservePrice(coll), before / 2, "(d) mocked latestAnswer reaches AaveOracle");
    }
}
