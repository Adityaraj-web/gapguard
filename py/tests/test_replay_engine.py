"""F08 engine on synthetic fixtures (no real positions): the hand-built 3-position, 1-token closure (spec §7),
status quo κ / stuck / post_open reset, Gapguard lots, settlement, bad debt, risk mode (forge mirrors), SPCX, M6."""
from __future__ import annotations

import math

import pytest

from gapguard.model.band import Band
from gapguard.replay import aavemath as AM
from gapguard.replay import bands as BD
from gapguard.replay import cross as X
from gapguard.replay import depth as DP
from gapguard.replay import engine as EN
from gapguard.replay.inputs import LIQ_CFG, TICKERS, Book, Market, TokenCfg

CFS = {"AAPL": 7800, "AMZN": 7300, "GOOGL": 7600, "META": 6500, "MSFT": 7900, "NVDA": 7000, "TSLA": 6500}
MK = Market(tuple(TokenCfg(t, CFS[t], 10_550, 1000) for t in TICKERS), LIQ_CFG, 10**8, 150 * 10**8, 5500)
P = 100 * 10**8
TOK = 10**8                                      # one token, raw


def amts(n_aapl: int) -> tuple[int, ...]:
    return (n_aapl * TOK, 0, 0, 0, 0, 0, 0)


def book(rows, prices=None, name="synthetic") -> Book:
    """rows: (key, n_aapl_tokens, debt_usdc, spcx_raw)."""
    return Book(name, "c", 1, tuple(r[0] for r in rows), tuple(amts(r[1]) for r in rows),
                tuple(r[2] * 10**6 for r in rows), tuple(r[3] for r in rows),
                prices or (P,) * 7, MK.usdc_px, MK.spcx_px)


def linear_curve(slope=0.99, cap=50_000.0, token="AAPL"):
    xs = [10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_000_000]
    return DP.Curve.from_grid(token, xs, [slope * min(x, cap) for x in xs])


def pools(price, curve_by=None):
    return {t: DP.make_pool((curve_by or {}).get(t, linear_curve(token=t)), price) for t in TICKERS}


def by_debt(keys, st):
    return sorted(keys, key=lambda k: (-st[k].debt, k))


ROWS = [("A", 1000, 70_000, 0), ("B", 100, 6_500, 0), ("C", 10, 500, 0)]
PR = (80 * 10**8,) * 7                             # g = −20 % on every token


def ci(prices_r=PR, m=1.0, post=None, resume=None, lo=None):
    return EN.ClosureInputs("c", (P,) * 7, prices_r, lo or (95 * 10**8,) * 7, resume or pools(prices_r[0]),
                            post or pools(prices_r[0]), m)


def full_seq(row, prices):
    p = EN.Pos(row[0], list(amts(row[1])), row[2] * 10**6, row[3])
    return p, EN.run_sequence(p, prices, MK, lambda j, a: True)


# ---------------------------------------------------------------- reopen state, M1
def test_reopen_eligibility_and_m1():
    b = book(ROWS)
    out = EN.replay_closure(b, MK, ci(), by_debt)
    assert out["n_eligible"] == 2                                  # C: HF 1.248 at $80
    m1 = sum(a.repay for r in ROWS[:2] for _, a in full_seq(r, PR)[1])
    assert out["worlds"]["sq"]["m1_usd"] == pytest.approx(m1 / 1e6)
    assert out["worlds"]["gg"]["m1_usd"] == out["worlds"]["sq"]["m1_usd"]


def test_hf_prefilter_matches_exact():
    b = book(ROWS + [("D", 100, 6_240, 0), ("E", 100, 6_241, 0)])   # D: HF exactly 1 at $80; E just below
    idx = EN.candidates(b, PR, MK)
    st = EN.eligible_state(b, PR, MK, list(range(len(b.keys))))
    assert set(st) <= {b.keys[i] for i in idx}
    assert "D" not in st and "E" in st


