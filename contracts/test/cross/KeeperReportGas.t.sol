// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {console2} from "forge-std/console2.sol";
import {BandUpdate} from "../../src/lib/Types.sol";
import {CrossKeeper} from "../../src/cross/CrossKeeper.sol";
import {IOpeningCross} from "../../src/interfaces/IOpeningCross.sol";
import {Reports} from "../utils/Reports.sol";
import {CrossFixture} from "./utils/CrossFixture.sol";

/// F07 §3.5: gas of whole CRE reports as the forwarder delivers them (receiver.onReport), with every touched contract
/// cooled first (vm.cool), so storage is priced as in a fresh transaction. Excluded: the 21,000 base cost, calldata and
/// the forwarder's own work (measured end to end on the local Anvil fork, cre/README.md). These numbers size N_ENLIST
/// and each report's gasLimit in cre/gapguard-workflow/config/*.json (rule: measured × 1.25 ≤ 10,000,000, the CRE
/// ChainWrite.EVM.TransactionGasLimit). Run: forge test --match-contract KeeperReportGas -vv
contract KeeperReportGasTest is CrossFixture {
    CrossKeeper keeper;
    address t;

    // CRE simulation limit (cre workflow limits export, CLI v1.42.0) and the owner's headroom rule (≥ 20 %)
    uint256 constant CRE_TX_GAS = 10_000_000;
    uint256 constant BUDGET = CRE_TX_GAS * 100 / 125; // 8,000,000
    // the chosen batch size (cre/gapguard-workflow/config: nEnlist); see test_gas_enlist_chosenBatchFits
    uint256 constant N_ENLIST = 20;

    function setUp() public override {
        super.setUp();
        keeper = new CrossKeeper(forwarder, SEL, IOpeningCross(address(cross)));
        t = address(tsla);
        _supply(lender, 100_000_000e6);
    }

    function _cool() internal {
        vm.cool(address(keeper));
        vm.cool(address(cross));
        vm.cool(address(market));
        vm.cool(address(reg));
        vm.cool(address(oracle));
        vm.cool(address(feedTsla));
        vm.cool(address(feedAmzn));
        vm.cool(address(usdc));
        vm.cool(address(tsla));
    }

    function _borrowers(uint256 n) internal returns (address[] memory us) {
        us = new address[](n);
        for (uint256 i; i < n; ++i) {
            us[i] = address(uint160(0xB000 + i));
            _position(us[i], tsla, 10e18 + i * 1e17, 9_900);
        }
    }

    /// One kind-2 report enlisting n under-water users; the cross is opened by this report (no bids: worst case).
    function _enlistGas(uint256 n) internal returns (uint256 used) {
        address[] memory us = _borrowers(n);
        _freezeWithBand();
        _reopen(9_000);
        bytes memory rep = Reports.envelope(2, SEL, uint64(block.timestamp), abi.encode(t, us));
        _cool();
        vm.prank(forwarder);
        uint256 g = gasleft();
        keeper.onReport("", rep);
        used = g - gasleft();
        assertEq(cross.lotCount(t, CID), n);
    }

    function test_gas_enlist_1() public {
        console2.log("gas kind-2 enlist n=1 (opens cross)", _enlistGas(1));
    }

    function test_gas_enlist_8() public {
        console2.log("gas kind-2 enlist n=8 (opens cross)", _enlistGas(8));
    }

    function test_gas_enlist_16() public {
        console2.log("gas kind-2 enlist n=16 (opens cross)", _enlistGas(16));
    }

    function test_gas_enlist_20() public {
        console2.log("gas kind-2 enlist n=20 (opens cross)", _enlistGas(20));
    }

    function test_gas_enlist_24() public {
        console2.log("gas kind-2 enlist n=24 (opens cross)", _enlistGas(24));
    }

    function test_gas_enlist_32() public {
        console2.log("gas kind-2 enlist n=32 (opens cross)", _enlistGas(32));
    }

    function test_gas_enlist_chosenBatchFits() public {
        uint256 used = _enlistGas(N_ENLIST);
        console2.log("gas kind-2 enlist n=N_ENLIST", used);
        assertLe(used, BUDGET);
    }

    /// Kind 3 worst case: 256 bids over 512 ticks, 64 lots; the keeper clears, then settles while gas lasts. Called with
    /// the CRE cap minus a 300k allowance for intrinsic gas, calldata and the forwarder: it must not run out of gas,
    /// and what it cannot settle stays for the next CLEAR report.
    function test_gas_clear_worstCase_fitsCap() public {
        address[] memory us = _borrowers(64);
        _freezeWithBand();
        for (uint256 i; i < 256; ++i) {
            _bid(address(uint160(0xC000 + i)), t, 2 * i + (i == 255 ? 1 : 0), 10e6);
        }
        _reopen(9_000);
        address[] memory a = new address[](32);
        address[] memory b = new address[](32);
        for (uint256 i; i < 32; ++i) {
            a[i] = us[i];
            b[i] = us[32 + i];
        }
        cross.enlistMany(a, t);
        cross.enlistMany(b, t);
        vm.warp(_clearAt());
        bytes memory rep = Reports.envelope(3, SEL, uint64(block.timestamp), abi.encode(t, CID));
        _cool();
        vm.prank(forwarder);
        uint256 g = gasleft();
        keeper.onReport{gas: CRE_TX_GAS - 300_000}("", rep);
        uint256 used = g - gasleft();
        IOpeningCross.Cross memory c = _cx(t);
        console2.log("gas kind-3 clear+settle worst (256 bids, 64 lots)", used);
        console2.log("  lots left unsettled for the next CLEAR", c.unsettledLots);
        assertTrue(c.result.mode != 0);
        assertLe(used, CRE_TX_GAS - 300_000);

        // the follow-up CLEAR settles the rest
        vm.warp(block.timestamp + 60);
        rep = Reports.envelope(3, SEL, uint64(block.timestamp), abi.encode(t, CID));
        _cool();
        vm.prank(forwarder);
        g = gasleft();
        keeper.onReport{gas: CRE_TX_GAS - 300_000}("", rep);
        console2.log("gas kind-3 follow-up settle", g - gasleft());
        assertEq(_cx(t).unsettledLots, 0);
    }

    function _bandGas(uint256 n) internal returns (uint256 used) {
        BandUpdate[] memory us = new BandUpdate[](n);
        for (uint256 i; i < n; ++i) {
            address a = i == 0 ? address(tsla) : i == 1 ? address(amzn) : address(uint160(0xA000 + i));
            if (i >= 2) reg.addAsset(a);
            us[i] = BandUpdate(a, CID, P_TSLA, LO, HI, FB, 0, 0, false);
        }
        vm.warp(w.freezeStart + 300);
        bytes memory rep = Reports.band(SEL, uint64(block.timestamp), us);
        _cool();
        vm.prank(forwarder);
        uint256 g = gasleft();
        reg.onReport("", rep);
        used = g - gasleft();
    }

    function test_gas_band_2() public {
        console2.log("gas kind-1 band n=2 (first band of the window)", _bandGas(2));
    }

    function test_gas_band_7() public {
        console2.log("gas kind-1 band n=7 (first band of the window)", _bandGas(7));
    }

    function test_gas_band_16() public {
        uint256 used = _bandGas(16);
        console2.log("gas kind-1 band n=16 (first band of the window)", used);
        assertLe(used, BUDGET);
    }
}
