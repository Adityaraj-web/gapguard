// SPDX-License-Identifier: MIT
pragma solidity 0.8.39;

import {Test} from "forge-std/Test.sol";
import {CrossMath as CM} from "../../src/cross/CrossMath.sol";

/// Opening-cross vectors for F08 and the Python reference (docs/specs/F06-plan.md §5, §8 A4), written to
/// test/vectors/cross.json.
/// - GG_WRITE_VECTORS=1 forge test --match-contract CrossVectors: (re)write the file. Otherwise: rebuild in memory
///   and require byte equality with the file.
/// - Each case is what OpeningCross.clear() and the settlement compute for a book and a set of lots: expired → EXPIRED;
///   no lots → NO_SUPPLY; lots but the feed not reopened → NOT_REOPENED; else the reserve max(floor, P/maxBonus) and
///   the clearing walk. Fills per bid, shares per lot (prefix floors over cumulative seized amounts in lot order).
/// - Every value is a decimal string. py/tests/test_cross_ref.py recomputes every case with fractions.Fraction.
contract CrossVectorsTest is Test {
    string constant PATH = "test/vectors/cross.json";
    uint8 constant UDEC = 6;
    uint256 constant BONUS = 10_550;
    // TSLA band of the F03 vector used across F04/F05 tests
    uint256 constant ANCHOR = 40_588_400_000;
    uint256 constant LO = 37_448_630_613;

    struct Case {
        string id;
        string kind;
        uint8 cDec;
        uint256 lo;
        uint256 anchor;
        uint256 tickBps;
        uint256 maxBonus;
        uint256 oraclePrice;
        bool reopened;
        bool expired;
        bool staleAtClear;
        uint256[] lots;
        uint256[] ticks;
        uint256[] budgets;
    }

    struct Out {
        uint256 floor;
        uint256 delta;
        uint256 k;
        uint256 reserve;
        uint256 minTick;
        CM.Result r;
    }

    Case[] internal _cases;

    // ------------------------------------------------------------------ case builders

    function _arr(uint256 a) internal pure returns (uint256[] memory x) {
        x = new uint256[](1);
        x[0] = a;
    }

    function _arr(uint256 a, uint256 b) internal pure returns (uint256[] memory x) {
        x = new uint256[](2);
        x[0] = a;
        x[1] = b;
    }

    function _arr(uint256 a, uint256 b, uint256 c) internal pure returns (uint256[] memory x) {
        x = new uint256[](3);
        x[0] = a;
        x[1] = b;
        x[2] = c;
    }

    function _arr(uint256 a, uint256 b, uint256 c, uint256 d) internal pure returns (uint256[] memory x) {
        x = new uint256[](4);
        x[0] = a;
        x[1] = b;
        x[2] = c;
        x[3] = d;
    }

    function _none() internal pure returns (uint256[] memory) {
        return new uint256[](0);
    }

    /// A TSLA case at the oracle price `p` (8 decimals), default tickBps 10.
    function _add(string memory id, string memory kind, uint256 p, uint256[] memory lots, uint256[] memory ticks, uint256[] memory budgets)
        internal
    {
        _cases.push(Case(id, kind, 18, LO, ANCHOR, 10, BONUS, p, true, false, false, lots, ticks, budgets));
    }

    function _specs() internal {
        uint256 p90 = ANCHOR * 90 / 100; // reopened 10% lower: P/maxBonus below the floor, the floor binds
        uint256 p95 = ANCHOR * 95 / 100; // P/maxBonus above the floor: the reserve binds

        // Lesson 2 (spec §6): anchor 400, tickBps 25 -> Δ = $1, floor $365; lots 600 + 400
        _cases.push(
            Case(
                "lesson2",
                "lesson2",
                18,
                38_624_338_624,
                400e8,
                25,
                BONUS,
                380e8,
                true,
                false,
                false,
                _arr(600e18, 400e18),
                _arr(30, 25, 20, 5),
                _arr(118_500e6, 156_000e6, 192_500e6, 111_000e6)
            )
        );
        _cases.push(
            Case(
                "lesson2-reserve-379",
                "reserve-binds",
                18,
                38_624_338_624,
                400e8,
                25,
                BONUS,
                400e8,
                true,
                false,
                false,
                _arr(600e18, 400e18),
                _arr(30, 25, 20, 5),
                _arr(118_500e6, 156_000e6, 192_500e6, 111_000e6)
            )
        );

        _add("no-bids", "no-bids", p90, _arr(10e18, 5e18), _none(), _none());
        _add("no-supply", "no-supply", p90, _none(), _arr(10, 20), _arr(1_000e6, 2_000e6));
        _add("all-below-reserve", "all-below-reserve", p95, _arr(10e18), _arr(0, 1, 2), _arr(5_000e6, 5_000e6, 5_000e6));
        _add("oversubscribed-1", "oversubscribed", p90, _arr(10e18, 20e18), _arr(60, 40, 20), _arr(4_000e6, 8_000e6, 9_000e6));
        _add("oversubscribed-2", "oversubscribed", p90, _arr(1e18), _arr(300, 200, 100), _arr(500e6, 500e6, 500e6));
        _add("undersubscribed-1", "undersubscribed", p90, _arr(100e18), _arr(40, 10), _arr(2_000e6, 1_000e6));
        _add("undersubscribed-2", "undersubscribed", p90, _arr(30e18, 70e18, 5e18), _arr(80), _arr(10e6));
        _add("between-1", "between", p90, _arr(10e18), _arr(100, 5), _arr(3_800e6, 1_000e6));
        _add("between-2", "between", p90, _arr(10e18, 1e18), _arr(511, 0), _arr(4_500e6, 100e6));
        _add("exact-1", "exact", p90, _arr(10e18), _arr(100), _arr(3_700e6));
        _add("exact-2", "exact", p90, _arr(3e18, 4e18), _arr(50, 49), _arr(1_300e6, 1_300e6));
        _add("tie-margin-1bid", "tie", p90, _arr(10e18), _arr(60, 40), _arr(1_000e6, 9_000e6));
        _add("tie-margin-2bids", "tie", p90, _arr(10e18), _arr(60, 40, 40), _arr(1_000e6, 4_000e6, 5_000e6));
        {
            uint256[] memory t7 = new uint256[](8);
            uint256[] memory b7 = new uint256[](8);
            t7[0] = 90;
            b7[0] = 1_500e6;
            uint256[7] memory bs = [uint256(3_333_333_333), 777_777_777, 1_000_001, 2_345_678_901, 999_999, 1_500_000_000, 42];
            for (uint256 i; i < 7; ++i) {
                t7[i + 1] = 50;
                b7[i + 1] = bs[i];
            }
            _add("tie-margin-7bids", "tie", p90, _arr(20e18), t7, b7);
        }
        _add("one-tick", "one-tick", p90, _arr(10e18), _arr(33, 33, 33), _arr(1_000e6, 2_000e6, 3_000e6));
        _add("top-clamp", "top-clamp", p90, _arr(5e18), _arr(511, 511), _arr(2_000e6, 2_000e6));
        _add("one-lot", "one-lot", p90, _arr(7e18), _arr(45, 30), _arr(1_000e6, 2_000e6));
        {
            uint256[] memory l64 = new uint256[](64);
            for (uint256 i; i < 64; ++i) l64[i] = 1e18 + i * 37_123_456_789_012_345;
            _add("64-lots", "64-lots", p90, l64, _arr(70, 50, 30), _arr(10_000e6, 15_000e6, 10_000e6));
        }
        _add("multi-borrower", "multi-borrower", p90, _arr(12e18, 3e18, 8e18, 1e18), _arr(55, 35), _arr(3_000e6, 6_000e6));
        // a borrower with lots in two crosses (TSLA and AMZN) is two cases with the same lot order
        _add("multi-asset-borrower-tsla", "multi-asset-borrower", p90, _arr(5e18, 10e18), _arr(40), _arr(5_000e6));
        _cases.push(
            Case(
                "multi-asset-borrower-amzn",
                "multi-asset-borrower",
                18,
                25_590_000_000 * 92 / 100,
                25_590_000_000,
                10,
                BONUS,
                25_590_000_000 * 80 / 100,
                true,
                false,
                false,
                _arr(100e18, 40e18),
                _arr(30, 10),
                _arr(10_000e6, 20_000e6)
            )
        );
        _cases.push(
            Case("six-decimals", "six-decimals", 6, LO, ANCHOR, 10, BONUS, p90, true, false, false, _arr(10e6, 3e6), _arr(40, 20), _arr(2_000e6, 3_000e6))
        );
        _add("tiny-budgets-dust", "dust", p90, _arr(1e18 + 7, 3), _arr(70, 70, 70, 69), _arr(10e6 + 1, 10e6 + 3, 10e6 + 7, 10e6 + 11));
        Case memory st = Case("stale-band-at-clear", "stale-band", 18, LO, ANCHOR, 10, BONUS, p90, true, false, true, _arr(10e18, 20e18), _arr(60, 40, 20), _arr(4_000e6, 8_000e6, 9_000e6));
        _cases.push(st);
        _cases.push(Case("expired", "expired", 18, LO, ANCHOR, 10, BONUS, p90, true, true, false, _arr(10e18, 2e18), _arr(60, 40), _arr(4_000e6, 8_000e6)));
        _add("reserve-binds-above-floor", "reserve-binds", p95, _arr(10e18), _arr(40, 20, 10), _arr(2_000e6, 2_000e6, 2_000e6));
        _add("reserve-binds-undersubscribed", "reserve-binds", p95, _arr(50e18), _arr(40, 5), _arr(2_000e6, 2_000e6));
        _add("reserve-below-floor-crash", "reserve-below-floor", ANCHOR * 70 / 100, _arr(10e18), _arr(30, 0), _arr(1_000e6, 3_000e6));
        _add("reserve-above-top", "reserve-above-top", ANCHOR * 400 / 100, _arr(10e18), _arr(511), _arr(5_000e6));
        _cases.push(Case("feed-not-reopened-no-lots", "not-reopened-no-supply", 18, LO, ANCHOR, 10, BONUS, 0, false, false, false, _none(), _arr(40), _arr(1_000e6)));
        _cases.push(Case("feed-not-reopened-backdated", "not-reopened", 18, LO, ANCHOR, 10, BONUS, 0, false, false, false, _arr(10e18, 5e18), _arr(40, 20), _arr(4_000e6, 2_000e6)));

        // seeded random books (8 bids, 1-6 lots) across under-, exactly- and oversubscribed regimes
        for (uint256 s; s < 14; ++s) {
            uint256 nb = 1 + s % 8;
            uint256 nl = 1 + s % 6;
            uint256[] memory ts = new uint256[](nb);
            uint256[] memory bs = new uint256[](nb);
            uint256[] memory ls = new uint256[](nl);
            for (uint256 i; i < nb; ++i) {
                uint256 h = uint256(keccak256(abi.encode("cross", s, i)));
                ts[i] = h % 3 == 0 ? (h >> 8) % 512 : (h >> 8) % 90;
                bs[i] = 10e6 + (h >> 64) % (10 ** (3 + s % 4) * 1e6);
            }
            for (uint256 i; i < nl; ++i) {
                ls[i] = 1e15 + uint256(keccak256(abi.encode("lot", s, i))) % 20e18;
            }
            uint256 pp = ANCHOR * (85 + (s * 7) % 20) / 100;
            _add(string.concat("random-", vm.toString(s)), "random", pp, ls, ts, bs);
        }
    }

    // ------------------------------------------------------------------ solving (OpeningCross.clear semantics)

    function _solve(Case memory c) internal pure returns (Out memory o) {
        o.floor = CM.floorPrice(c.lo, c.maxBonus);
        o.delta = CM.tickSize(c.anchor, c.tickBps);
        o.k = CM.unitFactor(c.cDec, UDEC);
        uint256 s;
        for (uint256 i; i < c.lots.length; ++i) s += c.lots[i];
        if (c.expired) {
            o.r.mode = CM.MODE_EXPIRED;
            o.r.supply = s;
            o.r.fullFrom = CM.MAX_TICKS;
            o.r.proTick = CM.NONE;
            return o;
        }
        if (s == 0) {
            o.r = CM.finish(CM.startWalk(0, o.k, 0, 0));
            return o;
        }
        if (!c.reopened) {
            o.r.mode = CM.MODE_NOT_REOPENED;
            o.r.supply = s;
            o.r.fullFrom = CM.MAX_TICKS;
            o.r.proTick = CM.NONE;
            return o;
        }
        o.reserve = CM.reservePrice(o.floor, c.oraclePrice, c.maxBonus);
        o.minTick = CM.minTickFor(o.floor, o.delta, o.reserve);
        uint256[] memory book = new uint256[](CM.MAX_TICKS);
        for (uint256 i; i < c.ticks.length; ++i) book[c.ticks[i]] += c.budgets[i];
        o.r = CM.clearTicks(book, o.floor, o.delta, s, o.k, o.reserve);
    }

    // ------------------------------------------------------------------ JSON

    function _q(string memory k, string memory v) internal pure returns (string memory) {
        return string.concat('"', k, '": "', v, '"');
    }

    function _u(string memory k, uint256 v) internal pure returns (string memory) {
        return _q(k, vm.toString(v));
    }

    function _b(string memory k, bool v) internal pure returns (string memory) {
        return string.concat('"', k, '": ', v ? "true" : "false");
    }

    function _list(uint256[] memory xs) internal pure returns (string memory j) {
        j = "[";
        for (uint256 i; i < xs.length; ++i) j = string.concat(j, i == 0 ? "" : ", ", '"', vm.toString(xs[i]), '"');
        j = string.concat(j, "]");
    }

    function _inputs(Case memory c) internal pure returns (string memory) {
        return string.concat(
            '"inputs": {',
            _u("collateralDecimals", c.cDec),
            ", ",
            _u("usdcDecimals", UDEC),
            ", ",
            _u("lo", c.lo),
            ", ",
            _u("anchor", c.anchor),
            ", ",
            _u("tickBps", c.tickBps),
            ", ",
            _u("maxBonus", c.maxBonus),
            ", ",
            _u("oraclePrice", c.oraclePrice),
            ", ",
            string.concat(_b("reopened", c.reopened), ", ", _b("expired", c.expired), ", ", _b("staleBandAtClear", c.staleAtClear)),
            ", ",
            string.concat('"lots": ', _list(c.lots), ', "bidTicks": ', _list(c.ticks), ', "bidBudgets": ', _list(c.budgets)),
            "}"
        );
    }

    function _result(Out memory o) internal pure returns (string memory) {
        CM.Result memory r = o.r;
        return string.concat(
            string.concat(_u("floor", o.floor), ", ", _u("tickSize", o.delta), ", ", _u("k", o.k), ", "),
            string.concat(_u("reserve", o.reserve), ", ", _u("minTick", o.minTick), ", ", _u("mode", r.mode), ", "),
            string.concat(_u("price", r.price), ", ", _u("supply", r.supply), ", ", _u("sold", r.sold), ", "),
            string.concat(_u("raised", r.raised), ", ", _u("aAbove", r.aAbove), ", ", _u("qAbove", r.qAbove), ", "),
            string.concat(_u("qTick", r.qTick), ", ", _u("rTick", r.rTick), ", ", _u("bTick", r.bTick))
        );
    }

    function _bids(Case memory c, Out memory o) internal pure returns (string memory j, uint256 sq, uint256 ss) {
        j = '"bids": [';
        for (uint256 i; i < c.ticks.length; ++i) {
            (uint256 q, uint256 spent, uint256 refund) = CM.fill(o.r, c.ticks[i], c.budgets[i], o.k);
            sq += q;
            ss += spent;
            j = string.concat(
                j,
                i == 0 ? "{" : ", {",
                _u("limitPrice", CM.tickPrice(o.floor, o.delta, c.ticks[i])),
                ", ",
                _u("collateral", q),
                ", ",
                _u("spent", spent),
                ", ",
                _u("refund", refund),
                "}"
            );
        }
        j = string.concat(j, "]");
    }

    function _lotsJson(Case memory c, Out memory o) internal pure returns (string memory j) {
        j = '"lots": [';
        uint256 cum;
        for (uint256 i; i < c.lots.length; ++i) {
            (uint256 sold, uint256 proceeds, uint256 returned) =
                CM.lotShare(cum, cum + c.lots[i], o.r.supply, o.r.sold, o.r.raised);
            cum += c.lots[i];
            j = string.concat(
                j,
                i == 0 ? "{" : ", {",
                _u("sold", sold),
                ", ",
                _u("proceeds", proceeds),
                ", ",
                _u("returned", returned),
                "}"
            );
        }
        j = string.concat(j, "]");
    }

    function _caseJson(Case memory c) internal pure returns (string memory) {
        Out memory o = _solve(c);
        (string memory bj, uint256 sq, uint256 ss) = _bids(c, o);
        return string.concat(
            "{",
            _q("id", c.id),
            ", ",
            _q("kind", c.kind),
            ", ",
            _inputs(c),
            ', "expected": {',
            _result(o),
            ", ",
            bj,
            ", ",
            _lotsJson(c, o),
            ", ",
            _u("usdcDust", ss - o.r.raised),
            ", ",
            _u("collateralDust", o.r.sold - sq),
            "}}"
        );
    }

    function _build() internal returns (string memory j) {
        if (_cases.length == 0) _specs();
        j = string.concat(
            "{\n",
            _q("source", "contracts/test/cross/CrossVectors.t.sol (GG_WRITE_VECTORS=1 forge test --match-contract CrossVectors)"),
            ",\n",
            _q("library", "contracts/src/cross/CrossMath.sol (OpeningCross.clear and settlement semantics, docs/specs/F06-plan.md)"),
            ",\n",
            _q(
                "units",
                "prices 8 decimals (USD per whole token); USDC amounts in units of usdcDecimals; collateral in token units; k = 10^(collateralDecimals + 8 - usdcDecimals); bps for tickBps and maxBonus (above 10000)"
            ),
            ",\n",
            _q(
                "modes",
                "1 NO_SUPPLY, 2 NO_DEMAND, 3 PRO_RATA, 4 BETWEEN, 5 EXACT, 6 UNDER, 7 EXPIRED, 8 NOT_REOPENED"
            ),
            ",\n",
            _u("count", _cases.length),
            ',\n"cases": [\n'
        );
        for (uint256 i; i < _cases.length; ++i) {
            j = string.concat(j, _caseJson(_cases[i]), i + 1 < _cases.length ? ",\n" : "\n");
        }
        j = string.concat(j, "]\n}\n");
    }

    /// The mode a labelled case must produce (0: not fixed by the label).
    function _kindMode(string memory kind) internal pure returns (uint8) {
        bytes32 h = keccak256(bytes(kind));
        if (h == keccak256("no-bids") || h == keccak256("all-below-reserve") || h == keccak256("reserve-above-top")) {
            return CM.MODE_NO_DEMAND;
        }
        if (h == keccak256("no-supply") || h == keccak256("not-reopened-no-supply")) return CM.MODE_NO_SUPPLY;
        if (h == keccak256("oversubscribed") || h == keccak256("tie") || h == keccak256("lesson2")) return CM.MODE_PRO_RATA;
        if (h == keccak256("between")) return CM.MODE_BETWEEN;
        if (h == keccak256("exact")) return CM.MODE_EXACT;
        if (h == keccak256("undersubscribed") || h == keccak256("dust")) return CM.MODE_UNDER;
        if (h == keccak256("expired")) return CM.MODE_EXPIRED;
        if (h == keccak256("not-reopened")) return CM.MODE_NOT_REOPENED;
        return 0;
    }

    // ------------------------------------------------------------------ tests

    function test_vectors_matchFile() public {
        string memory j = _build();
        if (vm.envOr("GG_WRITE_VECTORS", false)) {
            vm.writeFile(PATH, j);
            return;
        }
        assertEq(vm.readFile(PATH), j, "cross.json is out of date: rerun with GG_WRITE_VECTORS=1");
    }

    /// >= 40 cases, every clearing mode present, and the per-case conservation and price checks.
    function test_coverage() public {
        _specs();
        assertGe(_cases.length, 40);
        bool[9] memory seen;
        for (uint256 i; i < _cases.length; ++i) {
            Case memory c = _cases[i];
            Out memory o = _solve(c);
            seen[o.r.mode] = true;
            uint8 want = _kindMode(c.kind);
            if (want != 0) assertEq(o.r.mode, want, c.id);
            assertLe(o.r.sold, o.r.supply);
            if (o.r.mode >= CM.MODE_PRO_RATA && o.r.mode <= CM.MODE_UNDER) {
                assertGe(o.r.price, o.reserve);
                assertGe(o.reserve, o.floor);
            }
            (, uint256 sq, uint256 ss) = _bids(c, o);
            assertLe(sq, o.r.sold);
            assertGe(ss, o.r.raised);
        }
        for (uint8 m = 1; m <= 8; ++m) assertTrue(seen[m], string.concat("mode not covered: ", vm.toString(m)));
    }
}