# ---------------------------------------------------------------- status quo: closed form
def test_status_quo_race_closed_form():
    """A deep pool at 0.99/USD up to $50k notional, flat after. Calls go in debt order; κ decides."""
    b = book(ROWS)
    out = EN.replay_closure(b, MK, ci(), by_debt, trace=True)
    tr = out["worlds"]["sq"]["trace"]["resume"]
    s_prev, exp_ok = 0.0, []
    for t in tr:
        v = t["qty"] * 80 / 1e8
        pr = math.floor((0.99 * min(s_prev + v, 50_000) - 0.99 * min(s_prev, 50_000)) * 1e6)
        assert t["s_prev"] == pytest.approx(s_prev) and t["proceeds"] == pr
        ok = pr * 1000 >= t["repay"] * 1005
        assert t["ok"] == ok
        if ok:
            s_prev += v
        exp_ok.append(ok)
    assert [t["key"] for t in tr][0] == "A"                        # largest debt first
    assert any(exp_ok)


def test_kappa_blocks_thin_pool_then_post_open_resolves():
    thin = {t: linear_curve(0.99, 1_000.0, t) for t in TICKERS}    # $1k of depth at resume
    b = book(ROWS[1:2])                                              # B alone
    out = EN.replay_closure(b, MK, ci(resume=pools(PR[0], thin)), by_debt)
    sq = out["worlds"]["sq"]
    assert sq["calls_resume"] == 0 and sq["m2a_usd"] == pytest.approx(sq["m1_usd"])   # stuck at resume
    assert sq["calls_post"] >= 1 and sq["m2b_usd"] == 0                               # fresh post_open curve


def test_post_open_resets_s_prev():
    b = book(ROWS[:2])
    shallow = {t: linear_curve(0.99, 60_000.0, t) for t in TICKERS}
    out = EN.replay_closure(b, MK, ci(resume=pools(PR[0], shallow), post=pools(PR[0], shallow)), by_debt, trace=True)
    post = out["worlds"]["sq"]["trace"]["post"]
    if post:
        assert post[0]["s_prev"] == 0.0


def test_m3_status_quo_is_seized_value_minus_repay():
    b = book(ROWS[1:2])
    out = EN.replay_closure(b, MK, ci(), by_debt)
    _, calls = full_seq(ROWS[1], PR)
    exp = sum(a.seized * 80 / 1e8 - a.repay / 1e6 for _, a in calls)
    fee = sum(a.protocol_fee * 80 / 1e8 for _, a in calls)
    sq = out["worlds"]["sq"]
    assert sq["m3_usd"] == pytest.approx(exp) and sq["fee_usd"] == pytest.approx(fee)
    assert sq["m2a_usd"] == 0 and sq["m4_usd"] == 0


# ---------------------------------------------------------------- Gapguard
def test_gapguard_deep_pool_sells_near_oracle():
    """Linear 0.999 pool, no cap: demand is unbounded up to 0.999·P, so the cross clears just under 0.999·P and the
    borrower pays ~0.1 % of the sold value, far below the bonus."""
    deep = {t: DP.Curve.from_grid(t, [10_000, 2_000_000], [9_990, 1_998_000]) for t in TICKERS}
    b = book(ROWS)
    out = EN.replay_closure(b, MK, ci(resume=pools(PR[0], deep), lo=(75 * 10**8,) * 7), by_debt, trace=True)
    gg, sq = out["worlds"]["gg"], out["worlds"]["sq"]
    c = gg["crosses"][0]
    assert c["sold"] == c["supply"]
    delta = X.tick_size(P)
    assert 0.999 * 80e8 - delta <= c["price"] <= 0.999 * 80e8         # the highest tick at or below 0.999·P
    assert gg["m3_usd"] == pytest.approx(gg["cross_sold_usd"] * (80e8 - c["price"]) / 80e8, rel=1e-6)
    assert gg["m3_usd"] < sq["m3_usd"]
    assert gg["m2a_usd"] == 0 and gg["m4_usd"] == 0
    assert gg["free_money_max_excess"] <= c["stats"]["n_bids"]


def test_gapguard_no_demand_returns_everything_to_post_open():
    dead = {t: DP.Curve.from_grid(t, [10_000, 20_000], [1.0, 1.0]) for t in TICKERS}   # no depth at resume
    b = book(ROWS[:2])
    deep = {t: DP.Curve.from_grid(t, [10_000, 2_000_000], [9_990, 1_998_000]) for t in TICKERS}
    out = EN.replay_closure(b, MK, ci(resume=pools(PR[0], dead), post=pools(PR[0], deep)), by_debt, trace=True)
    gg = out["worlds"]["gg"]
    assert all(c["mode"] == X.NO_DEMAND for c in gg["crosses"])
    assert gg["m2a_usd"] == pytest.approx(gg["m1_usd"])            # everything returned: still due
    assert gg["m2b_usd"] == 0                                       # fresh post_open curve resolves it
    assert gg["cross_sold_usd"] == 0


