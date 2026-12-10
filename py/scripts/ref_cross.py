"""Independent reference for the F06 opening-cross clearing (docs/specs/F06-plan.md §3.5–3.6, §8).

Written from the maths, not from the Solidity: the clearing price is found as the exact rational supremum of
{p >= reserve : k·A(p)/p >= S} over the step demand A(p) = sum of budgets with limit >= p (fractions.Fraction),
and only then rounded with the plan's integer rules. Used by py/tests/test_cross_ref.py against the Lesson 2
example and contracts/test/vectors/cross.json.

Units: prices 8 decimals, USDC units, collateral units; k = 10^(cDec + 8 − uDec).

    uv run python scripts/ref_cross.py            # prints the Lesson 2 example
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

BPS = 10_000
MAX_TICKS = 512

NO_SUPPLY, NO_DEMAND, PRO_RATA, BETWEEN, EXACT, UNDER = 1, 2, 3, 4, 5, 6


def cdiv(a: int, b: int) -> int:
    return -((-a) // b)


def floor_price(lo: int, max_bonus: int) -> int:
    """band.lo · (1 − (maxBonus − 1)), maxBonus in BPS above 10,000, rounded up."""
    return ceil(Fraction(lo * (2 * BPS - max_bonus), BPS))


def reserve_price(floor_: int, p: int, max_bonus: int) -> int:
    """max(floor, P / maxBonus) rounded up: Aave's max-bonus price at the oracle price."""
    return max(floor_, ceil(Fraction(p * BPS, max_bonus)))


def tick_price(floor_: int, delta: int, i: int) -> int:
    return floor_ + i * delta


@dataclass
class Result:
    mode: int
    price: int
    exact: Fraction | None  # the rational clearing price (None when nothing clears)
    full_limit: int | None  # bids with limit > full_limit, or >= when full_at_or_above, fill fully
    full_at_or_above: bool
    pro_limit: int | None  # limit price of the pro-rata tick
    q_above: int
    a_above: int
    q_tick: int
    r_tick: int
    b_tick: int
    sold: int
    raised: int


def _demand(bids: list[tuple[int, int]], p: Fraction) -> int:
    """A(p): budgets whose limit price is >= p."""
    return sum(b for lim, b in bids if lim >= p)


def clear(bids: list[tuple[int, int]], supply: int, k: int, reserve: int) -> Result:
    """bids: (limit price, budget). Returns the clearing result."""
    none = Result(NO_SUPPLY, 0, None, None, False, None, 0, 0, 0, 0, 0, 0, 0)
    if supply == 0:
        return none
    live = [(lim, b) for lim, b in bids if lim >= reserve and b > 0]
    if not live:
        none.mode = NO_DEMAND
        return none
    s = Fraction(supply)

    # Candidates for sup{p >= reserve : k·A(p) >= S·p}: every limit price L (A(L) includes L's bids), and every
    # level price x = k·A/S for the demand level A that holds just below each limit (the bids strictly above it).
    limits = sorted({lim for lim, _ in live}, reverse=True)
    cands: list[tuple[Fraction, str, int]] = []
    for i, lim in enumerate(limits):
        if k * _demand(live, Fraction(lim)) >= s * lim:
            cands.append((Fraction(lim), "limit", lim))
        above = _demand(live, Fraction(lim) + Fraction(1, 10**30))  # bids strictly above lim
        if above:
            x = Fraction(k * above, supply)
            upper = limits[i - 1] if i > 0 else None
            if x >= lim and (upper is None or x <= upper):
                cands.append((x, "level", lim))
    lowest = limits[-1]
    total = _demand(live, Fraction(reserve))
    x = Fraction(k * total, supply)
    if reserve <= x <= lowest:
        cands.append((x, "level", -1))

    if not cands:
        # undersubscribed: every bid at or above the reserve fills at the reserve
        p = reserve
        q = floor(Fraction(k * total, p))
        return Result(UNDER, p, None, reserve, True, None, q, total, 0, 0, 0, q, total)

    # Tie rule at equal prices: the higher tick wins (the walk meets it first); at the same tick, the bids strictly
    # above it take the whole supply (level) before that tick is filled pro-rata (limit).
    best = max(cands, key=lambda c: (c[0], c[2], c[1] == "level"))
    exact, kind, lim = best
    if kind == "level":
        a = _level_budget(live, lim, reserve)
        p = ceil(exact)
        q = floor(Fraction(a * k, p))
        if lim == -1:
            return Result(EXACT, p, exact, reserve, True, None, q, a, 0, 0, 0, q, a)
        return Result(BETWEEN, p, exact, lim, False, None, q, a, 0, 0, 0, q, a)
    # pro-rata at limit lim (the bids strictly above can't cover S there)
    p = lim
    a = _demand(live, Fraction(lim) + Fraction(1, 10**30))
    bt = sum(b for l2, b in live if l2 == lim)
    q_above = floor(Fraction(a * k, p))
    q_tick = min(supply - q_above, floor(Fraction(bt * k, p)))
    r_tick = ceil(Fraction(q_tick * p, k))
    return Result(PRO_RATA, p, exact, lim, False, lim, q_above, a, q_tick, r_tick, bt, q_above + q_tick, a + r_tick)


