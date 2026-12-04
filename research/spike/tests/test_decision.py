from spike.decision import verdict


def V(**k):
    base = dict(A_i=False, A_ii=False, corr=0.8, n=40)
    base.update(k)
    return verdict(**base)["verdict"]


def test_inconclusive_first():
    assert V(n=29, corr=0.95, A_i=True) == "INCONCLUSIVE"


def test_go_reframe():
    assert V(A_i=True) == "GO"
    assert V(A_ii=True) == "GO"
    assert V() == "REFRAME"


def test_boundaries():
    assert V(corr=0.7) == "REFRAME"
    assert V(corr=0.6999) == "DISCUSS"
    assert V(corr=0.5) == "DISCUSS"
    assert V(corr=0.4999, A_i=True) == "RETHINK"
    assert V(n=30, corr=0.7) == "REFRAME"
