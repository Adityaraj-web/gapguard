"""F08 inputs: the HF ground-truth check (A2, B4), reserve list (SPCX = coll_other, A4), pins, prices, B7."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from gapguard.replay import engine as EN
from gapguard.replay import inputs as IN
from gapguard.replay import synthetic as SY
from gapguard.replay.inputs import TICKERS


def write_snapshot(d, name, book, mk, perturb=None):
    rows = []
    for i, k in enumerate(book.keys):
        acct = EN.account(book.amounts[i], book.debts[i], book.spcx[i], book.prices, mk)
        r = {"position_key": k}
        for j, t in enumerate(TICKERS):
            r[f"coll_{t}_raw"] = book.amounts[i][j]
            r[f"coll_{t}_usd"] = round(book.amounts[i][j] * book.prices[j] / 1e16, 6)
        r["coll_other_usd"] = round(book.spcx[i] * book.spcx_px / 1e16, 6)
        r["debt_usdc"] = book.debts[i] / 1e6
        r["debt_usd"] = round(book.debts[i] * book.usdc_px / 1e14, 6)
        r["hf"] = round(acct.health_factor / 1e18, 8) if book.debts[i] else None
        r["avg_cf"] = acct.weighted / (1e4 * acct.total_collateral_value) if acct.total_collateral_value else 0.0
        rows.append(r)
    df = pd.DataFrame(rows)
    if perturb:
        perturb(df)
    df.to_csv(d / f"{name}.csv", index=False)
    op = {f"{t}c": book.prices[j] / 1e8 for j, t in enumerate(TICKERS)}
    op.update({"USDC": book.usdc_px / 1e8, "SPCXc": book.spcx_px / 1e8})
    (d / f"{name}.json").write_text(json.dumps({"kind": "freeze", "closure_id": "c1", "block": 7, "oracle_prices": op}))


@pytest.fixture
def snap(tmp_path):
    b = SY.book(n=80, seed=5)
    mk = IN.market_for(b, IN.load_reserves())
    write_snapshot(tmp_path, "s_freeze_7", b, mk)
    return tmp_path, b, mk


def test_load_book_roundtrip(snap):
    d, b, mk = snap
    lb = IN.load_book("s_freeze_7", d)
    assert lb.amounts == b.amounts and lb.debts == b.debts and lb.prices == b.prices and lb.usdc_px == b.usdc_px
    # SPCX back-solved from USD at 6 decimals: within one raw unit per 1e-6 USD / price
    for x, y in zip(lb.spcx, b.spcx):
        assert abs(x - y) <= 1 + y * 1e-12 + 1e-6 / (b.spcx_px / 1e8) * 1e8


def test_hf_check_passes_on_consistent_snapshot(snap):
    d, b, mk = snap
    r = IN.hf_check(IN.load_book("s_freeze_7", d), mk)
    assert r["ok"] and r["n_debt"] == sum(1 for x in b.debts if x) and r["max_abs_diff"] < 1e-7


def test_hf_check_fails_when_a_field_moves(tmp_path):
    b = SY.book(n=80, seed=5)
    mk = IN.market_for(b, IN.load_reserves())

    def bump(df):
        i = df.index[df.debt_usdc > 0][0]
        df.loc[i, "coll_AAPL_raw"] = int(df.loc[i, "coll_AAPL_raw"]) + 10**8 * 50   # +50 AAPL not in the hf
    write_snapshot(tmp_path, "s_freeze_7", b, mk, bump)
    r = IN.hf_check(IN.load_book("s_freeze_7", tmp_path), mk)
    assert not r["ok"] and len(r["fails"]) == 1


def test_reserves_and_spcx_is_the_only_other_reserve(tmp_path):
    rs = IN.load_reserves()
    assert {t: rs[t].cf for t in TICKERS} == dict(zip(TICKERS, SY.CFS))
    assert rs["SPCX"].cf == 5500 and rs["SPCX"].max_bonus == 10_650 and rs["AAPL"].max_bonus == 10_550
    assert all(rs[t].fee == 1000 for t in TICKERS)
    src = pd.read_csv(IN.paths.SPIKE / "data" / "aave_reserves.csv")
    src = pd.concat([src, src.iloc[[0]].assign(symbol="NEWc")])
    p = tmp_path / "r.csv"
    src.to_csv(p, index=False)
    with pytest.raises(IN.PinError):
        IN.load_reserves(p)


def test_snapshot_code_sums_only_non_ticker_reserves_into_other():
    """research/spike/src/spike/snapshot.py: coll_other_usd = every reserve that is neither USDC nor a ticker."""
    src = (IN.paths.SPIKE / "src" / "spike" / "snapshot.py").read_text()
    assert 'if sym == "USDC":' in src and 'if sym.removesuffix("c") in config.TICKERS:' in src
    assert "other += usd" in src


def test_resume_prices_round_half_even_and_missing_g():
    p = (100_00000000, 50, 10, 10, 10, 10, 3)
    r = IN.resume_prices(p, {"AAPL": -0.1, "AMZN": 0.01, "TSLA": 0.5})
    assert r[0] == 90_00000000 and r[1] == 50 and r[6] == 4           # 50·1.01 = 50.5 → 50 (half even); 4.5 → 4
    assert r[2:6] == p[2:6]                                             # no g: keeps P


def test_manifest_pin_refuses(monkeypatch):
    class D:
        manifest_sha256 = "x"
    import gapguard.model.dataset as dsm
    monkeypatch.setattr(dsm, "load", lambda: D())
    with pytest.raises(IN.PinError):
        IN.load_dataset()


def test_freeze_snapshot_for_needs_exactly_one(tmp_path):
    for n in ("a_freeze_1", "b_freeze_2"):
        (tmp_path / f"{n}.json").write_text(json.dumps({"closure_id": "c1"}))
        (tmp_path / f"{n}.csv").write_text("x\n")
    with pytest.raises(IN.PinError):
        IN.freeze_snapshot_for("c1", tmp_path)
    with pytest.raises(IN.PinError):
        IN.freeze_snapshot_for("c2", tmp_path)
    (tmp_path / "b_freeze_2.json").write_text(json.dumps({"closure_id": "c2"}))
    assert IN.freeze_snapshot_for("c2", tmp_path) == "b_freeze_2"


def test_b7_missing_depth_reported():
    assert IN.check_real_depth(["1999-01-01_x"]) == ["1999-01-01_x:pre_resume", "1999-01-01_x:post_open"]
    with pytest.raises(IN.PinError):
        IN.point_curves("pre_resume", "1999-01-01_x")


def expected_latest_post_open() -> str:
    """From the committed data, by time and not by id order: the closure in closures.csv with the latest resume that
    has a post_open point in depth.csv. It must also be the closure of the last post_open block."""
    d = pd.read_csv(IN.paths.DATA / "depth.csv")
    d = d[d.point == "post_open"]
    cl = pd.read_csv(IN.paths.DATA / "closures.csv")
    assert set(d.closure_id) <= set(cl.closure_id)
    cl = cl[cl.closure_id.isin(d.closure_id)]
    c = cl.loc[pd.to_datetime(cl.resume_utc, utc=True).idxmax(), "closure_id"]
    assert c == d.loc[pd.to_datetime(d.block_ts, utc=True).idxmax(), "closure_id"]
    return c


def test_depth_curves_load():
    for name in ("latest_pre_resume", "median", "worst_250k"):
        cs = IN.summary_curves(name)
        assert set(cs) == set(TICKERS) and all(len(c.xs) == 9 for c in cs.values())
    c, po = IN.latest_post_open()
    assert c == expected_latest_post_open() and set(po) == set(TICKERS)
    assert c >= "2026-12-11_2026-12-14"      # F08's pinned latest: weekly data only ever moves it forward
    assert all(v.ref_price for v in IN.summary_curves("latest_pre_resume").values())


def test_joint_drops_are_f01s_six():
    assert IN.joint_drops() == ["2015-08-21_2015-08-24", "2020-02-21_2020-02-24", "2020-03-06_2020-03-09",
                                "2020-03-13_2020-03-16", "2024-08-02_2024-08-05", "2025-04-04_2025-04-07"]


def test_snapshot_before_spcx_listing(tmp_path):
    b = SY.book(n=20, seed=9)
    b = IN.Book(b.name, b.closure_id, b.block, b.keys, b.amounts, b.debts, (0,) * 20, b.prices, b.usdc_px, b.spcx_px)
    mk = IN.market_for(b, IN.load_reserves())
    write_snapshot(tmp_path, "early_freeze_1", b, mk)
    js = tmp_path / "early_freeze_1.json"
    m = json.loads(js.read_text())
    m["oracle_prices"]["SPCXc"] = None
    js.write_text(json.dumps(m))
    lb = IN.load_book("early_freeze_1", tmp_path)
    assert lb.spcx_px == 0 and not any(lb.spcx)
    df = pd.read_csv(tmp_path / "early_freeze_1.csv")
    df.loc[0, "coll_other_usd"] = 1.0
    df.to_csv(tmp_path / "early_freeze_1.csv", index=False)
    with pytest.raises(IN.PinError):
        IN.load_book("early_freeze_1", tmp_path)


def _disable(book, mk, i, js):
    """Snapshot hf/avg_cf for row i as if tokens js were supplied but not enabled."""
    amt = tuple(0 if j in js else a for j, a in enumerate(book.amounts[i]))
    a = EN.account(amt, book.debts[i], book.spcx[i], book.prices, mk)
    return round(a.health_factor / 1e18, 8), a.weighted / (1e4 * a.total_collateral_value)


def test_d1_infers_the_unique_disabled_token(tmp_path):
    b = SY.book(n=80, seed=5)
    mk = IN.market_for(b, IN.load_reserves())
    i = next(i for i in range(80) if b.debts[i] and sum(1 for a in b.amounts[i] if a) >= 3)
    j = max(range(7), key=lambda j: b.amounts[i][j] * b.prices[j])
    hf, acf = _disable(b, mk, i, {j})

    def edit(df):
        df.loc[i, "hf"], df.loc[i, "avg_cf"] = hf, acf
    write_snapshot(tmp_path, "s_freeze_7", b, mk, edit)
    lb = IN.load_book("s_freeze_7", tmp_path)
    assert not IN.hf_check(lb, mk)["ok"]
    off = IN.infer_off(lb, mk)
    assert [(o["position_key"], o["token"]) for o in off] == [(b.keys[i], TICKERS[j])]
    fixed = IN.load_book_enabled("s_freeze_7", tmp_path)
    assert fixed.amounts[i][j] == 0 and IN.hf_check(fixed, mk)["ok"]
    assert sum(map(sum, fixed.amounts)) == sum(map(sum, lb.amounts)) - lb.amounts[i][j]


def test_d1_stops_without_a_unique_match(tmp_path):
    b = SY.book(n=80, seed=5)
    mk = IN.market_for(b, IN.load_reserves())
    i = next(i for i in range(80) if b.debts[i])

    def edit(df):
        df.loc[i, "hf"] = float(df.loc[i, "hf"]) * 0.5 + 0.0123   # no subset reproduces this
    write_snapshot(tmp_path, "s_freeze_7", b, mk, edit)
    with pytest.raises(IN.PinError):
        IN.infer_off(IN.load_book("s_freeze_7", tmp_path), mk)
    with pytest.raises(IN.PinError):
        IN.load_book_enabled("s_freeze_7", tmp_path)
