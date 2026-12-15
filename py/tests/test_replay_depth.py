"""F08 plan §2.8–2.9: depth curves, pools, pool-arbitrage demand and the B1 bid rules."""
from __future__ import annotations

import math
import random

import pytest

from gapguard.replay import cross as X
from gapguard.replay import depth as D

SIZES = [10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_000_000]


def concave_curve(rnd: random.Random, token="T") -> D.Curve:
    """A random concave out(X): marginal price falls from ~1 and may hit 0 (liquidity exhausted)."""
    slopes = sorted((rnd.uniform(0, 1.0) for _ in SIZES), reverse=True)
    slopes[0] = rnd.uniform(0.995, 0.9999)
    slopes = sorted(slopes, reverse=True)
    outs, prev_x, y = [], 0.0, 0.0
    for x, s in zip(SIZES, slopes):
        y += s * (x - prev_x)
        outs.append(y)
        prev_x = x
    return D.Curve.from_grid(token, SIZES, outs, ref_price=100.0)


def test_interpolation_and_grid_points():
    c = D.Curve.from_grid("T", [10, 20], [9, 17])
    assert c.out(0) == 0 and c.out(10) == 9 and c.out(20) == 17
    assert c.out(5) == pytest.approx(4.5) and c.out(15) == pytest.approx(13)
    assert c.out(30) == pytest.approx(17 + 0.8 * 10)          # last slope extends


def test_extrapolation_never_negative_marginal():
    c = D.Curve.from_grid("T", [10, 20], [9, 8])                # last segment falls
    assert c.slope_last == 0
    assert c.out(1e9) == c.out(20) == 8
    for a, b in [(20, 21), (25, 1e6)]:
        assert c.out(b) - c.out(a) >= 0


def test_path_independence_of_sequential_sells():
    rnd = random.Random(3)
    c = concave_curve(rnd)
    pool = D.make_pool(c, 400 * 10**8)
    parts = [rnd.randint(1, 3 * 10**10) for _ in range(5)]
    s_prev, total = 0.0, 0.0
    for q in parts:
        v = pool.notional(q)
        total += pool.value(s_prev + v) - pool.value(s_prev)
        s_prev += v
    assert total == pytest.approx(pool.value(pool.notional(sum(parts))), rel=1e-12)


def test_pool_scalings():
    c = D.Curve.from_grid("T", SIZES, [x * 0.99 for x in SIZES], ref_price=200.0)
    usd = D.make_pool(c, 220 * 10**8)
    qty = D.make_pool(c, 220 * 10**8, "qty")
    q = 10 * 10**8                                             # 10 tokens
    assert usd.notional(q) == pytest.approx(2200.0)
    assert usd.value(usd.notional(q)) == pytest.approx(0.99 * 2200)
    assert qty.notional(q) == pytest.approx(2000.0)            # at the measured pool price
    assert qty.value(qty.notional(q)) == pytest.approx(0.99 * 2000 * 220 / 200)
    with pytest.raises(ValueError):
        D.make_pool(D.Curve.from_grid("T", SIZES, SIZES), 10**8, "qty")


def test_sup_notional_exact():
    c = D.Curve.from_grid("T", [100, 200], [99, 149])          # slopes 0.99, then 0.5; extension 0.5
    pool = D.make_pool(c, 10**8)                               # P = $1, so rho = p / 1e8
    # avg price 0.9 at x: 99 + 0.5(x−100) = 0.9x -> x = 122.5
    assert D.sup_notional(pool, 90_000_000) == pytest.approx(122.5)
    assert D.sup_notional(pool, 99_500_000) == 0.0             # above the first marginal: no demand
    assert D.sup_notional(pool, 40_000_000) == math.inf        # below the extension slope: unbounded
    assert D.sup_notional(pool, 99_000_000) == pytest.approx(100.0)


def _cross_params(p_res: int, lo: int, mb: int = 10_550):
    fl = X.floor_price(lo, mb)
    delta = X.tick_size(lo)
    res = X.reserve_price(fl, p_res, mb)
    return fl, delta, res, X.min_tick(fl, delta, res)


