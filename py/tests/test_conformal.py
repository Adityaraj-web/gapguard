import pytest

from gapguard.model import conformal as C


@pytest.mark.parametrize("n,a,exp", [
    (9, 0.05, (1, 9, True)), (9, 0.01, (1, 9, True)),
    (19, 0.05, (1, 19, True)), (19, 0.01, (1, 19, True)),
    (99, 0.05, (2, 98, False)), (99, 0.01, (1, 99, True)),
    (39, 0.05, (1, 39, False)), (38, 0.05, (1, 38, True)),
    (199, 0.01, (1, 199, False)), (198, 0.01, (1, 198, True)),
    (408, 0.05, (10, 399, False)), (408, 0.01, (2, 407, False)),
])
def test_indices(n, a, exp):
    assert C.indices(n, a) == exp


def test_min_n():
    assert C.min_n(0.05) == 39 and C.min_n(0.01) == 199


def test_quantiles_both_tails_sorted_and_ties():
    z = [float(v) for v in range(99, 0, -1)]          # 99..1 unsorted (descending)
    q_lo, q_hi, cl = C.quantiles(z, 0.05)
    assert (q_lo, q_hi, cl) == (2.0, 98.0, False)
    q_lo, q_hi, cl = C.quantiles(z, 0.01)
    assert (q_lo, q_hi, cl) == (1.0, 99.0, True)
    z9 = [0.5, -1.0, 2.0, 2.0, -3.0, 0.0, 1.0, -1.0, 4.0]
    assert C.quantiles(z9, 0.05) == (-3.0, 4.0, True)
    assert C.quantiles([1.0] * 50, 0.05) == (1.0, 1.0, False)
    z19 = list(range(19))
    assert C.quantiles(z19, 0.05)[:2] == (0, 18)


def test_empty_raises():
    with pytest.raises(ValueError):
        C.quantiles([], 0.05)
