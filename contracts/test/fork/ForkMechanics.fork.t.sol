// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test, Vm, console2} from "forge-std/Test.sol";
import {VmSafe} from "forge-std/Vm.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {AaveV4, ISpokeV4, IAaveOracleV4Full, LiquidationFixture} from "./utils/AaveV4.sol";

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
contract ForkMechanicsForkTest is Test {
    uint256 constant PIN = 65_944_386; // F01 verification block (CONTEXT)
    uint256 constant TSLAC = 6; // reserve ids: CONTEXT (F01) and D2
    uint256 constant USDC_RID = 7;
    bytes32 constant EIP1967_IMPL = 0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc;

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

    /// Forge prints no logs for skipped tests, so this one line says what the plain fork command leaves out.
    function test_perCaseNotice() public view {
        if (bytes(vm.envOr("GG_CASE", string(""))).length == 0) {
            console2.log("GG_CASE unset: per-case replay and Aave parity NOT run (use script/fork_parity.sh)");
        }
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
            if (acc[i].kind != VmSafe.AccountAccessKind.Call && acc[i].kind != VmSafe.AccountAccessKind.Create) continue;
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
            if (acc[i].account == spoke && acc[i].kind == VmSafe.AccountAccessKind.Call && acc[i].data.length >= 4
                && bytes4(acc[i].data) == ISpokeV4.liquidationCall.selector && !acc[i].reverted) {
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
        assertFalse(this.replayOne(ok), "known success read as success");
        for (uint256 i = 1; i < 9; ++i) this.replayOne(c.priorHashes[i]);
        assertTrue(this.replayOne(bad), "known revert read as revert");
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

    function _tail(bytes memory d) internal pure returns (bytes memory out) {
        out = new bytes(d.length - 4);
        for (uint256 i; i < out.length; ++i) out[i] = d[i + 4];
    }
}
