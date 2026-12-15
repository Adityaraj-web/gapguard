"""The opening cross for the replay (F06 rules as amended by D-022). Clearing, fills and lot shares come from the
independent Fraction reference `py/scripts/ref_cross.py`, loaded by path (no move, no copy: plan Q13). This module adds
only what the contract does around it: floor, tick size, reserve, tick placement (OpeningCross/CrossMath) and the
market's settlement (GapguardMarket.settleFromCross). Proven against all 47 vectors in contracts/test/vectors/cross.json.
"""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass

from gapguard import paths

_NAME = "gapguard_ref_cross"


def _load():
    if _NAME in sys.modules:
        return sys.modules[_NAME]
    spec = importlib.util.spec_from_file_location(_NAME, paths.PY / "scripts" / "ref_cross.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


ref = _load()

BPS = ref.BPS
MAX_TICKS = ref.MAX_TICKS
NO_SUPPLY, NO_DEMAND, PRO_RATA, BETWEEN, EXACT, UNDER = (ref.NO_SUPPLY, ref.NO_DEMAND, ref.PRO_RATA, ref.BETWEEN,
                                                         ref.EXACT, ref.UNDER)
EXPIRED, NOT_REOPENED = 7, 8
FILLING = (PRO_RATA, BETWEEN, EXACT, UNDER)

# OpeningCross defaults (contracts/src/cross/OpeningCross.sol L38–65, L94)
TICK_BPS = 10
MAX_BIDS = 256
MAX_LOTS = 64


def unit_factor(cdec: int, udec: int) -> int:
    """CrossMath.unitFactor: k = 10^(cDec + 8 − uDec)."""
    return 10 ** (cdec + 8 - udec)


def floor_price(lo: int, max_bonus: int) -> int:
    return ref.floor_price(lo, max_bonus)


def reserve_price(floor_: int, p: int, max_bonus: int) -> int:
    return ref.reserve_price(floor_, p, max_bonus)


def tick_size(anchor: int, tick_bps: int = TICK_BPS) -> int:
    """CrossMath.tickSize: ⌊anchor · tickBps / 10,000⌋ > 0."""
    d = anchor * tick_bps // BPS
    if d == 0:
        raise ValueError("tick size 0")
    return d


def tick_price(floor_: int, delta: int, i: int) -> int:
    return floor_ + i * delta


def min_tick(floor_: int, delta: int, reserve: int) -> int:
    """CrossMath.minTickFor: the lowest tick priced >= reserve (MAX_TICKS if none)."""
    if reserve <= floor_:
        return 0
    return min(MAX_TICKS, -(-(reserve - floor_) // delta))


def price_to_tick(floor_: int, delta: int, price: int) -> int:
    """CrossMath.priceToTick: below the floor reverts, at or above the top tick clamps to 511, else exact."""
    if price < floor_:
        raise ValueError("below floor")
    if price >= floor_ + (MAX_TICKS - 1) * delta:
        return MAX_TICKS - 1
    off = price - floor_
    if off % delta:
        raise ValueError("off tick")
    return off // delta


def tick_at_or_below(floor_: int, delta: int, price: int) -> int:
    """The highest tick whose price is <= price (clamped to 511): where a bidder with limit `price` can bid."""
    if price < floor_:
        raise ValueError("below floor")
    return min(MAX_TICKS - 1, (price - floor_) // delta)


def clear_ticks(budgets: dict[int, int], floor_: int, delta: int, supply: int, k: int, reserve: int):
    """Clear per-tick budgets (tick -> USDC units) with the reference. Returns ref.Result."""
    bids = [(tick_price(floor_, delta, t), b) for t, b in sorted(budgets.items(), reverse=True) if b > 0]
    return ref.clear(bids, supply, k, reserve)


def lot_shares(seized: list[int], sold: int, raised: int) -> list[tuple[int, int, int]]:
    return ref.lot_shares(seized, sold, raised)


def reserve_binds(mode: int, price: int, reserve: int, floor_: int) -> bool:
    """The D-022 reserve binds when it sits above the band floor and the cross clears at it."""
    return reserve > floor_ and mode in FILLING and price == reserve


@dataclass(frozen=True)
class Settlement:
    paid: int
    unpaid: int
    surplus: int
    returned: int


def settle(repay: int, proceeds: int, seized: int, sold: int) -> Settlement:
    """GapguardMarket.settleFromCross (L263–291): proceeds repay pending debt first, the excess is surplus, unpaid
    pending debt returns to normal debt, unsold collateral returns to the position."""
    paid = min(proceeds, repay)
    return Settlement(paid, repay - paid, proceeds - paid, seized - sold)


def vector_result(inp: dict) -> dict:
    """Recompute one cross.json vector through this module (same output shape as the vector's `expected`)."""
    cdec, udec = int(inp["collateralDecimals"]), int(inp["usdcDecimals"])
    k = unit_factor(cdec, udec)
    mb = int(inp["maxBonus"])
    fl = floor_price(int(inp["lo"]), mb)
    delta = tick_size(int(inp["anchor"]), int(inp["tickBps"]))
    lots = [int(x) for x in inp["lots"]]
    ticks = [int(x) for x in inp["bidTicks"]]
    budgets = [int(x) for x in inp["bidBudgets"]]
    limits = [tick_price(fl, delta, t) for t in ticks]
    supply = sum(lots)
    out = {"floor": fl, "tickSize": delta, "k": k, "reserve": 0, "minTick": 0}
    zero = ref.Result(0, 0, None, None, False, None, 0, 0, 0, 0, 0, 0, 0)
    if inp["expired"]:
        r, mode = zero, EXPIRED
    elif supply == 0:
        r, mode = zero, NO_SUPPLY
    elif not inp["reopened"]:
        r, mode = zero, NOT_REOPENED
    else:
        reserve = reserve_price(fl, int(inp["oraclePrice"]), mb)
        out["reserve"], out["minTick"] = reserve, min_tick(fl, delta, reserve)
        r = ref.clear(list(zip(limits, budgets)), supply, k, reserve)
        mode = r.mode
    out.update(mode=mode, price=r.price, supply=supply if mode != NO_SUPPLY else 0, sold=r.sold, raised=r.raised,
               aAbove=r.a_above, qAbove=r.q_above, qTick=r.q_tick, rTick=r.r_tick, bTick=r.b_tick)
    bids = []
    for lim, b in zip(limits, budgets):
        q, spent, refund = ref.fill(r, lim, b, k) if mode in FILLING else (0, 0, b)
        bids.append({"limitPrice": lim, "collateral": q, "spent": spent, "refund": refund})
    out["bids"] = bids
    out["lots"] = [{"sold": a, "proceeds": p, "returned": x} for a, p, x in lot_shares(lots, r.sold, r.raised)]
    out["usdcDust"] = sum(x["spent"] for x in bids) - r.raised
    out["collateralDust"] = r.sold - sum(x["collateral"] for x in bids)
    return out
