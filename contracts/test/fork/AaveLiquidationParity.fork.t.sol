// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Vm, console2} from "forge-std/Test.sol";
import {VmSafe} from "forge-std/Vm.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {LiquidationMath as LM} from "../../src/market/LiquidationMath.sol";
import {AaveV4, ISpokeV4, IHubV4, IAaveOracleV4Full, LiquidationFixture} from "./utils/AaveV4.sol";
import {CaseReplay} from "./utils/CaseReplay.sol";

/// Thin external entry so a MustNotLeaveDust revert of the library can be caught.
contract LMCaller {
    function calculate(LM.CoreParams memory p) external pure returns (LM.Amounts memory) {
        return LM.calculate(p);
    }
}

/// F05 L3 HARD GATE (docs/specs/F05-plan.md §5): LiquidationMath against the live Aave V4 spoke on Base.
/// Tolerance is pre-registered as exact (0 wei) on every field. No tuning: a difference stops the build.
///
/// Tier A (real ground truth): for each selected case (aave_liquidations.json .selection.tierA minus tierAExcluded),
/// at the case's pre-state (CLI fork at N-1, block env N, earlier txs replayed): read every library input from the
/// spoke, hub and oracle views, compute the library result, transact the real tx and compare.
/// Tier B (mocked prices on real positions): on the pre-states of .selection.tierB, mock the user's collateral sources'
/// latestAnswer() (AaveOracle reads it, F21), all scaled by one factor, to HF ~0.95, ~0.85 and a crash (~0.3), plus
/// cover binding at half the debt to target, then liquidate from a fresh liquidator (receiveShares false) and compare.
///
/// Fields compared: HF, total collateral value, total debt value, active collateral and borrow counts (vs
/// getUserAccountData); the hub's previewRemoveByShares (F19); the bonus (vs getLiquidationBonus); from the
/// LiquidationCall event: debtAmountRestored, drawnSharesLiquidated, premiumDelta.restoredPremiumRay,
/// collateralAmountRemoved, collateralSharesLiquidated, collateralSharesToLiquidator; the fee shares; the collateral
/// sent to the liquidator and the debt asset pulled from it (Tier A: the c-token and USDC Transfer logs of the
/// liquidation, since bots swap in the same tx; Tier B: the fresh liquidator's balance changes); the deficit flag
/// (vs ReportDeficit); Tier A also the aave_reserves.csv CF, max bonus and fee against the chain at the block.
contract AaveLiquidationParityForkTest is CaseReplay {
    bytes32 constant TRANSFER_TOPIC = keccak256("Transfer(address,address,uint256)");
    string constant CSV = "../research/spike/data/aave_reserves.csv";

    struct Call {
        uint256 coll;
        uint256 debt;
        address user;
        uint256 cover;
        bool receiveShares;
        address liquidator;
    }

    struct Inputs {
        LM.CoreParams p;
        LM.AccountData lib; // library account data
        AaveV4.UserAccountData spoke; // getUserAccountData
        uint256 spokeBonus;
        uint256 libSuppliedAssets; // library previewRemoveByShares(supplied)
        uint256 hubSuppliedAssets; // hub previewRemoveByShares(supplied)
        address collToken;
        address collHub;
        address debtToken;
        address debtHub;
        uint32 collKey;
    }

    struct Observed {
        bool found;
        bool reverted;
        bytes4 revertSelector;
        uint256 debtAmountRestored;
        uint256 drawnSharesLiquidated;
        uint256 restoredPremiumRay;
        uint256 collateralAmountRemoved;
        uint256 collateralSharesLiquidated;
        uint256 collateralSharesToLiquidator;
        uint256 collToLiquidator;
        uint256 debtFromLiquidator;
        bool deficit;
    }

    struct Tally {
        uint256 compared;
        uint256 matched;
    }

    LMCaller lmc;

    function setUp() public {
        lmc = new LMCaller();
    }

    // ------------------------------------------------------------------------------------------------ Tier A

    function test_case_parity_tierA() public {
        (LiquidationFixture.Case memory c, LiquidationFixture.Tx memory t) = _case();
        if (
            !LiquidationFixture.inSelection(c.txHash, "tierA")
                || LiquidationFixture.inSelection(c.txHash, "tierAExcluded")
        ) {
            vm.skip(true);
        }
        _enterBlock(c);
        assertEq(_replayPrior(c), 0, "(g) prior tx statuses match receipts");

        Call memory k = _capture(c.txHash);
        assertEq(k.coll, t.collateralReserveId, "collateral id = API");
        assertEq(k.debt, t.debtReserveId, "debt id = API");

        Inputs memory inp = _inputs(k);
        (bool ok, LM.Amounts memory a) = _lib(inp.p);

        vm.recordLogs();
        vm.transact(c.txHash);
        Observed memory o = _observeLogs(vm.getRecordedLogs(), k, inp);

        Tally memory tl;
        _compareAll(tl, inp, ok, a, o, k.receiveShares, false);
        _compareCsv(tl, k.coll);
        _summary("A", c.txHash, "real", inp, ok, a, k, tl);
        assertEq(tl.matched, tl.compared, "parity: every field exact");
    }

    // ------------------------------------------------------------------------------------------------ Tier B

    function test_case_parity_tierB() public {
        (LiquidationFixture.Case memory c,) = _case();
        if (!LiquidationFixture.inSelection(c.txHash, "tierB")) vm.skip(true);
        _enterBlock(c);
        assertEq(_replayPrior(c), 0, "(g) prior tx statuses match receipts");
        Call memory k = _capture(c.txHash); // the real position: user, collateral and debt reserve

        uint256 failures;
        failures += _scenario(c.txHash, k, Spec("hf~0.95", 0.95e18, 0, false, false));
        failures += _scenario(c.txHash, k, Spec("hf~0.85", 0.85e18, 0, false, false));
        failures += _scenario(c.txHash, k, Spec("crash", 0.3e18, 0, false, false));
        failures += _scenario(c.txHash, k, Spec("coverHalf", 0.95e18, 0, true, false));
        assertEq(failures, 0, "parity: every field exact in every Tier B scenario");
    }

    /// Dust scenarios (owner fix item 4), pre-registered on .selection.tierBDust (0xd9a8d2f5, the debt-dust Tier A case
    /// with the largest apiDebt):
    /// - mustNotLeaveDust: real prices, cover = the full debt (drawn rayMulUp + premium fromRayUp) minus 1 unit; the
    ///   outcome field (both revert MustNotLeaveDust, or both succeed) and, on success, every other field is compared.
    ///   If the library does not revert, the path is reported unreachable on this position (first run: the position
    ///   is collateral-capped at real prices, so the cap path's repay stays below the cover) and left to L1.
    /// - collDust: the first common collateral price factor (scanning down from 1 in 0.5% steps to 1e-3) whose
    ///   library result takes the collateral-dust branch (LL L612-628) with debt remaining; if none, it is reported
    ///   unreachable on this position and left to L1.
    function test_case_parity_tierBDust() public {
        (LiquidationFixture.Case memory c,) = _case();
        if (!LiquidationFixture.inSelection(c.txHash, "tierBDust")) vm.skip(true);
        _enterBlock(c);
        assertEq(_replayPrior(c), 0, "(g) prior tx statuses match receipts");
        Call memory k = _capture(c.txHash);

        uint256 failures = _scenario(c.txHash, k, Spec("mustNotLeaveDust", 0, 0, false, true));
        uint256 f = _findCollDustFactor(k);
        if (f == 0) {
            console2.log(
                string.concat(
                    "  PARITY-UNREACHABLE case=",
                    _short(c.txHash),
                    " scenario=collDust: no factor 0.995^i (i <= 1379) reaches the branch (left to L1)"
                )
            );
        } else {
            failures += _scenario(c.txHash, k, Spec("collDust", 0, f, false, false));
        }
        assertEq(failures, 0, "parity: every field exact in every dust scenario");
    }

    /// Control for the mock-clearing check (owner fix item 6): vm.revertToState keeps a mock made after the snapshot
    /// (the leak seen in the first Tier B trial); vm.clearMockedCalls removes it. If Foundry changed, the first
    /// assertion fails and the check in _scenario would need a new look.
    function test_case_tierB_mockLeakControl() public {
        (LiquidationFixture.Case memory c,) = _case();
        if (!LiquidationFixture.inSelection(c.txHash, "tierBDust")) vm.skip(true);
        IAaveOracleV4Full o = IAaveOracleV4Full(ISpokeV4(LiquidationFixture.spoke()).ORACLE());
        uint256 real = o.getReservePrice(0);
        uint256 snap = vm.snapshotState();
        vm.mockCall(o.getReserveSource(0), abi.encodeWithSignature("latestAnswer()"), abi.encode(int256(real + 1)));
        assertEq(o.getReservePrice(0), real + 1);
        vm.revertToState(snap);
        assertEq(o.getReservePrice(0), real + 1, "revertToState does not undo a mock (the leak)");
        vm.clearMockedCalls();
        assertEq(o.getReservePrice(0), real, "clearMockedCalls does");
    }

    struct Spec {
        string name;
        uint256 targetHf; // 0: no HF target
        uint256 factor; // common collateral price factor (WAD); 0: none
        bool halfCover;
        bool fullDebtMinusOne;
    }

    struct Scn {
        Call k;
        Inputs inp;
        bool ok;
        LM.Amounts a;
        Observed o;
        uint256 price;
        uint256 collBefore;
        uint256 debtBefore;
        Tally tl;
    }

    function _scenario(bytes32 h, Call memory real, Spec memory sp) internal returns (uint256 failed) {
        uint256[] memory realPrices = _allPrices();
        uint256 snap = vm.snapshotState();
        Scn memory x;
        x.k = Call(real.coll, real.debt, real.user, type(uint256).max, false, makeAddr("tierB-liquidator"));
        if (sp.targetHf > 0) x.price = _mockPriceForHf(x.k, sp.targetHf);
        if (sp.factor > 0) x.price = _mockFactor(x.k, sp.factor);
        x.inp = _inputs(x.k);
        if (sp.halfCover) _halfCover(x);
        if (sp.fullDebtMinusOne) _fullDebtMinusOne(x);
        (x.ok, x.a) = _lib(x.inp.p);
        if (sp.fullDebtMinusOne && x.ok) {
            // pre-registered at real prices; not moved after the fact. Fields are still compared.
            console2.log(
                string.concat(
                    "  PARITY-UNREACHABLE case=",
                    _short(h),
                    " scenario=mustNotLeaveDust: the library does not revert at real prices, path=",
                    _path(x.inp.p, x.a),
                    " (left to L1)"
                )
            );
        }
        _liquidateFresh(x);
        _compareAll(x.tl, x.inp, x.ok, x.a, x.o, false, true);
        if (x.price > 0) console2.log("  collateral prices scaled by (WAD)", x.price);
        else console2.log("  real prices, debtToCover", x.k.cover);
        _summary("B", h, sp.name, x.inp, x.ok, x.a, x.k, x.tl);
        failed = x.tl.matched == x.tl.compared ? 0 : 1;
        vm.revertToState(snap);
        vm.clearMockedCalls(); // revertToState does not undo mocks (test_case_tierB_mockLeakControl)
        _assertNoMocks(realPrices);
    }

    /// Every reserve's AaveOracle price, read through each source's latestAnswer().
    function _allPrices() internal view returns (uint256[] memory p) {
        IAaveOracleV4Full o = IAaveOracleV4Full(ISpokeV4(LiquidationFixture.spoke()).ORACLE());
        p = new uint256[](ISpokeV4(LiquidationFixture.spoke()).getReserveCount());
        for (uint256 r; r < p.length; ++r) {
            p[r] = o.getReservePrice(r);
        }
    }

    /// Owner fix item 6: after a scenario no mocked call is active: every reserve's price equals its pre-scenario
    /// value again.
    function _assertNoMocks(uint256[] memory before) internal view {
        uint256[] memory now_ = _allPrices();
        for (uint256 r; r < before.length; ++r) {
            assertEq(now_[r], before[r], "no mocked price remains after the scenario");
        }
    }

    /// Cover = the full debt minus 1 unit (LL L684-688: the repay of a full liquidation is drawn rayMulUp + premium
    /// fromRayUp).
    function _fullDebtMinusOne(Scn memory x) internal pure {
        LM.CoreParams memory p = x.inp.p;
        x.k.cover = LM.rayMulUp(p.drawnShares, p.drawnIndex) + LM.fromRayUp(p.premiumDebtRay) - 1;
        x.inp.p.debtToCover = x.k.cover;
    }

    /// The first factor f = 0.995^i (i = 1 .. 1379, down to ~1e-3) at which the library takes the collateral-dust
    /// branch; 0 if none. Mocks are cleared after the scan.
    function _findCollDustFactor(Call memory real) internal returns (uint256 f) {
        Call memory k = Call(real.coll, real.debt, real.user, type(uint256).max, false, address(1));
        uint256 g = 1e18;
        uint256 i = 1;
        for (; i < 1380 && f == 0; ++i) {
            g = g * 995 / 1000;
            if (this.probeCollDust(k, g)) f = g;
        }
        vm.clearMockedCalls();
        console2.log("  collDust scan: factors tried", i - 1, "first hit (WAD, 0 = none)", f);
    }

    /// One scan step, as an external self-call so its memory is freed on return (in one frame the scan ran into
    /// MemoryOOG at the 2^30 test gas limit).
    function probeCollDust(Call memory k, uint256 g) external returns (bool) {
        _mockFactor(k, g);
        Inputs memory inp = _inputs(k);
        (bool ok, LM.Amounts memory a) = _lib(inp.p);
        return ok && _contains(_path(inp.p, a), "collDust");
    }

    function _contains(string memory s, string memory w) internal pure returns (bool) {
        bytes memory a = bytes(s);
        bytes memory b = bytes(w);
        for (uint256 i; i + b.length <= a.length; ++i) {
            bool m = true;
            for (uint256 j; j < b.length && m; ++j) {
                m = a[i + j] == b[j];
            }
            if (m) return true;
        }
        return false;
    }

    /// Cover = half the debt to target (debt units, rounded up then halved).
    function _halfCover(Scn memory x) internal pure {
        LM.CoreParams memory p = x.inp.p;
        uint256 toT = LM.debtToTargetHealthFactor(
            p.totalDebtValueRay,
            10 ** p.debtAssetDecimals,
            p.debtAssetPrice,
            p.collateralFactor,
            LM.liquidationBonus(
                p.healthFactorForMaxBonus, p.liquidationBonusFactor, p.healthFactor, p.maxLiquidationBonus
            ),
            p.healthFactor,
            p.targetHealthFactor
        );
        x.k.cover = LM.fromRayUp(toT) / 2;
        x.inp.p.debtToCover = x.k.cover;
    }

    /// A fresh liquidator with exactly the debt asset it needs calls liquidationCall(receiveShares false).
    function _liquidateFresh(Scn memory x) internal {
        address spoke = LiquidationFixture.spoke();
        uint256 need = x.ok ? x.a.repay : (x.k.cover == type(uint256).max ? 0 : x.k.cover);
        deal(x.inp.debtToken, x.k.liquidator, need);
        vm.prank(x.k.liquidator);
        IERC20(x.inp.debtToken).approve(spoke, type(uint256).max);
        x.collBefore = IERC20(x.inp.collToken).balanceOf(x.k.liquidator);
        x.debtBefore = IERC20(x.inp.debtToken).balanceOf(x.k.liquidator);
        vm.recordLogs();
        vm.prank(x.k.liquidator);
        try ISpokeV4(spoke).liquidationCall(x.k.coll, x.k.debt, x.k.user, x.k.cover, false) {
            x.o = _observeLogs(vm.getRecordedLogs(), x.k, x.inp);
            x.o.collToLiquidator = IERC20(x.inp.collToken).balanceOf(x.k.liquidator) - x.collBefore;
            x.o.debtFromLiquidator = x.debtBefore - IERC20(x.inp.debtToken).balanceOf(x.k.liquidator);
        } catch (bytes memory err) {
            x.o.reverted = true;
            x.o.revertSelector = err.length >= 4 ? bytes4(err) : bytes4(0);
        }
    }

    /// Scale every collateral price of the user by one factor f (WAD) so the library HF reaches `targetHf` (the largest
    /// f with HF <= target; HF is linear in f), and mock each source's latestAnswer() (AaveOracle reads it, F21). A
    /// single source would not do: with several collaterals, one source at price 1 cannot bring HF down to a crash.
    function _mockPriceForHf(Call memory k, uint256 targetHf) internal returns (uint256 f) {
        vm.clearMockedCalls();
        (LM.CollateralValueIn[] memory cv, LM.DebtValueIn[] memory dv,) = _accountInputs(k.user, k.coll);
        uint256[] memory p0 = new uint256[](cv.length);
        for (uint256 r; r < cv.length; ++r) {
            p0[r] = cv[r].price;
        }
        uint256 lo = 0;
        uint256 hi = 1e18;
        while (lo < hi) {
            uint256 mid = (lo + hi + 1) / 2;
            _scale(cv, p0, mid);
            if (LM.accountData(cv, dv).healthFactor <= targetHf) lo = mid;
            else hi = mid - 1;
        }
        f = _mockFactor(k, lo);
    }

    /// Mock every collateral source of the user at its real price times f (WAD), floored at 1.
    function _mockFactor(Call memory k, uint256 f) internal returns (uint256) {
        vm.clearMockedCalls();
        IAaveOracleV4Full o = IAaveOracleV4Full(ISpokeV4(LiquidationFixture.spoke()).ORACLE());
        (LM.CollateralValueIn[] memory cv,,) = _accountInputs(k.user, k.coll);
        uint256[] memory p0 = new uint256[](cv.length);
        for (uint256 r; r < cv.length; ++r) {
            p0[r] = cv[r].price;
        }
        _scale(cv, p0, f);
        for (uint256 r; r < cv.length; ++r) {
            if (p0[r] == 0) continue;
            vm.mockCall(
                o.getReserveSource(r), abi.encodeWithSignature("latestAnswer()"), abi.encode(int256(cv[r].price))
            );
            assertEq(o.getReservePrice(r), cv[r].price, "mocked price reaches AaveOracle");
        }
        return f;
    }

    function _scale(LM.CollateralValueIn[] memory cv, uint256[] memory p0, uint256 f) internal pure {
        for (uint256 r; r < cv.length; ++r) {
            if (p0[r] > 0) cv[r].price = Math.max(1, p0[r] * f / 1e18);
        }
    }

    // ------------------------------------------------------------------------------------------------ capture

    /// Transact the real tx inside a snapshot to read the inner spoke.liquidationCall arguments and its msg.sender,
    /// then roll back to the pre-state.
    function _capture(bytes32 h) internal returns (Call memory k) {
        address spoke = LiquidationFixture.spoke();
        uint256 snap = vm.snapshotState();
        vm.startStateDiffRecording();
        vm.transact(h);
        Vm.AccountAccess[] memory acc = vm.stopAndReturnStateDiff();
        uint256 n;
        for (uint256 i; i < acc.length; ++i) {
            if (
                acc[i].account == spoke && acc[i].kind == VmSafe.AccountAccessKind.Call && acc[i].data.length >= 4
                    && bytes4(acc[i].data) == ISpokeV4.liquidationCall.selector && !acc[i].reverted
            ) {
                (k.coll, k.debt, k.user, k.cover, k.receiveShares) =
                    abi.decode(_tail(acc[i].data), (uint256, uint256, address, uint256, bool));
                k.liquidator = acc[i].accessor;
                ++n;
            }
        }
        assertEq(n, 1, "one liquidationCall in the tx");
        vm.revertToState(snap);
    }

    // ------------------------------------------------------------------------------------------------ inputs

    function _accountInputs(address user, uint256 coll)
        internal
        view
        returns (LM.CollateralValueIn[] memory cv, LM.DebtValueIn[] memory dv, uint256 collIdx)
    {
        uint256 n = ISpokeV4(LiquidationFixture.spoke()).getReserveCount();
        cv = new LM.CollateralValueIn[](n);
        dv = new LM.DebtValueIn[](n);
        collIdx = type(uint256).max;
        for (uint256 r; r < n; ++r) {
            (bool isColl, bool isBorrow) = ISpokeV4(LiquidationFixture.spoke()).getUserReserveStatus(r, user);
            if (isColl) cv[r] = _collateralValueIn(r, user);
            if (isBorrow) dv[r] = _debtValueIn(r, user);
            if (r == coll && isColl) collIdx = r;
        }
        require(collIdx != type(uint256).max, "collateral reserve not enabled for the user");
    }

    /// F2 inputs of one reserve: previewRemoveByShares(suppliedShares) by the library's SharesMath, price, decimals and
    /// the CF under the user's dynamic config key (SP L728-751).
    function _collateralValueIn(uint256 r, address user) internal view returns (LM.CollateralValueIn memory c) {
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        AaveV4.Reserve memory res = spoke.getReserve(r);
        AaveV4.UserPosition memory pos = spoke.getUserPosition(r, user);
        c.assets = LM.previewRemoveByShares(_totals(res), pos.suppliedShares);
        c.price = IAaveOracleV4Full(spoke.ORACLE()).getReservePrice(r);
        c.decimals = res.decimals;
        c.collateralFactor = spoke.getDynamicReserveConfig(r, pos.dynamicConfigKey).collateralFactor;
    }

    /// F3 inputs of one reserve: drawnShares * drawnIndex + premiumDebtRay (SP L754-766).
    function _debtValueIn(uint256 r, address user) internal view returns (LM.DebtValueIn memory d) {
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        AaveV4.Reserve memory res = spoke.getReserve(r);
        uint256 idx = IHubV4(res.hub).getAssetDrawnIndex(res.assetId);
        d.debtRay = uint256(spoke.getUserPosition(r, user).drawnShares) * idx + spoke.getUserPremiumDebtRay(r, user);
        d.price = IAaveOracleV4Full(spoke.ORACLE()).getReservePrice(r);
        d.decimals = res.decimals;
    }

    function _totals(AaveV4.Reserve memory res) internal view returns (LM.HubTotals memory) {
        return LM.HubTotals(IHubV4(res.hub).getAddedAssets(res.assetId), IHubV4(res.hub).getAddedShares(res.assetId));
    }

    function _inputs(Call memory k) internal view returns (Inputs memory inp) {
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        (LM.CollateralValueIn[] memory cv, LM.DebtValueIn[] memory dv,) = _accountInputs(k.user, k.coll);
        inp.lib = LM.accountData(cv, dv);
        inp.spoke = spoke.getUserAccountData(k.user);
        _collateralInputs(inp, k);
        _debtInputs(inp, k);
        AaveV4.LiquidationConfig memory cfg = spoke.getLiquidationConfig();
        inp.p.healthFactorForMaxBonus = cfg.healthFactorForMaxBonus;
        inp.p.liquidationBonusFactor = cfg.liquidationBonusFactor;
        inp.p.targetHealthFactor = cfg.targetHealthFactor;
        inp.p.totalDebtValueRay = inp.lib.totalDebtValueRay;
        inp.p.healthFactor = inp.lib.healthFactor;
        inp.p.debtToCover = k.cover;
        inp.spokeBonus = spoke.getLiquidationBonus(k.coll, k.user, inp.spoke.healthFactor);
    }

    function _collateralInputs(Inputs memory inp, Call memory k) internal view {
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        AaveV4.Reserve memory cr = spoke.getReserve(k.coll);
        AaveV4.UserPosition memory cpos = spoke.getUserPosition(k.coll, k.user);
        AaveV4.DynamicReserveConfig memory dyn = spoke.getDynamicReserveConfig(k.coll, cpos.dynamicConfigKey);
        inp.collToken = cr.underlying;
        inp.collHub = cr.hub;
        inp.collKey = cpos.dynamicConfigKey;
        inp.p.collateralHub = _totals(cr);
        inp.libSuppliedAssets = LM.previewRemoveByShares(inp.p.collateralHub, cpos.suppliedShares);
        inp.hubSuppliedAssets = IHubV4(cr.hub).previewRemoveByShares(cr.assetId, cpos.suppliedShares);
        inp.p.suppliedShares = cpos.suppliedShares;
        inp.p.collateralAssetDecimals = cr.decimals;
        inp.p.collateralAssetPrice = IAaveOracleV4Full(spoke.ORACLE()).getReservePrice(k.coll);
        inp.p.collateralFactor = dyn.collateralFactor;
        inp.p.maxLiquidationBonus = dyn.maxLiquidationBonus;
        inp.p.liquidationFee = dyn.liquidationFee;
    }

    function _debtInputs(Inputs memory inp, Call memory k) internal view {
        ISpokeV4 spoke = ISpokeV4(LiquidationFixture.spoke());
        AaveV4.Reserve memory dr = spoke.getReserve(k.debt);
        inp.debtToken = dr.underlying;
        inp.debtHub = dr.hub;
        inp.p.drawnShares = spoke.getUserPosition(k.debt, k.user).drawnShares;
        inp.p.premiumDebtRay = spoke.getUserPremiumDebtRay(k.debt, k.user);
        inp.p.drawnIndex = IHubV4(dr.hub).getAssetDrawnIndex(dr.assetId);
        inp.p.debtAssetDecimals = dr.decimals;
        inp.p.debtAssetPrice = IAaveOracleV4Full(spoke.ORACLE()).getReservePrice(k.debt);
    }

    function _lib(LM.CoreParams memory p) internal view returns (bool ok, LM.Amounts memory a) {
        try lmc.calculate(p) returns (LM.Amounts memory r) {
            return (true, r);
        } catch (bytes memory err) {
            require(bytes4(err) == LM.MustNotLeaveDust.selector, "library reverted with something else");
        }
    }

    // ------------------------------------------------------------------------------------------------ observe

    /// From the liquidation's logs: the LiquidationCall event, ReportDeficit, and the last collateral Transfer
    /// hub -> liquidator and debt Transfer liquidator -> hub before the event (LL order: collateral, then debt).
    function _observeLogs(Vm.Log[] memory logs, Call memory k, Inputs memory inp)
        internal
        view
        returns (Observed memory o)
    {
        address spoke = LiquidationFixture.spoke();
        uint256 collTx;
        uint256 debtTx;
        for (uint256 i; i < logs.length; ++i) {
            Vm.Log memory l = logs[i];
            if (l.topics.length == 3 && l.topics[0] == TRANSFER_TOPIC) {
                address from = address(uint160(uint256(l.topics[1])));
                address to = address(uint160(uint256(l.topics[2])));
                if (l.emitter == inp.collToken && from == inp.collHub && to == k.liquidator) {
                    collTx = abi.decode(l.data, (uint256));
                }
                if (l.emitter == inp.debtToken && from == k.liquidator && to == inp.debtHub) {
                    debtTx = abi.decode(l.data, (uint256));
                }
            }
            if (l.emitter != spoke) continue;
            if (l.topics[0] == AaveV4.REPORT_DEFICIT_TOPIC && address(uint160(uint256(l.topics[2]))) == k.user) {
                o.deficit = true;
            }
            if (l.topics[0] == AaveV4.LIQUIDATION_CALL_TOPIC && address(uint160(uint256(l.topics[3]))) == k.user) {
                _decodeLiquidationCall(o, l.data);
                o.collToLiquidator = collTx;
                o.debtFromLiquidator = debtTx;
                o.found = true;
            }
        }
    }

    struct EventData {
        address liquidator;
        bool receiveShares;
        uint256 debtAmountRestored;
        uint256 drawnSharesLiquidated;
        AaveV4.PremiumDelta premiumDelta;
        uint256 collateralAmountRemoved;
        uint256 collateralSharesLiquidated;
        uint256 collateralSharesToLiquidator;
    }

    /// ISpoke.LiquidationCall non-indexed fields (ISpoke.sol L261-273): all static, so the data is their ABI head.
    function _decodeLiquidationCall(Observed memory o, bytes memory data) internal pure {
        EventData memory e = abi.decode(data, (EventData));
        o.debtAmountRestored = e.debtAmountRestored;
        o.drawnSharesLiquidated = e.drawnSharesLiquidated;
        o.restoredPremiumRay = e.premiumDelta.restoredPremiumRay;
        o.collateralAmountRemoved = e.collateralAmountRemoved;
        o.collateralSharesLiquidated = e.collateralSharesLiquidated;
        o.collateralSharesToLiquidator = e.collateralSharesToLiquidator;
    }

    // ------------------------------------------------------------------------------------------------ compare

    function _eq(Tally memory tl, string memory field, uint256 lib, uint256 chain) internal pure {
        ++tl.compared;
        if (lib == chain) {
            ++tl.matched;
        } else {
            console2.log(string.concat("  MISMATCH ", field), lib, chain);
        }
    }

    function _compareAll(
        Tally memory tl,
        Inputs memory inp,
        bool ok,
        LM.Amounts memory a,
        Observed memory o,
        bool receiveShares,
        bool fresh
    ) internal pure {
        _eq(tl, "healthFactor", inp.lib.healthFactor, inp.spoke.healthFactor);
        _eq(tl, "totalCollateralValue", inp.lib.totalCollateralValue, inp.spoke.totalCollateralValue);
        _eq(tl, "totalDebtValueRay", inp.lib.totalDebtValueRay, inp.spoke.totalDebtValueRay);
        _eq(tl, "activeCollateralCount", inp.lib.activeCollateralCount, inp.spoke.activeCollateralCount);
        _eq(tl, "borrowCount", inp.lib.borrowCount, inp.spoke.borrowCount);
        _eq(tl, "previewRemoveByShares", inp.libSuppliedAssets, inp.hubSuppliedAssets);
        _eq(
            tl,
            "liquidationBonus",
            LM.liquidationBonus(
                inp.p.healthFactorForMaxBonus,
                inp.p.liquidationBonusFactor,
                inp.p.healthFactor,
                inp.p.maxLiquidationBonus
            ),
            inp.spokeBonus
        );
        // outcome: both revert MustNotLeaveDust, or both succeed
        _eq(
            tl,
            "reverts (1 = MustNotLeaveDust)",
            ok ? 0 : 1,
            o.reverted ? (o.revertSelector == LM.MustNotLeaveDust.selector ? 1 : 2) : 0
        );
        if (!ok || o.reverted) return;
        _eq(tl, "event found", 1, o.found ? 1 : 0);
        _eq(tl, "debtAmountRestored", a.repay, o.debtAmountRestored);
        _eq(tl, "drawnSharesLiquidated", a.drawnSharesToLiquidate, o.drawnSharesLiquidated);
        _eq(tl, "restoredPremiumRay", a.premiumDebtRayToLiquidate, o.restoredPremiumRay);
        _eq(tl, "collateralAmountRemoved", a.seized, o.collateralAmountRemoved);
        _eq(tl, "collateralSharesLiquidated", a.collateralSharesToLiquidate, o.collateralSharesLiquidated);
        _eq(tl, "collateralSharesToLiquidator", a.collateralSharesToLiquidator, o.collateralSharesToLiquidator);
        _eq(
            tl,
            "feeShares",
            a.collateralSharesToLiquidate - a.collateralSharesToLiquidator,
            o.collateralSharesLiquidated - o.collateralSharesToLiquidator
        );
        if (!receiveShares) {
            _eq(
                tl,
                fresh ? "liquidator collateral balance change" : "collateral Transfer hub->liquidator",
                a.toLiquidator,
                o.collToLiquidator
            );
        }
        _eq(
            tl,
            fresh ? "liquidator debt balance change" : "debt Transfer liquidator->hub",
            a.repay,
            o.debtFromLiquidator
        );
        bool libDeficit = LM.isDeficit(
            a.collateralSharesToLiquidate == inp.p.suppliedShares,
            a.drawnSharesToLiquidate == inp.p.drawnShares,
            inp.lib.activeCollateralCount,
            inp.lib.borrowCount
        );
        _eq(tl, "deficit (ReportDeficit)", libDeficit ? 1 : 0, o.deficit ? 1 : 0);
    }

    /// aave_reserves.csv (F01, block 65,965,204) CF, max bonus and fee of the collateral reserve, under the CSV's
    /// dynamic config key, against the chain at this block.
    function _compareCsv(Tally memory tl, uint256 coll) internal view {
        string[] memory lines = vm.split(vm.readFile(CSV), "\n");
        for (uint256 i = 1; i < lines.length; ++i) {
            string[] memory f = vm.split(lines[i], ",");
            if (f.length < 8 || vm.parseUint(f[1]) != coll) continue;
            AaveV4.DynamicReserveConfig memory d =
                ISpokeV4(LiquidationFixture.spoke()).getDynamicReserveConfig(coll, uint32(vm.parseUint(f[4])));
            _eq(tl, "csv collateralFactor", _bps(f[5]), d.collateralFactor);
            _eq(tl, "csv maxLiquidationBonus", 1e4 + _bps(f[6]), d.maxLiquidationBonus);
            _eq(tl, "csv liquidationFee", _bps(f[7]), d.liquidationFee);
            return;
        }
        revert("collateral reserve not in aave_reserves.csv");
    }

    /// "0.055" -> 550 (basis points); at most 4 decimals.
    function _bps(string memory s) internal pure returns (uint256) {
        bytes memory b = bytes(s);
        uint256 v;
        uint256 dec;
        bool dot;
        for (uint256 i; i < b.length; ++i) {
            if (b[i] == ".") {
                dot = true;
                continue;
            }
            v = v * 10 + (uint8(b[i]) - 48);
            if (dot) ++dec;
        }
        require(dec <= 4, "more than 4 decimals");
        return v * 10 ** (4 - dec);
    }

    // ------------------------------------------------------------------------------------------------ report

    /// One greppable line per case and scenario: tier, case, scenario, HF, path, fields matched / compared.
    function _summary(
        string memory tier,
        bytes32 h,
        string memory scenario,
        Inputs memory inp,
        bool ok,
        LM.Amounts memory a,
        Call memory k,
        Tally memory tl
    ) internal pure {
        console2.log(
            string.concat(
                "PARITY tier=",
                tier,
                " case=",
                _short(h),
                " scenario=",
                scenario,
                " hf=",
                vm.toString(inp.lib.healthFactor),
                " path=",
                ok ? _path(inp.p, a) : "MustNotLeaveDust",
                ok
                    && LM.isDeficit(
                        a.collateralSharesToLiquidate == inp.p.suppliedShares,
                        a.drawnSharesToLiquidate == inp.p.drawnShares,
                        inp.lib.activeCollateralCount,
                        inp.lib.borrowCount
                    )
                    ? "+deficit"
                    : "",
                " receiveShares=",
                k.receiveShares ? "true" : "false",
                " matched=",
                vm.toString(tl.matched),
                "/",
                vm.toString(tl.compared)
            )
        );
        console2.log("  inputs: coll", k.coll, "debt", k.debt);
        console2.log("  suppliedShares", inp.p.suppliedShares, "drawnShares", inp.p.drawnShares);
        console2.log("  premiumDebtRay", inp.p.premiumDebtRay, "drawnIndex", inp.p.drawnIndex);
        console2.log("  collPrice", inp.p.collateralAssetPrice, "debtPrice", inp.p.debtAssetPrice);
        console2.log("  collHub added assets/shares", inp.p.collateralHub.addedAssets, inp.p.collateralHub.addedShares);
        console2.log("  cf/maxBonus/fee", inp.p.collateralFactor, inp.p.maxLiquidationBonus, inp.p.liquidationFee);
        console2.log("  cover", inp.p.debtToCover, "totalDebtValueRay", inp.p.totalDebtValueRay);
        console2.log("  out: repay", a.repay, "seized", a.seized);
        console2.log("       sharesLiq", a.collateralSharesToLiquidate, "toLiquidator", a.toLiquidator);
    }

    struct DebtPath {
        uint256 dr;
        uint256 pr;
        bool cover;
        bool debtDust;
    }

    /// Which branch the library took (classification only; it re-derives the branch conditions from the inputs with
    /// the library's helpers, mirroring LL L735-791 and L612-681).
    function _path(LM.CoreParams memory p, LM.Amounts memory a) internal pure returns (string memory s) {
        DebtPath memory d = _debtPath(p, a.liquidationBonus);
        uint256 s0 = LM.previewAddByAssets(
            p.collateralHub,
            Math.mulDiv(
                d.dr * p.drawnIndex + d.pr,
                p.debtAssetPrice * 10 ** p.collateralAssetDecimals * a.liquidationBonus,
                10 ** p.debtAssetDecimals * p.collateralAssetPrice * 1e4 * LM.RAY
            )
        );
        bool cap = s0 > p.suppliedShares;
        bool collDust = !cap && s0 < p.suppliedShares && d.dr < p.drawnShares
            && LM.toValue(
                    LM.previewRemoveByShares(p.collateralHub, p.suppliedShares - s0),
                    p.collateralAssetDecimals,
                    p.collateralAssetPrice
                ) < LM.DUST_LIQUIDATION_THRESHOLD;
        s = d.cover ? "cover" : "";
        if (d.debtDust) s = string.concat(s, bytes(s).length > 0 ? "+" : "", "debtDust");
        if (cap) s = string.concat(s, bytes(s).length > 0 ? "+" : "", "cap");
        if (collDust) s = string.concat(s, bytes(s).length > 0 ? "+" : "", "collDust");
        if (bytes(s).length == 0) s = "target";
    }

    function _debtPath(LM.CoreParams memory p, uint256 bonus) internal pure returns (DebtPath memory d) {
        uint256 toT = LM.debtToTargetHealthFactor(
            p.totalDebtValueRay,
            10 ** p.debtAssetDecimals,
            p.debtAssetPrice,
            p.collateralFactor,
            bonus,
            p.healthFactor,
            p.targetHealthFactor
        );
        d.pr = Math.min(LM.roundRayUp(toT), p.premiumDebtRay);
        if (p.debtToCover < LM.fromRayUp(d.pr)) {
            d.pr = LM.toRay(p.debtToCover);
            d.cover = true;
        }
        if (d.pr == p.premiumDebtRay && d.pr < toT) {
            uint256 toTarget = LM.divUp(toT - d.pr, p.drawnIndex);
            uint256 toCover = Math.mulDiv(p.debtToCover - LM.fromRayUp(d.pr), LM.RAY, p.drawnIndex);
            d.dr = Math.min(Math.min(toTarget, toCover), p.drawnShares);
            if (toCover < toTarget && toCover < p.drawnShares) d.cover = true;
        }
        uint256 rem = (p.drawnShares - d.dr) * p.drawnIndex + p.premiumDebtRay - d.pr;
        d.debtDust = d.dr < p.drawnShares
            && LM.toValue(rem, p.debtAssetDecimals, p.debtAssetPrice) < LM.toRay(LM.DUST_LIQUIDATION_THRESHOLD);
        if (d.debtDust) {
            d.dr = p.drawnShares;
            d.pr = p.premiumDebtRay;
        }
    }

    function _short(bytes32 h) internal pure returns (string memory) {
        return LibString10.prefix(vm.toString(h));
    }
}

library LibString10 {
    /// "0x" + the first 8 hex digits.
    function prefix(string memory s) internal pure returns (string memory out) {
        bytes memory b = bytes(s);
        bytes memory o = new bytes(10);
        for (uint256 i; i < 10; ++i) {
            o[i] = b[i];
        }
        out = string(o);
    }
}