def _level_budget(live: list[tuple[int, int]], lim: int, reserve: int) -> int:
    if lim == -1:
        return _demand(live, Fraction(reserve))
    return _demand(live, Fraction(lim) + Fraction(1, 10**30))


def fill(r: Result, limit: int, budget: int, k: int) -> tuple[int, int, int]:
    """(collateral, spent, refund) for one bid."""
    if r.mode in (NO_SUPPLY, NO_DEMAND) or r.full_limit is None:
        return 0, 0, budget
    if r.mode == PRO_RATA and limit == r.pro_limit:
        q = floor(Fraction(budget * r.q_tick, r.b_tick))
        spent = ceil(Fraction(budget * r.r_tick, r.b_tick))
        return q, spent, budget - spent
    full = limit >= r.full_limit if r.full_at_or_above else limit > r.full_limit
    if full:
        return floor(Fraction(budget * k, r.price)), budget, 0
    return 0, 0, budget


def lot_shares(seized: list[int], sold: int, raised: int) -> list[tuple[int, int, int]]:
    """(sold, proceeds, returned) per lot: prefix floors over cumulative seized amounts, exact totals."""
    s = sum(seized)
    out = []
    cum = 0
    for x in seized:
        if sold == 0 or s == 0:
            out.append((0, 0, x))
            cum += x
            continue
        a = floor(Fraction(cum * sold, s))
        b = floor(Fraction((cum + x) * sold, s))
        pa = floor(Fraction(a * raised, sold))
        pb = floor(Fraction(b * raised, sold))
        out.append((b - a, pb - pa, x - (b - a)))
        cum += x
    return out


def lesson2() -> dict:
    k = 10**20
    fl = floor_price(38_624_338_624, 10_550)
    d = 10**8
    bids = [(tick_price(fl, d, 30), 118_500 * 10**6), (tick_price(fl, d, 25), 156_000 * 10**6),
            (tick_price(fl, d, 20), 192_500 * 10**6), (tick_price(fl, d, 5), 111_000 * 10**6)]
    r = clear(bids, 1000 * 10**18, k, fl)
    return {"floor": fl, "result": r, "fills": [fill(r, lim, b, k) for lim, b in bids],
            "lots": lot_shares([600 * 10**18, 400 * 10**18], r.sold, r.raised)}


if __name__ == "__main__":
    out = lesson2()
    r = out["result"]
    print(f"floor={out['floor']} mode={r.mode} p*={r.price} exact={r.exact} sold={r.sold} raised={r.raised}")
    for f in out["fills"]:
        print("fill", f)
    for lot in out["lots"]:
        print("lot", lot)
