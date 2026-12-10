// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {Math} from "@openzeppelin/contracts/utils/math/Math.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";

/// CrossMath (plan §3.2–3.6, §8): floor, reserve, ticks, the clearing walk, fills and lot shares.
contract CrossMathTest is Test {
    uint256 constant K18 = 1e20; // 18-decimal collateral, 6-decimal USDC
    uint256 constant BONUS = 10_550; // TSLAc/AMZNc maxLiquidationBonus (F05 D2)
    // Lesson 2 (spec §6): anchor 400e8, tickBps 25 -> Δ = $1; lo chosen so the floor is exactly $365
    uint256 constant L2_LO = 38_624_338_624;
    uint256 constant L2_FLOOR = 36_500_000_000;
    uint256 constant D1 = 1e8;

    struct B {
        uint256 tick;
        uint256 budget;
    }

    // ------------------------------------------------------------------ helpers

    function _budgets(B[] memory bs) internal pure returns (uint256[] memory t) {
        t = new uint256[](CM.MAX_TICKS);
        for (uint256 i; i < bs.length; ++i) t[bs[i].tick] += bs[i].budget;
    }

    function _lesson2() internal pure returns (B[] memory bs) {
        bs = new B[](4);
        bs[0] = B(30, 118_500e6); // $395
        bs[1] = B(25, 156_000e6); // $390
        bs[2] = B(20, 192_500e6); // $385
        bs[3] = B(5, 111_000e6); // $370
    }

    function _clear(B[] memory bs, uint256 floor, uint256 delta, uint256 s, uint256 reserve)
        internal
        pure
        returns (CM.Result memory)
    {
        return CM.clearTicks(_budgets(bs), floor, delta, s, K18, reserve);
    }

    function _wrapFloor(uint256 lo, uint256 b) external pure returns (uint256) {
        return CM.floorPrice(lo, b);
    }

    function _wrapTick(uint256 f, uint256 d, uint256 p) external pure returns (uint256) {
        return CM.priceToTick(f, d, p);
    }

    function _wrapUnits(uint8 c, uint8 u) external pure returns (uint256) {
        return CM.unitFactor(c, u);
    }

    // ------------------------------------------------------------------ units, floor, reserve, ticks

    function test_floor_units() public {
        // ⌈lo · 9450 / 10000⌉ for maxBonus 10550 (5.5%)
        assertEq(CM.floorPrice(400e8, BONUS), 378e8);
        assertEq(CM.floorPrice(L2_LO, BONUS), L2_FLOOR);
        assertEq(CM.floorPrice(38_624_338_625, BONUS), 36_500_000_001); // rounds up (favours the borrower)
        assertEq(CM.floorPrice(37_448_630_613, BONUS), 35_388_955_930); // F03 TSLA vector lo: 35,388,955,929.285 -> up
        assertEq(CM.floorPrice(1e8, 10_000), 1e8);
        vm.expectRevert(abi.encodeWithSelector(CM.BadBonus.selector, 9_999));
        this._wrapFloor(1e8, 9_999);
        vm.expectRevert(abi.encodeWithSelector(CM.BadBonus.selector, 20_000));
        this._wrapFloor(1e8, 20_000);
    }

    function test_reserve() public pure {
        // P = $400: Aave's max-bonus price 400/1.055 = 379.146919... -> up
        assertEq(CM.reservePrice(L2_FLOOR, 400e8, BONUS), 37_914_691_944);
        // P low (crash below band.lo): the floor binds
        assertEq(CM.reservePrice(L2_FLOOR, 300e8, BONUS), L2_FLOOR);
        // minTick: ⌈(379.146919 − 365)/1⌉ = 15
        assertEq(CM.minTickFor(L2_FLOOR, D1, 37_914_691_944), 15);
        assertEq(CM.minTickFor(L2_FLOOR, D1, L2_FLOOR), 0);
        assertEq(CM.minTickFor(L2_FLOOR, D1, 2000e8), CM.MAX_TICKS);
    }

    function test_unitFactor() public {
        assertEq(CM.unitFactor(18, 6), 1e20);
        assertEq(CM.unitFactor(6, 6), 1e8);
        assertEq(CM.unitFactor(0, 6), 1e2);
        vm.expectRevert(abi.encodeWithSelector(CM.BadUnits.selector, uint8(0), uint8(9)));
        this._wrapUnits(0, 9);
    }

    function test_ticks_ladderAndClamp() public {
        assertEq(CM.tickSize(400e8, 25), D1);
        assertEq(CM.tickSize(40_588_400_000, 10), 40_588_400); // default tickBps 10: 0.1% of the anchor
        assertEq(CM.tickPrice(L2_FLOOR, D1, 20), 385e8);
        assertEq(CM.priceToTick(L2_FLOOR, D1, L2_FLOOR), 0);
        assertEq(CM.priceToTick(L2_FLOOR, D1, 395e8), 30);
        assertEq(CM.priceToTick(L2_FLOOR, D1, L2_FLOOR + 511 * D1), 511);
        assertEq(CM.priceToTick(L2_FLOOR, D1, 100_000e8), 511); // above the top: clamped
        vm.expectRevert(abi.encodeWithSelector(CM.BadTick.selector, 0));
        this._wrapTickSize(1, 10);
    }

    function _wrapTickSize(uint256 a, uint256 t) external pure returns (uint256) {
        return CM.tickSize(a, t);
    }

    function test_priceToTick_offTick_belowFloor() public {
        vm.expectRevert(abi.encodeWithSelector(CM.BelowFloor.selector, L2_FLOOR - 1, L2_FLOOR));
        this._wrapTick(L2_FLOOR, D1, L2_FLOOR - 1);
        vm.expectRevert(abi.encodeWithSelector(CM.OffTick.selector, 385e8 + 1));
        this._wrapTick(L2_FLOOR, D1, 385e8 + 1);
    }

    // ------------------------------------------------------------------ clearing

    function test_lesson2_example() public pure {
        B[] memory bs = _lesson2();
        CM.Result memory r = _clear(bs, L2_FLOOR, D1, 1000e18, L2_FLOOR);
        assertEq(r.mode, CM.MODE_PRO_RATA);
        assertEq(r.price, 385e8);
        assertEq(r.proTick, 20);
        assertEq(r.fullFrom, 21);
        assertEq(r.aAbove, 274_500e6);
        assertEq(r.qAbove, 712_987_012_987_012_987_012);
        assertEq(r.qTick, 287_012_987_012_987_012_988);
        // R_t = ⌈Q_t·p*/k⌉: Q_t is 1 wei above the exact 287.0129870… (Q_above rounds down), so R_t is 1 unit above
        // 110,500 USDC and the refund is 81,999.999999 USDC (the spec's "82,000" in exact arithmetic)
        assertEq(r.rTick, 110_500_000_001);
        assertEq(r.bTick, 192_500e6);
        assertEq(r.sold, 1000e18);
        assertEq(r.raised, 385_000_000_001);

        (uint256 q, uint256 spent, uint256 refund) = CM.fill(r, 30, 118_500e6, K18);
        assertEq(q, 307_792_207_792_207_792_207);
        assertEq(spent, 118_500e6);
        assertEq(refund, 0);
        (q, spent, refund) = CM.fill(r, 25, 156_000e6, K18);
        assertEq(q, 405_194_805_194_805_194_805);
        assertEq(spent, 156_000e6);
        (q, spent, refund) = CM.fill(r, 20, 192_500e6, K18);
        assertEq(q, 287_012_987_012_987_012_988);
        assertEq(spent, 110_500_000_001);
        assertEq(refund, 81_999_999_999);
        (q, spent, refund) = CM.fill(r, 5, 111_000e6, K18);
        assertEq(q, 0);
        assertEq(spent, 0);
        assertEq(refund, 111_000e6);

        // lots 600 + 400: prefix floors, exact totals
        (uint256 s0, uint256 p0, uint256 r0) = CM.lotShare(0, 600e18, 1000e18, r.sold, r.raised);
        (uint256 s1, uint256 p1, uint256 r1) = CM.lotShare(600e18, 1000e18, 1000e18, r.sold, r.raised);
        assertEq(s0, 600e18);
        assertEq(p0, 231_000_000_000); // ⌊600e18 · 385,000,000,001 / 1e21⌋
        assertEq(r0, 0);
        assertEq(s1, 400e18);
        assertEq(p1, 154_000_000_001);
        assertEq(r1, 0);
    }

    function test_lesson2_reserveBelowMarginUnchanged() public pure {
        // P = $400 -> reserve 379.15: the $370 bid is below the reserve, the clearing is unchanged
        CM.Result memory r = _clear(_lesson2(), L2_FLOOR, D1, 1000e18, 37_914_691_944);
        assertEq(r.mode, CM.MODE_PRO_RATA);
        assertEq(r.price, 385e8);
        assertEq(r.sold, 1000e18);
    }

    function test_betweenTickPrice_case1() public pure {
        // one bid at $395 for 390,050 USDC, one at $370 for 10,000. S = 1,000 units.
        B[] memory bs = new B[](2);
        bs[0] = B(30, 390_050e6);
        bs[1] = B(5, 10_000e6);
        CM.Result memory r = _clear(bs, L2_FLOOR, D1, 1000e18, L2_FLOOR);
        assertEq(r.mode, CM.MODE_BETWEEN);
        assertEq(r.price, 39_005_000_000); // ⌈390,050e6 · 1e20 / 1e21⌉ = $390.05, between ticks 25 and 26
        assertEq(r.fullFrom, 6);
        assertEq(r.sold, 1000e18);
        assertEq(r.raised, 390_050e6);
        (uint256 q,,) = CM.fill(r, 30, 390_050e6, K18);
        assertEq(q, 1000e18);
        (, uint256 spent, uint256 refund) = CM.fill(r, 5, 10_000e6, K18);
        assertEq(spent, 0);
        assertEq(refund, 10_000e6);
        // the spec's tick-only rule would pick $390 (tick 25: B/p = 1,000.128 >= S) and fill all of the $395 bid,
        // selling more than the supply:
        assertGt(Math.mulDiv(390_050e6, K18, 390e8), 1000e18);
    }

    function test_exactFill() public pure {
        B[] memory bs = new B[](1);
        bs[0] = B(30, 100_000e6);
        CM.Result memory r = _clear(bs, L2_FLOOR, D1, 270e18, L2_FLOOR);
        assertEq(r.mode, CM.MODE_EXACT);
        assertEq(r.price, 37_037_037_038); // ⌈1e31 / 2.7e20⌉, between the floor and $395
        assertEq(r.fullFrom, 0);
        assertEq(r.sold, 269_999_999_992_980_000_000); // ⌊1e31 / 37,037,037,038⌋ <= S
        assertLe(r.sold, 270e18);
        assertEq(r.raised, 100_000e6);
    }

    function test_undersubscribed_floor() public pure {
        B[] memory bs = new B[](2);
        bs[0] = B(30, 100_000e6);
        bs[1] = B(0, 10_000e6);
        CM.Result memory r = _clear(bs, L2_FLOOR, D1, 1000e18, L2_FLOOR);
        assertEq(r.mode, CM.MODE_UNDER);
        assertEq(r.price, L2_FLOOR);
        assertEq(r.sold, Math.mulDiv(110_000e6, K18, L2_FLOOR));
        assertEq(r.raised, 110_000e6);
        (uint256 q, uint256 spent,) = CM.fill(r, 0, 10_000e6, K18);
        assertEq(spent, 10_000e6);
        assertEq(q, Math.mulDiv(10_000e6, K18, L2_FLOOR));
        (uint256 s0,, uint256 r0) = CM.lotShare(0, 1000e18, 1000e18, r.sold, r.raised);
        assertEq(s0, r.sold);
        assertEq(r0, 1000e18 - r.sold);
    }

    function test_undersubscribed_reserveBinds() public pure {
        // reserve 379.15: the $370 bid is refunded, p* = reserve (off-tick), the $395 bid fills at the reserve
        B[] memory bs = new B[](2);
        bs[0] = B(30, 100_000e6);
        bs[1] = B(5, 10_000e6);
        uint256 reserve = 37_914_691_944;
        CM.Result memory r = _clear(bs, L2_FLOOR, D1, 1000e18, reserve);
        assertEq(r.mode, CM.MODE_UNDER);
        assertEq(r.price, reserve);
        assertEq(r.fullFrom, 15);
        assertEq(r.raised, 100_000e6);
        (,, uint256 refund) = CM.fill(r, 5, 10_000e6, K18);
        assertEq(refund, 10_000e6);
    }

    function test_noBids_noSupply_reserveAboveTop() public pure {
        B[] memory none = new B[](0);
        CM.Result memory r = _clear(none, L2_FLOOR, D1, 1000e18, L2_FLOOR);
        assertEq(r.mode, CM.MODE_NO_DEMAND);
        assertEq(r.sold, 0);
        assertEq(r.raised, 0);

        r = _clear(_lesson2(), L2_FLOOR, D1, 0, L2_FLOOR);
        assertEq(r.mode, CM.MODE_NO_SUPPLY);
        (uint256 q, uint256 spent, uint256 refund) = CM.fill(r, 30, 118_500e6, K18);
        assertEq(q + spent, 0);
        assertEq(refund, 118_500e6);

        r = _clear(_lesson2(), L2_FLOOR, D1, 1000e18, 2000e8); // reserve above the top tick ($876)
        assertEq(r.mode, CM.MODE_NO_DEMAND);
        (,, refund) = CM.fill(r, 30, 118_500e6, K18);
        assertEq(refund, 118_500e6);
    }

    function test_tieAtMargin_proRataManyBids() public pure {
        // 7 bids on the clearing tick with unequal budgets; S = 90 units; above: 10,000 USDC at $395
        uint256[7] memory bud = [uint256(3_333_333_333), 7_777_777_777, 1_000_001, 12_345_678_901, 999_999, 5e9, 42];
        B[] memory bs = new B[](8);
        bs[0] = B(30, 10_000e6);
        uint256 bt;
        for (uint256 i; i < 7; ++i) {
            bs[i + 1] = B(20, bud[i]);
            bt += bud[i];
        }
        CM.Result memory r = _clear(bs, L2_FLOOR, D1, 90e18, L2_FLOOR);
        assertEq(r.mode, CM.MODE_PRO_RATA);
        assertEq(r.price, 385e8);
        assertEq(r.bTick, bt);
        uint256 sq;
        uint256 ss;
        for (uint256 i; i < 7; ++i) {
            (uint256 q, uint256 spent, uint256 refund) = CM.fill(r, 20, bud[i], K18);
            assertEq(spent + refund, bud[i]);
            assertGe(spent * K18, q * r.price); // pays at least p*
            assertLe(spent * K18, q * r.price + r.price + 2 * K18); // A3 bound
            sq += q;
            ss += spent;
        }
        assertLe(sq, r.qTick);
        assertGe(ss, r.rTick);
        assertLe(r.qTick - sq, 7);
        assertLe(ss - r.rTick, 7);
    }

    function test_lotShare_prefixExact() public pure {
        uint256[5] memory seized = [uint256(1), 3e18 + 7, 999_999_999_999_999_999, 5, 123_456_789_012_345_678_901];
        uint256 s;
        for (uint256 i; i < 5; ++i) s += seized[i];
        uint256 sold = s / 3 + 11;
        uint256 raised = 7_654_321_987;
        uint256 cum;
        uint256 ts;
        uint256 tp;
        uint256 tr;
        for (uint256 i; i < 5; ++i) {
            (uint256 a, uint256 b, uint256 c) = CM.lotShare(cum, cum + seized[i], s, sold, raised);
            cum += seized[i];
            assertEq(a + c, seized[i]);
            ts += a;
            tp += b;
            tr += c;
        }
        assertEq(ts, sold);
        assertEq(tp, raised);
        assertEq(tr, s - sold);
    }

    // ------------------------------------------------------------------ fuzz

    struct F {
        uint256 floor;
        uint256 delta;
        uint256 s;
        uint256 reserve;
        uint256 n;
    }

    function _limit(F memory f, uint256 tick) internal pure returns (uint256) {
        return CM.tickPrice(f.floor, f.delta, tick);
    }

    function _demandAtOrAbove(B[] memory bs, F memory f, uint256 p) internal pure returns (uint256 a) {
        for (uint256 i; i < bs.length; ++i) {
            if (_limit(f, bs[i].tick) >= p) a += bs[i].budget;
        }
    }

    function testFuzz_clear_properties(uint256 seed, uint256 floorRaw, uint256 deltaRaw, uint256 sRaw, uint256 resRaw, uint8 nRaw)
        public
        pure
    {
        F memory f;
        f.floor = bound(floorRaw, 1e6, 1e13); // $0.01 .. $100k
        f.delta = bound(deltaRaw, 1, f.floor / 100 + 1);
        f.s = bound(sRaw, 0, 1e25);
        f.reserve = bound(resRaw, f.floor, f.floor + 600 * f.delta); // may exceed the top tick
        f.n = bound(nRaw, 0, 24);
        B[] memory bs = new B[](f.n);
        for (uint256 i; i < f.n; ++i) {
            uint256 h = uint256(keccak256(abi.encode(seed, i)));
            // clustered ticks make margin ties likely
            uint256 tick = (h % 4 == 0) ? (h >> 8) % 512 : 100 + (h >> 8) % 8;
            bs[i] = B(tick, bound(h >> 64, 1, 1e13));
        }
        CM.Result memory r = _clear(bs, f.floor, f.delta, f.s, f.reserve);
        _checkResult(bs, f, r);
    }

    function _checkResult(B[] memory bs, F memory f, CM.Result memory r) internal pure {
        bool filling = r.mode >= CM.MODE_PRO_RATA && r.mode <= CM.MODE_UNDER;
        assertLe(r.sold, r.supply);
        if (filling) assertGe(r.price, f.reserve);
        uint256 sq;
        uint256 ss;
        for (uint256 i; i < bs.length; ++i) {
            uint256 lim = _limit(f, bs[i].tick);
            (uint256 q, uint256 spent, uint256 refund) = CM.fill(r, bs[i].tick, bs[i].budget, K18);
            assertEq(spent + refund, bs[i].budget);
            if (spent > 0) {
                assertTrue(filling);
                assertGe(lim, r.price); // never above the limit price
                assertGe(spent * K18, q * r.price); // pays at least p* per unit
                assertLe(spent * K18, q * lim + r.price + 2 * K18); // A3 overpay bound
            }
            if (filling && lim > r.price) assertEq(spent, bs[i].budget); // above the price: full fill
            if (lim < r.price || !filling) assertEq(spent, 0);
            sq += q;
            ss += spent;
        }
        assertLe(sq, r.sold);
        assertGe(ss, r.raised);
        assertLe(r.sold - sq, bs.length); // collateral dust < 1 unit per bid
        assertLe(ss - r.raised, bs.length); // USDC dust < 1 unit per bid
        if (r.mode == CM.MODE_PRO_RATA || r.mode == CM.MODE_BETWEEN || r.mode == CM.MODE_EXACT) {
            // maximality: no higher price clears; feasibility: demand at p* covers S (up to the ceil)
            uint256 p1 = r.price + 1;
            assertLt(_demandAtOrAbove(bs, f, p1) * K18, f.s * p1);
            assertGe(_demandAtOrAbove(bs, f, r.price) * K18, f.s * (r.price - 1));
        }
        if (r.mode == CM.MODE_UNDER) {
            assertEq(r.price, f.reserve);
            assertLt(_demandAtOrAbove(bs, f, f.reserve) * K18, f.s * f.reserve);
        }
        if (r.mode == CM.MODE_NO_DEMAND) assertEq(_demandAtOrAbove(bs, f, f.reserve), 0);
    }

    function testFuzz_lotShare_sums(uint256 seed, uint8 nRaw, uint256 soldRaw, uint256 raisedRaw) public pure {
        uint256 n = bound(nRaw, 1, 64);
        uint256[] memory seized = new uint256[](n);
        uint256 s;
        for (uint256 i; i < n; ++i) {
            seized[i] = bound(uint256(keccak256(abi.encode(seed, i))), 1, 1e24);
            s += seized[i];
        }
        uint256 sold = bound(soldRaw, 0, s);
        uint256 raised = bound(raisedRaw, 0, 1e15);
        uint256 cum;
        uint256 ts;
        uint256 tp;
        for (uint256 j; j < n; ++j) {
            uint256 i = (j * 7 + seed % n) % n; // any order: settle lot i (prefix over index order)
            uint256 cp;
            for (uint256 x; x < i; ++x) cp += seized[x];
            (uint256 a, uint256 b, uint256 c) = CM.lotShare(cp, cp + seized[i], s, sold, raised);
            assertEq(a + c, seized[i]);
            if (sold > 0) assertGe(b + 1, Math.mulDiv(a, raised, sold)); // proceeds >= exact share − 1
            ts += a;
            tp += b;
            cum += seized[i];
        }
        // the order above may repeat or skip indexes when gcd(7, n) > 1: recompute in index order for the totals
        ts = 0;
        tp = 0;
        cum = 0;
        for (uint256 i; i < n; ++i) {
            (uint256 a, uint256 b,) = CM.lotShare(cum, cum + seized[i], s, sold, raised);
            cum += seized[i];
            ts += a;
            tp += b;
        }
        assertEq(ts, sold);
        assertEq(tp, sold == 0 ? 0 : raised);
    }

    function _wrapReserve(uint256 fl, uint256 p, uint256 bonus) external pure returns (uint256) {
        return CM.reservePrice(fl, p, bonus);
    }

    function test_reserve_badBonus() public {
        vm.expectRevert(abi.encodeWithSelector(CM.BadBonus.selector, 9_999));
        this._wrapReserve(1e8, 1e8, 9_999);
    }

    /// The marginal tick's own budget caps its quantity when the fractional parts of A·k/p and b·k/p carry:
    /// ⌊A·k/p⌋ + ⌊b·k/p⌋ < S although (A + b)·k = S·p. Here A = 1, b = 2 (USDC units) at p = $300, S = 1e10:
    /// Q_above = 3,333,333,333, Q_t = ⌊2e20/3e10⌋ = 6,666,666,666 (not S − Q_above = 6,666,666,667); 1 unit returns.
    function test_marginalTick_cappedByItsBudget() public pure {
        uint256[] memory book = new uint256[](CM.MAX_TICKS);
        book[1] = 1;
        book[0] = 2;
        CM.Result memory r = CM.clearTicks(book, 300e8, 1e8, 1e10, K18, 300e8);
        assertEq(r.mode, CM.MODE_PRO_RATA);
        assertEq(r.price, 300e8);
        assertEq(r.qAbove, 3_333_333_333);
        assertEq(r.qTick, 6_666_666_666);
        assertEq(r.sold, 9_999_999_999);
        assertEq(r.rTick, 2); // ⌈6,666,666,666 · 3e10 / 1e20⌉
        assertEq(r.raised, 3);
    }
}
