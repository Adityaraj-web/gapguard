"""Exit depth for the replay (F08 plan §2.8) and pool-arbitrage demand for the cross (§2.9, A6, B1).

A Curve is out(X): USDC received for selling X USD of notional into one pool at one point in time, piecewise-linear
through (0, 0) and the measured grid; beyond the grid it extends with the last segment's slope floored at 0.
A Pool maps token raw units to notional and notional to USDC for one reopened price:
  - "usd" (primary, Q5): X = q · P_resume; proceeds = out(X)
  - "qty" (B2):          X = q · P_ref;    proceeds = out(X) · P_resume / P_ref
Sequential sells at one point in time cost out(S_prev + v) − out(S_prev) (path independence).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from gapguard.replay import cross as X

USDC_UNIT = 10**6
MIN_BID = 10 * USDC_UNIT  # OpeningCross minBidBudget default


@dataclass(frozen=True)
class Curve:
    token: str
    xs: tuple[float, ...]       # 0 first, increasing
    ys: tuple[float, ...]       # out(x), 0 first
    ref_price: float | None = None
    label: str = ""

    @staticmethod
    def from_grid(token: str, sizes, outs, ref_price: float | None = None, label: str = "") -> "Curve":
        pts = sorted(zip(map(float, sizes), map(float, outs)))
        if not pts or pts[0][0] <= 0:
            raise ValueError("grid sizes must be > 0")
        return Curve(token, (0.0, *[p[0] for p in pts]), (0.0, *[p[1] for p in pts]), ref_price, label)

    @property
    def slope_last(self) -> float:
        return max(0.0, (self.ys[-1] - self.ys[-2]) / (self.xs[-1] - self.xs[-2]))

    def out(self, x: float) -> float:
        if x <= 0:
            return 0.0
        xs, ys = self.xs, self.ys
        if x >= xs[-1]:
            return ys[-1] + self.slope_last * (x - xs[-1])
        lo, hi = 0, len(xs) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if xs[mid] <= x:
                lo = mid
            else:
                hi = mid
        return ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo])

    def is_concave(self, tol: float = 1e-12) -> bool:
        sl = [(self.ys[i + 1] - self.ys[i]) / (self.xs[i + 1] - self.xs[i]) for i in range(len(self.xs) - 1)]
        sl.append(self.slope_last)
        return all(sl[i + 1] <= sl[i] + tol for i in range(len(sl) - 1))


@dataclass(frozen=True)
class Pool:
    curve: Curve
    c: float        # notional per raw token unit
    s: float        # USDC per unit of out()

    def notional(self, q_raw: int) -> float:
        return q_raw * self.c

    def value(self, x: float) -> float:
        return self.s * self.curve.out(x)

    def proceeds(self, s_prev: float, v: float) -> int:
        """USDC units for selling notional v after s_prev was already sold (floored)."""
        return math.floor((self.value(s_prev + v) - self.value(s_prev)) * USDC_UNIT)

    def h(self, x: float, rho: float) -> float:
        return self.s * self.curve.out(x) - rho * x


def make_pool(curve: Curve, p_resume: int, scale: str = "usd") -> Pool:
    """p_resume: 8-decimal oracle price. Token raw units have 8 decimals."""
    if scale == "usd":
        return Pool(curve, p_resume / 1e16, 1.0)
    if scale == "qty":
        if not curve.ref_price:
            raise ValueError(f"{curve.token}: qty scaling needs ref_price")
        return Pool(curve, curve.ref_price / 1e8, (p_resume / 1e8) / curve.ref_price)
    raise ValueError(scale)


def sup_notional(pool: Pool, p: int) -> float:
    """Q(p) in notional: sup{x >= 0 : s·out(x) >= ρ·x}, ρ = (p / 1e16) / c (USD paid per unit of notional).
    Exact on the piecewise-linear curve. Returns math.inf when demand never stops."""
    rho = (p / 1e16) / pool.c
    xs = pool.curve.xs
    hv = [pool.h(x, rho) for x in xs]
    ext = pool.s * pool.curve.slope_last - rho
    if hv[-1] >= 0:
        if ext >= 0:
            return math.inf
        return xs[-1] + hv[-1] / (-ext)
    for j in range(len(xs) - 2, -1, -1):        # segment (xs[j], xs[j+1]); h(xs[j+1]) < 0
        if hv[j] >= 0:
            if j == 0:                            # h(0) = 0: root on the first segment only if its slope > ρ
                return 0.0
            return xs[j] + hv[j] / (hv[j] - hv[j + 1]) * (xs[j + 1] - xs[j])
    return 0.0


@dataclass
class BidStats:
    ticks_below_reserve: int = 0    # ticks under minTick whose demand increment was > 0 (never bid, B1)
    merges: int = 0                 # increments under 10 USDC carried down to the next lower kept tick
    upward: int = 0                 # remainder < 10 USDC at minTick added to the lowest kept tick (above it)
    coarsened: int = 0              # group size g > 1 when more than 256 ticks remained
    dropped_total: int = 0          # whole-cross demand < 10 USDC: no bids
    n_bids: int = 0
    total: int = 0                  # total budget placed (USDC units)


def demand_levels(pool: Pool, floor_: int, delta: int, supply: int, m: float) -> list[int]:
    """R_i = ⌊m · R(p_i) · 1e6⌋ for every tick 0..511, R(p) = value(min(Q(p), notional(S)))."""
    xs_cap = pool.notional(supply)
    out = [0] * X.MAX_TICKS
    for i in range(X.MAX_TICKS - 1, -1, -1):       # R is non-increasing in p: once > 0 going down it stays
        x = min(sup_notional(pool, X.tick_price(floor_, delta, i)), xs_cap)
        out[i] = math.floor(m * pool.value(x) * USDC_UNIT) if x > 0 else 0
    for i in range(X.MAX_TICKS - 2, -1, -1):       # guard float noise: enforce monotonicity
        out[i] = max(out[i], out[i + 1])
    return out


def build_bids(pool: Pool, floor_: int, delta: int, min_tick: int, supply: int, m: float = 1.0,
               max_bids: int = X.MAX_BIDS, min_bid: int = MIN_BID) -> tuple[dict[int, int], BidStats]:
    """Per-tick budgets (tick -> USDC units) for pool-arbitrage demand × m, with the B1 rules."""
    R = demand_levels(pool, floor_, delta, supply, m)
    inc = [R[i] - (R[i + 1] if i + 1 < X.MAX_TICKS else 0) for i in range(X.MAX_TICKS)]
    st = BidStats(ticks_below_reserve=sum(1 for i in range(min(min_tick, X.MAX_TICKS)) if inc[i] > 0))
    kept: list[list[int]] = []                     # [tick, budget], top-down
    carry = 0
    for i in range(X.MAX_TICKS - 1, min_tick - 1, -1):
        if inc[i] <= 0:
            continue
        carry += inc[i]
        if carry >= min_bid:
            kept.append([i, carry])
            carry = 0
        else:
            st.merges += 1
    if carry:
        if kept:
            kept[-1][1] += carry
            st.upward += 1
        else:
            st.dropped_total = carry
    if len(kept) > max_bids:
        g = -(-len(kept) // max_bids)
        st.coarsened = g
        grouped = []
        for j in range(0, len(kept), g):
            grp = kept[j:j + g]
            grouped.append([grp[-1][0], sum(b for _, b in grp)])
        kept = grouped
    bids = {t: b for t, b in kept}
    st.n_bids, st.total = len(bids), sum(bids.values())
    return bids, st
