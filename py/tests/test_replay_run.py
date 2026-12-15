"""F08 runs on a synthetic context: determinism (byte-identical reruns), seeded random order, grid and filters,
real-weekend path (B6, B7), summary shape."""
from __future__ import annotations

from dataclasses import replace

import pytest

from gapguard.replay import bands as BD
from gapguard.replay import inputs as IN
from gapguard.replay import run as RN
from gapguard.replay import synthetic as SY
from gapguard.replay.inputs import TICKERS


def ctx(real=()):
    ds = SY.dataset(n_closures=25, n_signal=6)
    seeds = {IN.PRIMARY: 1, IN.SENSITIVITY[0]: 2, IN.SENSITIVITY[1]: 3, "rw": 4}
    cl = ds.closures
    return RN.Context(ds, BD.build_loco(ds, cache=False), IN.load_reserves(), IN.gap_table(ds), list(cl.closure_id),
                      dict(zip(cl.closure_id, cl.type)), IN.latest_post_open(),
                      lambda n: SY.book(n, n=60, seed=seeds[n]), list(real))


def test_grid_is_one_at_a_time():
    g = RN.grid()
    names = [c.name for c in g]
    assert names[0] == "primary" and len(set(names)) == len(names) == 13
    prim = RN.PRIMARY.canonical()
    for c in g[1:-1]:
        diff = {k for k, v in c.canonical().items() if prim[k] != v} - {"name"}
        assert len(diff) == 1 or diff == {"order", "seeds"}, (c.name, diff)
    assert len(RN.grid()[8].seeds) == 200


def test_select_filters():
    assert [c.name for c in RN.select({})] == [c.name for c in RN.grid()]
    assert [c.name for c in RN.select({"positions": "all3"})] == ["primary", "pos-63186122", "pos-66210122"]
    assert [c.name for c in RN.select({"m": "1,2,4"})] == ["primary", "m-2", "m-4"]
    assert [c.name for c in RN.select({"depth": "qty"})] == ["primary", "depth-qty"]


def test_run_ids_stable_and_distinct():
    ids = {RN.run_id(c, "m") for c in RN.grid()}
    assert len(ids) == 13 and RN.run_id(RN.PRIMARY, "m") == RN.run_id(RN.RunConfig("primary"), "m")
    assert RN.run_id(RN.PRIMARY, "m") != RN.run_id(RN.PRIMARY, "n")


def test_determinism_byte_identical(tmp_path):
    cfgs = [RN.PRIMARY, replace(RN.PRIMARY, name="order-random", order="random", seeds=(0, 1, 2))]
    RN.run(cfgs, ctx(), out=tmp_path / "a")
    RN.run(cfgs, ctx(), out=tmp_path / "b")
    fa = sorted(p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*") if p.is_file())
    fb = sorted(p.relative_to(tmp_path / "b") for p in (tmp_path / "b").rglob("*") if p.is_file())
    assert fa == fb and len(fa) == 3
    for f in fa:
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()


def test_primary_rows_and_summary():
    c = ctx()
    df, notes = RN.execute(c, RN.PRIMARY)
    assert set(df.world) == {"sq", "gg"} and df.closure_id.nunique() == 25
    s = RN.summarize(df, RN.PRIMARY)
    assert s["n_closures"] == 25 and "m5" in s and "m6" in s
    sq, gg = df[df.world == "sq"], df[df.world == "gg"]
    assert list(sq.m1_usd.fillna(0)) == list(gg.m1_usd.fillna(0))   # M1 identical in both worlds
    assert (gg.free_money_max_excess.fillna(0) <= gg.bids.fillna(0)).all()
    assert sq.m1_usd.fillna(0).max() > 0                            # the crash closure liquidates


def test_random_seeds_only_status_quo():
    c = ctx()
    df, notes = RN.execute(c, replace(RN.PRIMARY, name="r", order="random", seeds=(0, 1)))
    assert set(df.world) == {"sq"} and set(df.seed) <= {0, 1}
    s = RN.summarize(df, RN.PRIMARY)
    assert "sq_by_seed" in s


def test_real_weekend_path_uses_own_inputs():
    c = "2026-12-11_2026-12-14"
    b = SY.book("rw", n=60, seed=4)
    rw = IN.RealWeekend(c, "rw", {t: int(b.prices[j] * 0.9) for j, t in enumerate(TICKERS)},
                        {t: b.prices[j] for j, t in enumerate(TICKERS)},
                        {t: (b.prices[j] // 2 if t == "NVDA" else None) for j, t in enumerate(TICKERS)})
    cx = ctx([rw])
    df, notes = RN.execute(cx, RN.grid()[-1])
    assert set(df.closure_id) == {c} and set(df.snapshot) == {"rw"}
    assert notes["price_mismatches"] == []
    assert df.dex_widened.iloc[0] == 1                               # NVDA's DEX price under lo widens its band
    assert df.cov_n.iloc[0] == 7


def test_cross_count_reaches_the_csv_and_summary():
    df, _ = RN.execute(ctx(), RN.PRIMARY)
    gg = df[df.world == "gg"]
    assert "crosses" in gg.columns and gg.crosses.fillna(0).sum() > 0      # the crash closure enlists lots
    s = RN.summarize(df, RN.PRIMARY)
    assert s["gg"]["cross"]["crosses"] == int(gg.crosses.fillna(0).sum())
