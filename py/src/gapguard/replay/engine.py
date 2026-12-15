"""The replay engine (F08 plan §2–§3): one closure, both worlds.

State is integers throughout (raw collateral, USDC units). USD only for metrics: collateral raw · P / 1e16,
USDC units · usdcPx / 1e14.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from gapguard.replay import aavemath as AM
from gapguard.replay import bands as BD
from gapguard.replay import cross as X
from gapguard.replay import depth as DP
from gapguard.replay.inputs import TICKERS, Book, Market

ONE = 10**18
UMAX = AM.UINT_MAX
KAPPA_NUM, KAPPA_DEN = 1005, 1000           # κ = 0.005


def coll_usd(raw: int, p: int) -> float:
    return raw * p / 1e16


def usdc_usd(units: int, px: int) -> float:
    return units * px / 1e14


# ---------------------------------------------------------------- positions
@dataclass
class Pos:
    key: str
    amt: list[int]
    debt: int
    spcx: int
    surplus: int = 0
    enlisted: set = field(default_factory=set)

    def copy(self) -> "Pos":
        return Pos(self.key, list(self.amt), self.debt, self.spcx, self.surplus, set(self.enlisted))


def colls(amt, prices, mk: Market) -> list[AM.MarketCollateral]:
    return [AM.MarketCollateral(a, p, 8, t.cf, t.max_bonus, t.fee) for a, p, t in zip(amt, prices, mk.tokens)]


def extra(spcx: int, mk: Market) -> list[AM.CollateralValueIn]:
    return [AM.CollateralValueIn(spcx, mk.spcx_px, 8, mk.spcx_cf)] if spcx else []


def account(amt, debt: int, spcx: int, prices, mk: Market) -> AM.AccountData:
    return AM.market_account_data(colls(amt, prices, mk), debt, mk.usdc_px, 6, extra(spcx, mk))


def hf(p: Pos, prices, mk: Market) -> int:
    return account(p.amt, p.debt, p.spcx, prices, mk).health_factor if p.debt else UMAX


def ranked(p: Pos, prices) -> list[int]:
    return sorted((j for j in range(len(p.amt)) if p.amt[j] > 0), key=lambda j: (-p.amt[j] * prices[j], j))


def liq(p: Pos, j: int, prices, mk: Market) -> AM.Amounts:
    a, _ = AM.market_liquidation(colls(p.amt, prices, mk), j, p.debt, mk.usdc_px, 6, UMAX, mk.cfg, extra(p.spcx, mk))
    return a


def run_sequence(p: Pos, prices, mk: Market, accept) -> list[tuple[int, AM.Amounts]]:
    """§2.5: while HF < 1, execute the first collateral (largest value first) whose call `accept` lets go ahead."""
    calls = []
    while p.debt > 0 and hf(p, prices, mk) < ONE:
        done = False
        for j in ranked(p, prices):
            a = liq(p, j, prices, mk)
            if (a.repay or a.seized) and accept(j, a):
                p.amt[j] -= a.seized
                p.debt -= a.repay
                calls.append((j, a))
                done = True
                break
        if not done:
            break
    return calls


def L(state: dict[str, Pos], prices, mk: Market) -> int:
    """Liquidatable debt still due: Σ repay of the full sequence from the state, over positions with HF < 1 (units)."""
    tot = 0
    for p in state.values():
        if p.debt and hf(p, prices, mk) < ONE:
            q = p.copy()
            tot += sum(a.repay for _, a in run_sequence(q, prices, mk, lambda j, a: True))
    return tot


def sweep_bad(state: dict[str, Pos]) -> int:
    """Debt on positions with no collateral at all (7 tokens and SPCX) becomes bad debt (Aave deficit; GapguardMarket
    _recordBadDebt L414–426)."""
    bad = 0
    for p in state.values():
        if p.debt and not any(p.amt) and not p.spcx:
            bad += p.debt
            p.debt = 0
    return bad


def spcx_unmodelled(state: dict[str, Pos], prices, mk: Market) -> int:
    return sum(p.debt for p in state.values() if p.debt and not any(p.amt) and p.spcx and hf(p, prices, mk) < ONE)


def hf_below_debt(state: dict[str, Pos], prices, mk: Market) -> int:
    return sum(p.debt for p in state.values() if p.debt and hf(p, prices, mk) < ONE)


# ---------------------------------------------------------------- status quo race (§2.7)
@dataclass
class Leg:
    calls: int = 0
    repaid: int = 0                 # USDC units
    cost_usd: float = 0.0           # M3 part
    fee_usd: float = 0.0
    trace: list = field(default_factory=list)


def race(state: dict[str, Pos], order: list[str], prices, mk: Market, pools: dict[str, DP.Pool],
         trace: bool = False) -> Leg:
    s_prev = [0.0] * len(TICKERS)
    leg = Leg()
    for key in order:
        p = state[key]

        def accept(j, a, p=p):
            if a.to_liquidator == 0:
                return False
            pool = pools[TICKERS[j]]
            v = pool.notional(a.to_liquidator)
            pr = pool.proceeds(s_prev[j], v)
            ok = pr * KAPPA_DEN >= a.repay * KAPPA_NUM
            if trace:
                leg.trace.append({"key": p.key, "ticker": TICKERS[j], "s_prev": s_prev[j], "v": v, "proceeds": pr,
                                  "repay": a.repay, "qty": a.to_liquidator, "ok": ok})
            if ok:
                s_prev[j] += v
            return ok

        for j, a in run_sequence(p, prices, mk, accept):
            leg.calls += 1
            leg.repaid += a.repay
            leg.cost_usd += coll_usd(a.seized, prices[j]) - usdc_usd(a.repay, mk.usdc_px)
            leg.fee_usd += coll_usd(a.protocol_fee, prices[j])
    return leg


# ---------------------------------------------------------------- Gapguard cross (§2.9)
@dataclass
class CrossOut:
    ticker: str
    supply: int
    n_lots: int
    floor: int
    reserve: int
    mode: int
    price: int
    sold: int
    raised: int
    reserve_binds: bool
    stats: dict
    free_money_excess: int          # raised − pool value of the sold quantity (units), m = 1 check; ≤ 0 expected
    cost_usd: float
    actual_bonus_usd: float
    max_bonus_usd: float
    actual_bonus_sold_usd: float
    max_bonus_sold_usd: float
    fee_usd: float


def enlist(state: dict[str, Pos], keys: list[str], prices, mk: Market, max_lots: int = X.MAX_LOTS):
    """Lots per token in enlist order (position_key order), capped per token. Returns (lots, cap_hits)."""
    lots: dict[int, list] = {j: [] for j in range(len(TICKERS))}
    hits = [0]

    for key in keys:
        p = state[key]

        def accept(j, a, p=p):
            if j in p.enlisted:
                return False
            if len(lots[j]) >= max_lots:
                hits[0] += 1
                return False
            return True

        for j, a in run_sequence(p, prices, mk, accept):
            p.enlisted.add(j)
            lots[j].append((key, a))
    return lots, hits[0]


def run_cross(state, j: int, lots: list, prices_f, prices_r, mk: Market, lo: int, pool: DP.Pool, m: float) -> CrossOut:
    t = mk.tokens[j]
    seized = [a.seized for _, a in lots]
    supply = sum(seized)
    fl = X.floor_price(lo, t.max_bonus)
    delta = X.tick_size(prices_f[j])
    res = X.reserve_price(fl, prices_r[j], t.max_bonus)
    mt = X.min_tick(fl, delta, res)
    k = X.unit_factor(8, 6)
    bids, st = DP.build_bids(pool, fl, delta, mt, supply, m)
    r = X.clear_ticks(bids, fl, delta, supply, k, res)
    shares = X.lot_shares(seized, r.sold, r.raised)
    P = prices_r[j]
    cost = actual = maxb = actual_s = maxb_s = fee = 0.0
    for (key, a), (sold_l, proceeds_l, _ret) in zip(lots, shares):
        s = X.settle(a.repay, proceeds_l, a.seized, sold_l)
        p = state[key]
        p.debt += s.unpaid
        p.amt[j] += s.returned
        p.surplus += s.surplus
        cost += coll_usd(sold_l, P) - usdc_usd(proceeds_l, mk.usdc_px)
        lot_actual = coll_usd(a.seized, P) - usdc_usd(a.repay, mk.usdc_px)
        lot_max = coll_usd(a.seized, P) * (1 - 10_000 / t.max_bonus)
        actual += lot_actual
        maxb += lot_max
        if a.seized:
            actual_s += lot_actual * sold_l / a.seized
            maxb_s += lot_max * sold_l / a.seized
        fee += coll_usd(a.protocol_fee, P)
    excess = r.raised - int(pool.value(pool.notional(r.sold)) * 1e6) if r.sold else 0
    return CrossOut(TICKERS[j], supply, len(lots), fl, res, r.mode, r.price, r.sold, r.raised,
                    X.reserve_binds(r.mode, r.price, res, fl), st.__dict__.copy(), excess, cost, actual, maxb,
                    actual_s, maxb_s, fee)


# ---------------------------------------------------------------- one closure, both worlds
@dataclass(frozen=True)
class ClosureInputs:
    closure_id: str
    prices_f: tuple[int, ...]
    prices_r: tuple[int, ...]
    lo: tuple[int, ...]                       # freeze-checkpoint normal band lo per token
    pools_resume: dict
    pools_post: dict
    m: float = 1.0


def eligible_state(book: Book, prices_r, mk: Market, idx: list[int]) -> dict[str, Pos]:
    out = {}
    for i in idx:
        p = Pos(book.keys[i], list(book.amounts[i]), book.debts[i], book.spcx[i])
        if p.debt and hf(p, prices_r, mk) < ONE:
            out[p.key] = p
    return out


def candidates(book: Book, prices_r, mk: Market, margin: float = 1e-6) -> list[int]:
    """Float prefilter: positions whose HF at prices_r may be < 1 (exact check follows in integers)."""
    A = _float_book(book)
    w = A["amt"] @ (np.array(prices_r, float) * A["cf"](mk)) + A["spcx"] * mk.spcx_px * mk.spcx_cf
    d = A["debt"] * mk.usdc_px * 1e6           # HF < 1  <=>  Σ cf·amt·P < 1e6 · debt · usdcPx
    with np.errstate(divide="ignore", invalid="ignore"):
        ok = (A["debt"] > 0) & (w < d * (1 + margin))
    return [int(i) for i in np.nonzero(ok)[0]]


_FB: dict = {}


def _float_book(book: Book) -> dict:
    hit = _FB.get(id(book))
    if hit is None or hit["book"] is not book:
        amt = np.array(book.amounts, float).reshape(len(book.keys), len(TICKERS))
        hit = _FB[id(book)] = {"book": book, "amt": amt, "debt": np.array(book.debts, float),
                               "spcx": np.array(book.spcx, float),
                               "cf": lambda mk: np.array([t.cf for t in mk.tokens], float)}
    return hit


def replay_closure(book: Book, mk: Market, ci: ClosureInputs, order_fn, trace: bool = False,
                   gg: bool = True) -> dict:
    """Both worlds for one closure. order_fn(eligible keys sorted, state) -> list of keys for the races."""
    pr, pf = ci.prices_r, ci.prices_f
    base = eligible_state(book, pr, mk, candidates(book, pr, mk))
    out = {"closure_id": ci.closure_id, "n_eligible": len(base)}
    if not base:
        return out
    keys = sorted(base)
    order = order_fn(keys, base)
    m1 = L(base, pr, mk)
    elig_debt = sum(p.debt for p in base.values())
    worlds = {}

    # status quo
    st = {k: p.copy() for k, p in base.items()}
    r1 = race(st, order, pr, mk, ci.pools_resume, trace)
    bad = sweep_bad(st)
    m2a = L(st, pr, mk)
    stuck_debt_a = hf_below_debt(st, pr, mk)
    r2 = race(st, [k for k in order if k in st], pr, mk, ci.pools_post, trace)
    bad += sweep_bad(st)
    worlds["sq"] = _row(m1, elig_debt, m2a, stuck_debt_a, st, pr, mk, bad, r1, r2, None)
    if trace:
        worlds["sq"]["trace"] = {"resume": r1.trace, "post": r2.trace}

    if gg:
        g = {k: p.copy() for k, p in base.items()}
        lots, cap_hits = enlist(g, keys, pr, mk)
        assert L(base, pr, mk) == m1
        crosses = []
        for j, lj in lots.items():
            if lj:
                crosses.append(run_cross(g, j, lj, pf, pr, mk, ci.lo[j], ci.pools_resume[TICKERS[j]], ci.m))
        bad_g = sweep_bad(g)
        m2a_g = L(g, pr, mk)
        stuck_g = hf_below_debt(g, pr, mk)
        for p in g.values():
            p.enlisted.clear()
        r2g = race(g, [k for k in order if k in g], pr, mk, ci.pools_post, trace)
        bad_g += sweep_bad(g)
        row = _row(m1, elig_debt, m2a_g, stuck_g, g, pr, mk, bad_g, None, r2g, crosses)
        row["lot_cap_hits"] = cap_hits
        row["floor_blocked_crosses"] = sum(1 for c in crosses if c.supply and c.floor > pr[TICKERS.index(c.ticker)])
        worlds["gg"] = row
        if trace:
            worlds["gg"]["crosses"] = [c.__dict__ for c in crosses]
            worlds["gg"]["trace"] = {"post": r2g.trace}
    out["worlds"] = worlds
    return out


def _row(m1, elig_debt, m2a, stuck_a, state, pr, mk, bad, r1: Leg | None, r2: Leg, crosses) -> dict:
    u = mk.usdc_px
    cost = (r1.cost_usd if r1 else 0.0) + r2.cost_usd + (sum(c.cost_usd for c in crosses) if crosses else 0.0)
    row = {"m1_usd": usdc_usd(m1, u), "eligible_debt_usd": usdc_usd(elig_debt, u), "m2a_usd": usdc_usd(m2a, u),
           "m2a_hf_below_debt_usd": usdc_usd(stuck_a, u), "m2b_usd": usdc_usd(L(state, pr, mk), u),
           "m2b_hf_below_debt_usd": usdc_usd(hf_below_debt(state, pr, mk), u), "m3_usd": cost,
           "m4_usd": usdc_usd(bad, u), "spcx_unmodelled_usd": usdc_usd(spcx_unmodelled(state, pr, mk), u),
           "surplus_usd": usdc_usd(sum(p.surplus for p in state.values()), u),
           "calls_resume": r1.calls if r1 else 0, "calls_post": r2.calls,
           "fee_usd": (r1.fee_usd if r1 else 0.0) + r2.fee_usd}
    if crosses is not None:
        row.update({"crosses": len(crosses), "cross_sold_usd": sum(coll_usd(c.sold, pr[TICKERS.index(c.ticker)]) for c in crosses),
                    "cross_supply_usd": sum(coll_usd(c.supply, pr[TICKERS.index(c.ticker)]) for c in crosses),
                    "cross_raised_usd": sum(usdc_usd(c.raised, u) for c in crosses),
                    "cross_cost_usd": sum(c.cost_usd for c in crosses),
                    "a8_actual_bonus_usd": sum(c.actual_bonus_usd for c in crosses),
                    "a8_max_bonus_usd": sum(c.max_bonus_usd for c in crosses),
                    "a8_actual_bonus_sold_usd": sum(c.actual_bonus_sold_usd for c in crosses),
                    "a8_max_bonus_sold_usd": sum(c.max_bonus_sold_usd for c in crosses),
                    "cross_fee_recorded_usd": sum(c.fee_usd for c in crosses),
                    "reserve_binds": sum(c.reserve_binds for c in crosses),
                    "modes": ";".join(f"{c.ticker}:{c.mode}" for c in crosses),
                    "free_money_max_excess": max((c.free_money_excess for c in crosses), default=0),
                    "bid_merges": sum(c.stats["merges"] for c in crosses),
                    "bid_upward": sum(c.stats["upward"] for c in crosses),
                    "bid_coarsened": sum(1 for c in crosses if c.stats["coarsened"]),
                    "ticks_below_reserve": sum(c.stats["ticks_below_reserve"] for c in crosses),
                    "bids": sum(c.stats["n_bids"] for c in crosses)})
    return row


# ---------------------------------------------------------------- risk mode and M5 (§2.10), coverage M6
def weighted_sum(amt_row, prices, cfs, spcx: int, mk: Market, spcx_cf: int) -> int:
    w = sum(a * p * cf for a, p, cf in zip(amt_row, prices, cfs)) * 10**10
    return w + spcx * mk.spcx_px * spcx_cf * 10**10


def capacity(w: int, debt: int, usdc_px: int) -> int:
    """USDC units borrowable until HF = 1: weighted ≥ 1e16 · (debt + b) · usdcPx."""
    return max(0, w // (10**16 * usdc_px) - debt)


def m5(book: Book, mk: Market, prices_r, bands_freeze: dict, fresh: bool = True, spcx_paused: bool = False) -> dict:
    """bands_freeze: ticker -> Band (freeze checkpoint, normal). Returns USD capacities summed over positions."""
    cfs = [t.cf for t in mk.tokens]
    bp, rcf, levels = [], [], []
    for j, t in enumerate(TICKERS):
        b = bands_freeze[t]
        price, lvl = BD.quote(book.prices[j], b.lo, b.hi, b.fallbackLo, book.prices[j], 0, fresh)
        bp.append(price)
        rcf.append(BD.risk_cf(cfs[j], lvl))
        levels.append(lvl)
    sq = gg = risk = 0
    s_cf = 0 if spcx_paused else mk.spcx_cf
    for i in range(len(book.keys)):
        a, d, s = book.amounts[i], book.debts[i], book.spcx[i]
        c_sq = capacity(weighted_sum(a, book.prices, cfs, s, mk, mk.spcx_cf), d, mk.usdc_px)
        c_gg = capacity(weighted_sum(a, bp, rcf, s, mk, s_cf), d, mk.usdc_px)
        c_res = capacity(weighted_sum(a, prices_r, cfs, s, mk, mk.spcx_cf), d, mk.usdc_px)
        sq += c_sq
        gg += c_gg
        risk += max(0, c_sq - c_res)
    u = mk.usdc_px
    return {"cap_sq_usd": usdc_usd(sq, u), "cap_gg_usd": usdc_usd(gg, u), "m5_usd": usdc_usd(sq - gg, u),
            "cap_at_risk_usd": usdc_usd(risk, u), "stress_tokens": sum(1 for x in levels if x == BD.STRESS),
            "paused_tokens": sum(1 for x in levels if x == BD.PAUSED)}


def coverage(bands: dict, prices_r, tickers) -> dict:
    """bands: ticker -> {(k, mode): Band}; tickers: those with a resume price (g or a real reopen). M6 counts."""
    out = {"cov_n": len(tickers)}
    for k in BD.CHECKPOINTS:
        for m in ("normal", "stress"):
            out[f"cov_{k}_{m}"] = sum(1 for j, t in enumerate(TICKERS)
                                      if t in tickers and bands[t][(k, m)].lo <= prices_r[j] <= bands[t][(k, m)].hi)
    return out
