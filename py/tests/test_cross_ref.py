"""F06 opening-cross reference (scripts/ref_cross.py): the Lesson 2 example and rational properties."""

from __future__ import annotations

import importlib.util
import random
import sys
from fractions import Fraction
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("ref_cross", Path(__file__).parents[1] / "scripts" / "ref_cross.py")
rc = importlib.util.module_from_spec(_SPEC)
sys.modules["ref_cross"] = rc
_SPEC.loader.exec_module(rc)

K18 = 10**20


def test_floor_and_reserve_units():
    assert rc.floor_price(400 * 10**8, 10_550) == 378 * 10**8
    assert rc.floor_price(38_624_338_624, 10_550) == 36_500_000_000
    assert rc.floor_price(38_624_338_625, 10_550) == 36_500_000_001
    assert rc.reserve_price(36_500_000_000, 400 * 10**8, 10_550) == 37_914_691_944
    assert rc.reserve_price(36_500_000_000, 300 * 10**8, 10_550) == 36_500_000_000


def test_lesson2_example():
    out = rc.lesson2()
    r = out["result"]
    assert r.mode == rc.PRO_RATA
    assert r.price == 385 * 10**8 and r.exact == 385 * 10**8
    assert r.sold == 1000 * 10**18
    assert r.raised == 385_000_000_001
    assert out["fills"] == [
        (307_792_207_792_207_792_207, 118_500 * 10**6, 0),
        (405_194_805_194_805_194_805, 156_000 * 10**6, 0),
        (287_012_987_012_987_012_988, 110_500_000_001, 81_999_999_999),
        (0, 0, 111_000 * 10**6),
    ]
    assert out["lots"] == [(600 * 10**18, 231_000_000_000, 0), (400 * 10**18, 154_000_000_001, 0)]
    # the spec's real-number figures: demand at 390 is 703.8 units, at 385 it is 1,212.99
    assert round(float(Fraction(274_500, 390)), 1) == 703.8
    assert round(float(Fraction(467_000, 385)), 2) == 1212.99


def test_between_tick_price():
    fl, d = 36_500_000_000, 10**8
    bids = [(rc.tick_price(fl, d, 30), 390_050 * 10**6), (rc.tick_price(fl, d, 5), 10_000 * 10**6)]
    r = rc.clear(bids, 1000 * 10**18, K18, fl)
    assert r.mode == rc.BETWEEN
    assert r.price == 39_005_000_000
    assert rc.fill(r, bids[1][0], bids[1][1], K18) == (0, 0, 10_000 * 10**6)


def test_undersubscribed_and_empty():
    fl = 36_500_000_000
    r = rc.clear([(395 * 10**8, 100_000 * 10**6)], 1000 * 10**18, K18, fl)
    assert (r.mode, r.price, r.raised) == (rc.UNDER, fl, 100_000 * 10**6)
    assert rc.clear([], 1000 * 10**18, K18, fl).mode == rc.NO_DEMAND
    assert rc.clear([(395 * 10**8, 1)], 0, K18, fl).mode == rc.NO_SUPPLY
    assert rc.clear([(370 * 10**8, 10**9)], 10**18, K18, 379 * 10**8).mode == rc.NO_DEMAND  # below the reserve


@pytest.mark.parametrize("seed", range(300))
def test_random_properties(seed):
    rnd = random.Random(seed)
    fl = rnd.randint(10**6, 10**12)
    d = rnd.randint(1, fl // 100 + 1)
    s = rnd.choice([0, rnd.randint(1, 10**24)])
    reserve = fl + rnd.randint(0, 600) * d - rnd.randint(0, d)
    reserve = max(reserve, fl)
    ticks = [rnd.choice([rnd.randrange(512), 100 + rnd.randrange(6)]) for _ in range(rnd.randint(0, 20))]
    bids = [(rc.tick_price(fl, d, t), rnd.randint(1, 10**13)) for t in ticks]
    r = rc.clear(bids, s, K18, reserve)
    filling = r.mode in (rc.PRO_RATA, rc.BETWEEN, rc.EXACT, rc.UNDER)
    assert r.sold <= s
    sq = ss = 0
    for lim, b in bids:
        q, spent, refund = rc.fill(r, lim, b, K18)
        assert spent + refund == b
        if spent:
            assert filling and lim >= r.price >= reserve
            assert spent * K18 >= q * r.price
            assert spent * K18 <= q * lim + r.price + 2 * K18
        if filling and lim > r.price:
            assert spent == b
        sq += q
        ss += spent
    assert sq <= r.sold and ss >= r.raised
    assert r.sold - sq <= len(bids) and ss - r.raised <= len(bids)
    if r.exact is not None:
        # sup property: demand at the exact price covers S, and no higher price does
        assert K18 * sum(b for lim, b in bids if lim >= r.exact and lim >= reserve) >= s * r.exact
        hi = r.exact + Fraction(1, 10**9)
        assert K18 * sum(b for lim, b in bids if lim >= hi) < s * hi
    if r.mode == rc.UNDER:
        assert K18 * sum(b for lim, b in bids if lim >= reserve) < s * reserve
    if s:
        cuts = sorted(rnd.randint(1, s) for _ in range(rnd.randint(0, 8)))
        seized = [b - a for a, b in zip([0, *cuts], [*cuts, s]) if b > a]
        shares = rc.lot_shares(seized, r.sold, r.raised)
        assert sum(x[0] for x in shares) == r.sold
        assert sum(x[1] for x in shares) == (r.raised if r.sold else 0)
        for (sold_l, proceeds, returned), x in zip(shares, seized):
            assert sold_l + returned == x and returned >= 0
            if r.sold:
                assert proceeds + 1 >= Fraction(sold_l * r.raised, r.sold)
