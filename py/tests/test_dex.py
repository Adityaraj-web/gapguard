import math

import pytest

from gapguard.data import dex as D

Q96 = 2 ** 96


def _sqrt(p_raw):
    return int(math.isqrt(int(p_raw * 10**36)) * Q96 // 10**18)


@pytest.mark.parametrize("ctoken_dec", [8, 18])
def test_sqrt_price_unequal_decimals_ctoken_is_token0(ctoken_dec):
    # $250 per c-token, USDC 6 decimals: raw token1/token0 = 250 * 1e6 / 10**dec
    sp = _sqrt(250 * 10**6 / 10**ctoken_dec)
    assert D.price_from_sqrt(sp, dec0=ctoken_dec, dec1=6, base_is_token0=True) == pytest.approx(250, rel=1e-9)


def test_sqrt_price_ctoken_is_token1():
    # USDC token0 (6), c-token token1 (8): raw token1/token0 = 1e8 / (250 * 1e6)
    sp = _sqrt(10**8 / (250 * 10**6))
    assert D.price_from_sqrt(sp, dec0=6, dec1=8, base_is_token0=False) == pytest.approx(250, rel=1e-9)


def test_price_from_reserves():
    assert D.price_from_reserves(r_base=4 * 10**8, r_quote=1000 * 10**6, dec_base=8, dec_quote=6) == pytest.approx(250)


def test_choose_venue_lowest_slippage_then_higher_out100():
    c = [dict(venue="a", slip_250k=0.02, out_100=99.0), dict(venue="b", slip_250k=0.01, out_100=98.0),
         dict(venue="c", slip_250k=0.01, out_100=99.5), dict(venue="d", slip_250k=None, out_100=99.9)]
    best, reason = D.choose_venue(c)
    assert best["venue"] == "c"
    assert "a=0.0200" in reason and "d=unquotable" in reason


def test_choose_venue_none():
    assert D.choose_venue([]) == (None, "no_direct_pool")
    assert D.choose_venue([dict(venue="x", slip_250k=None, out_100=None)])[0] is None


def test_r_dex():
    assert D.r_dex(102.0, 100.0) == pytest.approx(0.02)
    assert D.r_dex(None, 100.0) is None


def test_pool_json_roundtrip_keeps_v4_key_tuple():
    p = dict(venue="uniswap_v4_500_10", pool="0xab", kind="v4", key=("0x1", "0x2", 500, 10, "0x0"))
    q = D.pool_from_json(D.pool_to_json(p))
    assert q == p and isinstance(q["key"], tuple)