@pytest.mark.parametrize("seed", range(40))
def test_m1_cross_never_beats_the_pool(seed):
    """m = 1: raised <= out(sold · P) (+ one unit per bid of rounding); cross demand <= pool demand at every tick."""
    rnd = random.Random(seed)
    c = concave_curve(rnd)
    p_freeze = rnd.randint(50, 900) * 10**8
    p_res = int(p_freeze * rnd.uniform(0.8, 1.05))
    fl, delta, res, mt = _cross_params(p_res, int(p_freeze * 0.95))
    pool = D.make_pool(c, p_res)
    supply = rnd.randint(1, 10**4) * 10**8
    bids, st = D.build_bids(pool, fl, delta, mt, supply, 1.0)
    k = X.unit_factor(8, 6)
    for t in range(mt, X.MAX_TICKS):
        p = X.tick_price(fl, delta, t)
        a = sum(b for tt, b in bids.items() if tt >= t)
        q_pool = min(D.sup_notional(pool, p), pool.notional(supply))
        assert a <= math.floor(pool.value(q_pool) * 1e6) + D.MIN_BID     # upward remainder < 10 USDC
    r = X.clear_ticks(bids, fl, delta, supply, k, res)
    if r.sold:
        assert r.raised <= math.floor(pool.value(pool.notional(r.sold)) * 1e6) + len(bids) + D.MIN_BID * (st.upward > 0)


def test_b1_no_bid_below_reserve_and_total_preserved():
    rnd = random.Random(11)
    c = concave_curve(rnd)
    p = 300 * 10**8
    fl, delta, res, mt = _cross_params(p, int(p * 0.97))
    pool = D.make_pool(c, p)
    supply = 10**12
    R = D.demand_levels(pool, fl, delta, supply, 1.0)
    bids, st = D.build_bids(pool, fl, delta, mt, supply)
    assert all(t >= mt for t in bids)
    assert all(b >= D.MIN_BID for b in bids.values())
    assert st.total == R[mt]                                   # all demand at or above the reserve, nothing lost
    assert st.n_bids <= X.MAX_BIDS


def test_b1_merging_and_coarsening_synthetic():
    # many small increments: every tick gets 4 USDC except a few big ones
    class FakePool:
        pass
    inc_bids = {}
    # drive build_bids through a monkeypatched demand_levels
    levels = [0] * X.MAX_TICKS
    acc = 0
    for i in range(X.MAX_TICKS - 1, -1, -1):
        acc += 4 * D.USDC_UNIT if i % 50 else 100 * D.USDC_UNIT
        levels[i] = acc
    orig = D.demand_levels
    try:
        D.demand_levels = lambda *a, **k: levels
        bids, st = D.build_bids(None, 0, 1, 7, 1)
        assert sum(bids.values()) == levels[7]
        assert st.merges > 0 and all(b >= D.MIN_BID for b in bids.values())
        bids2, st2 = D.build_bids(None, 0, 1, 7, 1, max_bids=10)
        assert len(bids2) <= 10 and st2.coarsened >= 2 and sum(bids2.values()) == levels[7]
        # each group's budget sits at its lowest tick: no budget moved up beyond the original top of its group
        assert min(bids2) >= 7
        levels2 = [0] * X.MAX_TICKS
        levels2[5] = 3 * D.USDC_UNIT
        D.demand_levels = lambda *a, **k: levels2
        bids3, st3 = D.build_bids(None, 0, 1, 0, 1)
        assert bids3 == {} and st3.dropped_total == 3 * D.USDC_UNIT
    finally:
        D.demand_levels = orig
    assert inc_bids == {}


def test_ticks_below_reserve_counted():
    c = D.Curve.from_grid("T", SIZES, [9_990, 24_900, 49_000, 95_000, 200_000, 300_000, 350_000, 360_000])
    p = 100 * 10**8
    fl, delta = X.floor_price(90 * 10**8, 10_550), X.tick_size(100 * 10**8)
    pool = D.make_pool(c, p)
    _, st = D.build_bids(pool, fl, delta, 50, 10**12)
    assert st.ticks_below_reserve >= 1