def test_band_floor_above_reopen_price_blocks_the_cross():
    """D-022: the floor comes from the freeze band. If the gap falls through it (floor 0.945·95 > 0.999·80), no pool
    bid reaches the floor, nothing sells, every lot returns."""
    deep = {t: DP.Curve.from_grid(t, [10_000, 2_000_000], [9_990, 1_998_000]) for t in TICKERS}
    out = EN.replay_closure(book(ROWS), MK, ci(resume=pools(PR[0], deep), lo=(95 * 10**8,) * 7), by_debt, trace=True)
    gg = out["worlds"]["gg"]
    c = gg["crosses"][0]
    assert c["floor"] > 0.999 * 80e8 and c["sold"] == 0 and c["mode"] == X.NO_DEMAND
    assert gg["m2a_usd"] == pytest.approx(gg["m1_usd"])
    assert gg["floor_blocked_crosses"] == len([x for x in gg["crosses"] if x["supply"]]) >= 1


def test_settlement_conservation():
    s = X.settle(repay=100, proceeds=130, seized=10, sold=10)
    assert (s.paid, s.unpaid, s.surplus, s.returned) == (100, 0, 30, 0)
    s = X.settle(repay=100, proceeds=60, seized=10, sold=7)
    assert (s.paid, s.unpaid, s.surplus, s.returned) == (60, 40, 0, 3)


def test_lot_cap():
    rows = [(f"k{i:03d}", 100, 6_500, 0) for i in range(70)]
    st = {r[0]: EN.Pos(r[0], list(amts(r[1])), r[2] * 10**6, 0) for r in rows}
    lots, hits = EN.enlist(st, sorted(st), PR, MK, max_lots=64)
    assert len(lots[0]) == 64 and hits == 6
    assert [k for k, _ in lots[0]] == sorted(st)[:64]               # position_key order


def test_bad_debt_sweep_and_spcx_unmodelled():
    st = {"x": EN.Pos("x", [0] * 7, 5 * 10**6, 0), "y": EN.Pos("y", [0] * 7, 7 * 10**6, 10**8),
          "z": EN.Pos("z", list(amts(1)), 1 * 10**6, 0)}
    assert EN.spcx_unmodelled(st, PR, MK) == 0                      # y: 1 SPCX ($150 · 0.55) covers $7: HF > 1
    st["y"].debt = 500 * 10**6
    assert EN.spcx_unmodelled(st, PR, MK) == 500 * 10**6
    assert EN.sweep_bad(st) == 5 * 10**6 and st["x"].debt == 0 and st["y"].debt == 500 * 10**6


def test_spcx_counts_in_hf_never_seized():
    p = EN.Pos("s", list(amts(100)), 6_500 * 10**6, 10 * 10**8)    # + 10 SPCX
    h_with = EN.hf(p, PR, MK)
    h_without = EN.hf(EN.Pos("s", list(amts(100)), 6_500 * 10**6, 0), PR, MK)
    assert h_with > h_without
    calls = EN.run_sequence(p, PR, MK, lambda j, a: True)
    assert all(j == 0 for j, _ in calls) and p.spcx == 10 * 10**8


def test_random_order_is_a_permutation_and_seeded():
    from gapguard.replay import run as RN
    keys = [f"k{i}" for i in range(20)]
    a = RN.order_random(3, 7)(keys, {})
    assert sorted(a) == sorted(keys) and a == RN.order_random(3, 7)(keys, {}) and a != RN.order_random(4, 7)(keys, {})


# ---------------------------------------------------------------- risk mode: forge mirrors (GapguardOracle.t.sol, GapguardMarket.risk.t.sol)
PT, LO, HI, FB = 40_588_400_000, 37_448_630_613, 42_446_902_477, 34_928_941_043


def test_frozenMinOfPriceAndLo():
    assert BD.quote(PT, LO, HI, FB, PT) == (LO, BD.NORMAL)
    assert BD.quote(LO - 1, LO, HI, FB, PT) == (LO - 1, BD.NORMAL)


def test_frozenWithoutBandIsZeroAndPaused():
    assert BD.quote(PT, None, None, None, None) == (0, BD.PAUSED)


def test_staleUsesFallbackLoWhenBelowLo():
    assert BD.quote(PT, LO, HI, FB, PT, fresh=False) == (FB, BD.PAUSED)


