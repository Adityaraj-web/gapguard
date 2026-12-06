"""Split-conformal, finite-sample corrected two-sided quantiles (F03 §3)."""
from __future__ import annotations

import math
from fractions import Fraction


def _frac(a: float) -> Fraction:
    return Fraction(str(a))


def indices(n: int, a: float) -> tuple[int, int, bool]:
    """1-indexed (i_lo, i_hi) = (⌊(n+1)a/2⌋, ⌈(n+1)(1−a/2)⌉), clamped to [1, n]; flag if either was clamped."""
    fa = _frac(a)
    lo = math.floor((n + 1) * fa / 2)
    hi = math.ceil((n + 1) * (1 - fa / 2))
    cl = lo < 1 or hi > n
    return max(lo, 1), min(hi, n), cl


def min_n(a: float) -> int:
    """Smallest n for which neither index is clamped: ⌈2/a⌉ − 1."""
    return math.ceil(2 / _frac(a)) - 1


def quantiles(z, a: float) -> tuple[float, float, bool]:
    s = sorted(z)
    if not s:
        raise ValueError("no residuals")
    i, j, cl = indices(len(s), a)
    return s[i - 1], s[j - 1], cl
