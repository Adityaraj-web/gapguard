// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Window} from "../../src/lib/Types.sol";
import {CrossKeeper} from "../../src/cross/CrossKeeper.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {Reports} from "../utils/Reports.sol";
import {Schedule} from "../utils/Schedule.sol";
import {CrossFixture} from "../cross/utils/CrossFixture.sol";

/// F07 golden fixtures (docs/specs/F07-plan.md §4, T-R2/T-R3/T-S2). The hex files were made with `cast abi-encode` from
/// the inputs in test/fixtures/f07_reports.json; the CRE workflow's TypeScript encoder must produce the same bytes.
/// Here they are rebuilt with the Solidity helpers and delivered through the real CrossKeeper.
contract F07FixturesTest is CrossFixture {
    // inputs of test/fixtures/f07_reports.json (deterministic CrossFixture deployment addresses)
    address constant FX_TSLA = 0x2e234DAe75C793f67A35089C9d99245E1C58470b;
    address constant FX_ALICE = 0x328809Bc894f92807417D2dAD6b7C998c1aFdac6;
    address constant FX_CAROL = 0xA4d4c1f8a763Ef6a0140D04291eCEef913Ffc272;
    address constant FX_BOB = 0x1D96F2f6BeF1202E4Ce1Ff6Dad0c2CB002861d3e;
    uint64 constant FX_ENLIST_AT = 1_796_605_230; // resumeAt + 30 of closure 20261204
    uint64 constant FX_CLEAR_AT = 1_796_608_200; // crossEndsAt − settleBuffer (600)

    CrossKeeper keeper;
    address t;

    function setUp() public override {
        super.setUp();
        keeper = new CrossKeeper(forwarder, SEL, IOpeningCross(address(cross)));
        t = address(tsla);
        _position(alice, tsla, 100e18, 9_900);
        _position(bob, tsla, 50e18, 9_900);
        _position(carol, tsla, 10e18, 5_000);
    }

    function _fixture(string memory name) internal view returns (bytes memory) {
        return vm.parseBytes(vm.trim(vm.readFile(string.concat("test/fixtures/", name))));
    }

    function _users() internal pure returns (address[] memory us) {
        us = new address[](3);
        us[0] = FX_ALICE;
        us[1] = FX_CAROL;
        us[2] = FX_BOB;
    }

    function _send(bytes memory rep) internal {
        vm.prank(forwarder);
        keeper.onReport("", rep);
    }

    function test_fixtureInputs_matchDeployment() public view {
        assertEq(t, FX_TSLA);
        assertEq(alice, FX_ALICE);
        assertEq(carol, FX_CAROL);
        assertEq(bob, FX_BOB);
        assertEq(w.closureId, 20261204);
        assertEq(w.resumeAt + 30, FX_ENLIST_AT);
        assertEq(w.crossEndsAt - cross.settleBuffer(), FX_CLEAR_AT);
    }

    function test_enlistFixture_bytes() public view {
        bytes memory built = Reports.envelope(2, SEL, FX_ENLIST_AT, abi.encode(FX_TSLA, _users()));
        assertEq(built, _fixture("enlist_report_example.hex"));
        assertEq(built.length, 352);
    }

    function test_clearFixture_bytes() public view {
        bytes memory built = Reports.envelope(3, SEL, FX_CLEAR_AT, abi.encode(FX_TSLA, uint64(20261204)));
        assertEq(built, _fixture("clear_report_example.hex"));
        assertEq(built.length, 224);
    }

    function test_fixtures_deliverThroughCrossKeeper() public {
        _freezeWithBand();
        _bid(bidder1, t, 20, 20_000e6);
        _bid(bidder2, t, 5, 15_000e6);
        _reopen(9_000);
        assertEq(block.timestamp, FX_ENLIST_AT);
        vm.expectEmit(address(keeper));
        emit CrossKeeper.KeeperEnlist(t, 2, 1); // carol is healthy: skipped
        _send(_fixture("enlist_report_example.hex"));
        assertEq(cross.lotCount(t, CID), 2);
        assertEq(keeper.lastScheduledAt(2), FX_ENLIST_AT);

        vm.warp(FX_CLEAR_AT);
        _send(_fixture("clear_report_example.hex"));
        IOpeningCross.Cross memory c = _cx(t);
        assertTrue(c.result.mode >= CM.MODE_PRO_RATA && c.result.mode <= CM.MODE_UNDER);
        assertEq(c.unsettledLots, 0);
        assertEq(keeper.lastScheduledAt(3), FX_CLEAR_AT);
    }

    /// T-S2: the 58 bundled windows, encoded as abi.encode(Window[]), equal F04's Schedule.load() (the windows F09 pushes).
    function test_windowsFixture_equalsSchedule() public view {
        Window[] memory ws = Schedule.load();
        assertEq(ws.length, 58);
        assertEq(abi.encode(ws), _fixture("windows_58.hex"));
    }
}
