import pandas as pd
import pytest

from spike import thresholds as TH


@pytest.mark.parametrize("c,expect", [(0.79, 0.21), (0.70, 0.30), (0.65, 0.35)])
def test_d_bad_spec_values(c, expect):
    assert TH.d_bad(1.05, c, 0.05) == pytest.approx(expect, abs=1e-12)


def test_d_liq():
    assert TH.d_liq(1.05) == pytest.approx(1 - 1 / 1.05)
    assert TH.d_liq(1.0) == 0


def test_loss():
    # at exactly the bad-debt line, loss is 0; beyond it positive; d=1 -> loss 1
    H, c, b = 1.05, 0.70, 0.05
    assert TH.loss(TH.d_bad(H, c, b), H, c, b) == pytest.approx(0, abs=1e-12)
    assert TH.loss(0.0, H, c, b) == 0
    assert TH.loss(1.0, H, c, b) == pytest.approx(1.0)
    assert TH.loss(0.5, H, c, b) == pytest.approx(1 - 0.5 * 1.05 / (0.7 * 1.05))


@pytest.mark.parametrize("lltv,lif", [(0.625, 1.1268), (0.77, 1.0741)])
def test_lif(lltv, lif):
    assert round(TH.lif(lltv), 4) == lif


def test_stalled():
    assert TH.stalled(0.051, 0.055) is True
    assert TH.stalled(0.049, 0.055) is False
    assert TH.stalled(0.050, 0.055) is False   # equality is not stalled (strict >)


def test_exposure_table():
    g = pd.DataFrame({"ticker": ["X"] * 4, "g": [-0.30, -0.10, 0.0, 0.05]})
    t = TH.exposure(g, {"X": (0.70, 0.05)}, [1.05])
    r = t.iloc[0]
    assert r.share_liq == pytest.approx(2 / 4)       # d >= 0.0476
    assert r.share_bad == pytest.approx(1 / 4)       # d >= 0.30
    assert r.mean_loss_bad == pytest.approx(TH.loss(0.30, 1.05, 0.70, 0.05))


def test_basket():
    rows = [dict(ticker=t, closure_id="c1", g=-0.40) for t in "ABC"] + [dict(ticker=t, closure_id="c2", g=0.01) for t in "ABC"]
    worst = TH.basket(pd.DataFrame(rows), {t: (0.7, 0.05) for t in "ABC"}, H=1.05, tickers=list("ABC"))
    assert worst["closure_id"] == "c1"
    assert worst["loss"] == pytest.approx(TH.loss(0.40, 1.05, 0.7, 0.05))
