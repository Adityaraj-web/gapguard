from gapguard.model import evaluate as E


def cp(cov_n=93, N=100, ws=0.9, wf=1.0, n_min=373):
    return {"covered": cov_n, "n": N, "width_signal": ws, "width_fallback": wf, "n_train_min": n_min}


def test_rule1_boundaries():
    assert E.rule1(cp())["use_signal"] is True                       # 93.0% and exactly 10% narrower pass
    assert E.rule1(cp(cov_n=92))["use_signal"] is False
    assert E.rule1(cp(cov_n=9299, N=10000))["use_signal"] is False   # 92.99%
    assert E.rule1(cp(ws=0.9000001))["use_signal"] is False
    r = E.rule1(cp(n_min=38))
    assert r["use_signal"] is False and r["reason"] == "n<39"
    assert E.rule1(cp(n_min=39))["use_signal"] is True


def test_rule4_strict_5pct():
    assert E.rule4(1.0, 0.95)["per_ticker"] is False                  # exactly 5%: fails
    assert E.rule4(1.0, 0.9499)["per_ticker"] is True
    assert E.rule4(1.0, 1.2)["per_ticker"] is False


def test_coverage_ok_integer():
    assert E.coverage_ok(93, 100) and not E.coverage_ok(92, 100) and E.coverage_ok(373, 401)   # 373/401 = 93.02%
    assert not E.coverage_ok(372, 401)