def test_staleUsesLoWhenFallbackLoAbove():
    assert BD.quote(PT, 33_488_926_891, 44_080_121_233, 34_928_941_043, PT, 1, fresh=False) == (33_488_926_891, BD.PAUSED)


def test_staleStillCappedByPrice():
    assert BD.quote(FB - 1, LO, HI, FB, PT, fresh=False) == (FB - 1, BD.PAUSED)


def test_riskStressMode_and_pausedBeatsStress():
    assert BD.quote(PT, LO, HI, FB, PT, mode=1)[1] == BD.STRESS
    assert BD.quote(PT, LO, HI, FB, PT, mode=1, fresh=False)[1] == BD.PAUSED


def test_riskWidthThreshold():
    lo = 36_000_000_000
    hi = lo + PT * 2000 // 10_000
    assert BD.quote(PT, lo, hi, FB, PT)[1] == BD.NORMAL
    assert BD.quote(PT, lo, hi + 1, FB, PT)[1] == BD.STRESS


def test_stress_multiplier_and_paused_cf():
    assert BD.risk_cf(6500, BD.STRESS) == 5200 and BD.risk_cf(6500, BD.NORMAL) == 6500 and BD.risk_cf(6500, BD.PAUSED) == 0
    assert BD.risk_cf(6500, BD.STRESS, 5000) == 3250


def _band(lo, hi, fb):
    return Band(lo=lo, hi=hi, lo_ret=0, hi_ret=0, kind="fallback", reason="use_signal_false", dex="none",
                min_width_clamped=False, fallbackLo=fb)


def test_m5_capacity_borrow_at_min_price_lo():
    """test_frozen_freshBand_borrowAtMinPriceLo, in 8-decimal units: capacity = amount · min(P, lo) · CF − debt."""
    b = book([("a", 10, 0, 0), ("b", 10, 300, 0)])
    bands = {t: _band(90 * 10**8, 110 * 10**8, 80 * 10**8) for t in TICKERS}
    r = EN.m5(b, MK, PR, bands)
    sq = 2 * 10 * 100 * 0.78 - 300
    gg = 2 * 10 * 90 * 0.78 - 300
    assert r["cap_sq_usd"] == pytest.approx(sq) and r["cap_gg_usd"] == pytest.approx(gg)
    assert r["m5_usd"] == pytest.approx(sq - gg)
    assert r["cap_at_risk_usd"] == pytest.approx(2 * 10 * (100 - 80) * 0.78)     # $80 at resume
    st = EN.m5(b, MK, PR, bands, fresh=False)                                    # PAUSED: CF 0 for the 7 tokens
    assert st["cap_gg_usd"] == 0 and st["paused_tokens"] == 7


def test_m5_paused_other_asset_still_counts_spcx():
    b = book([("a", 0, 0, 10 * 10**8)])                              # SPCX only
    bands = {t: _band(90 * 10**8, 110 * 10**8, 80 * 10**8) for t in TICKERS}
    r = EN.m5(b, MK, PR, bands, fresh=False)
    assert r["cap_gg_usd"] == pytest.approx(10 * 150 * 0.55) == r["cap_sq_usd"]  # SPCX unchanged (Q10)
    assert EN.m5(b, MK, PR, bands, spcx_paused=True)["cap_gg_usd"] == 0


def test_capacity_matches_hf_boundary():
    """The capacity is exactly the largest borrow that keeps the port's HF >= 1."""
    p = EN.Pos("a", list(amts(7)), 123_456_789, 0)
    w = EN.weighted_sum(p.amt, PR, [t.cf for t in MK.tokens], 0, MK, MK.spcx_cf)
    cap = EN.capacity(w, p.debt, MK.usdc_px)
    assert EN.account(p.amt, p.debt + cap, 0, PR, MK).health_factor >= 10**18
    assert EN.account(p.amt, p.debt + cap + 1, 0, PR, MK).health_factor < 10**18


def test_coverage_counts_only_tokens_with_a_price():
    bands = {t: {(k, m): _band(90, 110, 80) for k in BD.CHECKPOINTS for m in ("normal", "stress")} for t in TICKERS}
    cov = EN.coverage(bands, (100, 100, 120, 100, 100, 100, 100), {"AAPL", "GOOGL"})
    assert cov["cov_n"] == 2 and cov["cov_freeze_normal"] == 1

