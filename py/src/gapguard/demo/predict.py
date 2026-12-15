"""Model ↔ chain (E4): predict one demo weekend with F08's code before it runs, in integer units.

Inputs: the scenario (anchors, reopened prices, depth curve), the book (gapguard.demo.book) at the wallets' addresses,
the listing parameters (contracts/script/config/market.json, the file Deploy.s.sol lists from) and the shipped band
params (py/params/band_params.json, the CRE's generated copy). Code reused:
  - bands:       gapguard.model.band.compute (the CRE band handler is its float64 port, D-023 Q1);
  - risk mode:   replay.bands.quote / risk_cf (GapguardOracle.quote, GapguardMarket._riskCf);
  - liquidation: replay.aavemath (F05 port, 155/155 vectors);
  - cross:       replay.cross over py/scripts/ref_cross.py (F06 reference, 47/47 vectors);
  - demand:      replay.depth.build_bids through gapguard.demo.bids (E2).
Timeline mirrored: first band at the freeze checkpoint opens the cross (floor, tick size); ENLIST at P_resume in the
keeper's address order; bids after ENLIST; CLEAR at clearAt; settlement; claims; fallback liquidation after crossEndsAt.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from gapguard import paths
from gapguard.demo import bids as DB
from gapguard.demo import book as BK
from gapguard.demo import scenario as SC
from gapguard.model import band as B
from gapguard.replay import aavemath as AM
from gapguard.replay import bands as BD
from gapguard.replay import cross as X

ONE = 10**18
USDC_PX = 10**8          # GapguardMarket.DEBT_PRICE (F05 Q3)
DEC = 18                 # faucet stock tokens (F09 D1)
MIN_BID = 10 * 10**6     # OpeningCross.minBidBudget default (D-022 Q8)
CHECKPOINTS = ("freeze", "mid", "late", "resume")
BIDDER = {"TSLA": "bid1", "AMZN": "bid2"}
LIQUIDATOR = "bid2"
MARKET_JSON = paths.REPO / "contracts" / "script" / "config" / "market.json"


@dataclass(frozen=True)
class Tok:
    cf: int
    max_bonus: int
    fee: int


@dataclass(frozen=True)
class Mk:
    tokens: dict
    cfg: AM.LiquidationConfig


def market() -> Mk:
    m = json.loads(MARKET_JSON.read_text())
    lc = m["liquidationConfig"]
    toks = {t: Tok(c["collateralFactor"], c["maxLiquidationBonus"], c["liquidationFee"]) for t, c in m["collateral"].items()}
    return Mk(toks, AM.LiquidationConfig(int(lc["targetHealthFactor"]), int(lc["healthFactorForMaxBonus"]),
                                         int(lc["liquidationBonusFactor"])))


def coll(asset: str, amount: int, price: int, mk: Mk, cf: int | None = None) -> AM.MarketCollateral:
    t = mk.tokens[asset]
    return AM.MarketCollateral(amount, price, DEC, t.cf if cf is None else cf, t.max_bonus, t.fee)


def hf_of(asset: str, amount: int, debt: int, price: int, mk: Mk, cf: int | None = None) -> int:
    if debt == 0:
        return AM.UINT_MAX
    if amount == 0:
        return 0
    return AM.market_account_data([coll(asset, amount, price, mk, cf)], debt, USDC_PX, 6).health_factor


def liquidation(asset: str, amount: int, debt: int, price: int, mk: Mk) -> AM.Amounts:
    a, _ = AM.market_liquidation([coll(asset, amount, price, mk)], 0, debt, USDC_PX, 6, AM.UINT_MAX, mk.cfg)
    return a


def bands(s: dict) -> dict:
    """The CRE band at each checkpoint, per ticker, from the anchor pushed before the freeze."""
    pr = BD.shipped_params()
    out = {}
    for t in SC.TICKERS:
        a = s["tickers"][t]["anchor"]
        out[t] = {}
        for k in CHECKPOINTS:
            b = B.compute(pr, P=a, ticker=t, checkpoint=k, mode="normal")
            out[t][k] = {"anchor": a, "lo": b.lo, "hi": b.hi, "fallbackLo": b.fallbackLo, "kind": b.kind,
                         "reason": b.reason, "mode": 0}
    return out


def _capacity(asset: str, amount: int, price: int, cf: int, mk: Mk) -> int:
    """Largest debt with HF >= 1 at `price` and `cf` (bisection on the port)."""
    lo, hi = 0, amount * price // 10**20 + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if hf_of(asset, amount, mid, price, mk, cf) >= ONE:
            lo = mid
        else:
            hi = mid
    return lo


def risk_mode(s: dict, bd: dict, mk: Mk) -> dict:
    """tb's over-borrow during FROZEN, right after the freeze-checkpoint band: between the capacity at the band's
    borrow price (GapguardOracle.quote) and the capacity at the frozen anchor, so it would pass without risk mode."""
    p = BK.TEST_BORROWER
    b = bd[p.asset]["freeze"]
    anchor = s["tickers"][p.asset]["anchor"]
    bp, lvl = BD.quote(anchor, b["lo"], b["hi"], b["fallbackLo"], b["anchor"], b["mode"], True)
    rcf = BD.risk_cf(mk.tokens[p.asset].cf, lvl)
    cap_band = _capacity(p.asset, p.amount, bp, rcf, mk)
    cap_anchor = _capacity(p.asset, p.amount, anchor, mk.tokens[p.asset].cf, mk)
    x = (cap_band + cap_anchor + 1) // 2
    return {"asset": p.asset, "borrow": x, "borrowPrice": bp, "riskLevel": lvl, "riskCf": rcf,
            "riskHf": hf_of(p.asset, p.amount, x, bp, mk, rcf), "hfAtAnchor": hf_of(p.asset, p.amount, x, anchor, mk),
            "capacityAtBand": cap_band, "capacityAtAnchor": cap_anchor,
            "expect": "revert HealthFactorBelowOne(riskHf)"}


class _State:
    def __init__(self):
        self.amt: dict[str, int] = {}
        self.asset: dict[str, str] = {}
        self.debt: dict[str, int] = {}
        self.surplus: dict[str, int] = {}
        self.bad = 0

    def record_bad(self, who: str):
        if self.debt[who] and self.amt[who] == 0:
            self.bad += self.debt[who]
            self.debt[who] = 0


def predict(s: dict, wallets: dict[str, str]) -> dict:
    SC.validate(s)
    mk = market()
    bd = bands(s)
    st = _State()
    seed = []
    for p in BK.POSITIONS:
        who = wallets[p.role]
        a = s["tickers"][p.asset]["anchor"]
        d = BK.debt_for(p, a, mk)
        st.amt[who], st.asset[who], st.debt[who], st.surplus[who] = p.amount, p.asset, d, 0
        seed.append({"role": p.role, "who": who, "asset": p.asset, "amount": p.amount, "debt": d,
                     "hf": hf_of(p.asset, p.amount, d, a, mk), "targetHf": p.hf_pct / 100})
    tb = {"role": "tb", "who": wallets["tb"], "asset": BK.TEST_BORROWER.asset, "amount": BK.TEST_BORROWER.amount}

    crosses = {}
    role_of = {wallets[r]: r for r in wallets}
    for t in SC.TICKERS:
        P = s["tickers"][t]["resume"]
        first = bd[t]["freeze"]
        tk = mk.tokens[t]
        fl = X.floor_price(first["lo"], tk.max_bonus)
        delta = X.tick_size(first["anchor"])
        k = X.unit_factor(DEC, 6)
        res = X.reserve_price(fl, P, tk.max_bonus)
        mt = X.min_tick(fl, delta, res)
        # ENLIST: every position in this asset with HF < 1 at P, in the keeper's order (lowercase address)
        cands = sorted((w for w in st.amt if st.asset[w] == t and st.debt[w] and hf_of(t, st.amt[w], st.debt[w], P, mk) < ONE),
                       key=str.lower)
        lots = []
        for w in cands:
            a = liquidation(t, st.amt[w], st.debt[w], P, mk)
            st.amt[w] -= a.seized
            st.debt[w] -= a.repay
            lots.append({"who": w, "role": role_of.get(w), "repay": a.repay, "seized": a.seized,
                         "protocolFee": a.protocol_fee, "bonus": a.liquidation_bonus,
                         "hfAtEnlist": hf_of(t, st.amt[w] + a.seized, st.debt[w] + a.repay, P, mk)})
        supply = sum(x["seized"] for x in lots)
        bid_rows, stats, r = [], None, None
        if supply:
            budgets, stats = DB.demand_bids(SC.curve_of(s["depth"][t], t), P, fl, delta, mt, supply)
            r = X.clear_ticks(budgets, fl, delta, supply, k, res)
            for tick in sorted(budgets, reverse=True):
                lim = X.tick_price(fl, delta, tick)
                q, spent, refund = X.ref.fill(r, lim, budgets[tick], k) if r.mode in X.FILLING else (0, 0, budgets[tick])
                bid_rows.append({"bidder": wallets[BIDDER[t]], "role": BIDDER[t], "tick": tick, "price": lim,
                                 "budget": budgets[tick], "collateral": q, "spent": spent, "refund": refund})
            shares = X.lot_shares([x["seized"] for x in lots], r.sold, r.raised)
            for lot, (sold, proceeds, returned) in zip(lots, shares):
                se = X.settle(lot["repay"], proceeds, lot["seized"], sold)
                w = lot["who"]
                st.debt[w] += se.unpaid
                st.amt[w] += se.returned
                st.surplus[w] += se.surplus
                lot.update(sold=sold, proceeds=proceeds, returned=returned, paid=se.paid, unpaid=se.unpaid,
                           surplus=se.surplus)
                st.record_bad(w)
        mode = r.mode if r else X.NO_SUPPLY
        sold, raised = (r.sold, r.raised) if r else (0, 0)
        crosses[t] = {
            "anchor": first["anchor"], "lo": first["lo"], "floor": fl, "tickSize": delta, "k": k, "resume": P,
            "reserve": res, "minTick": mt, "supply": supply, "lots": lots, "bids": bid_rows, "mode": mode,
            "price": r.price if r else 0, "sold": sold, "raised": raised,
            "usdcDust": sum(b["spent"] for b in bid_rows) - raised,
            "collateralDust": sold - sum(b["collateral"] for b in bid_rows),
            "floorBlocked": bool(supply) and fl > P,
            "floorMarginBps": (P - fl) * 10_000 / first["anchor"],
            "bidStats": stats.__dict__.copy() if stats else None,
        }

    # after crossEndsAt: the normal path for every position still under HF 1 (bid2, maxRepay = max)
    fallback = []
    for w in sorted(st.amt, key=str.lower):
        t = st.asset[w]
        P = s["tickers"][t]["resume"]
        while st.debt[w] and st.amt[w] and hf_of(t, st.amt[w], st.debt[w], P, mk) < ONE:
            a = liquidation(t, st.amt[w], st.debt[w], P, mk)
            hf0 = hf_of(t, st.amt[w], st.debt[w], P, mk)
            st.amt[w] -= a.seized
            st.debt[w] -= a.repay
            st.record_bad(w)
            fallback.append({"who": w, "role": role_of.get(w), "asset": t, "liquidator": wallets[LIQUIDATOR],
                             "repay": a.repay, "seized": a.seized, "toLiquidator": a.to_liquidator,
                             "protocolFee": a.protocol_fee, "bonus": a.liquidation_bonus, "hfBefore": hf0})
    final = {w: {"role": role_of.get(w), "asset": st.asset[w], "collateral": st.amt[w], "debt": st.debt[w],
                 "surplus": st.surplus[w],
                 "hfAfter": hf_of(st.asset[w], st.amt[w], st.debt[w], s["tickers"][st.asset[w]]["resume"], mk)}
             for w in st.amt}
    first_t = bd["TSLA"]["freeze"]
    return {
        "label": SC.LABEL, "scenario": s["id"], "closure_id": s["closure_id"], "kind": s["kind"],
        "prices": {t: {"anchor": s["tickers"][t]["anchor"], "resume": s["tickers"][t]["resume"],
                       "move": s["tickers"][t]["move"], "move_kind": s["tickers"][t]["move_kind"]} for t in SC.TICKERS},
        "bands": bd, "seed": seed, "testBorrower": tb, "riskMode": risk_mode(s, bd, mk),
        "frozenBid": {"asset": "TSLA", "bidder": wallets["bid1"], "price": X.floor_price(first_t["lo"],
                      mk.tokens["TSLA"].max_bonus), "budget": MIN_BID},
        "crosses": crosses, "fallback": fallback, "final": final, "badDebt": st.bad,
        "summary": {
            "lots": sum(len(c["lots"]) for c in crosses.values()),
            "assets_filled": sum(1 for c in crosses.values() if c["supply"] and c["mode"] in X.FILLING),
            "all_sold": all(c["sold"] == c["supply"] for c in crosses.values() if c["supply"]),
            "floor_blocked": [t for t, c in crosses.items() if c["floorBlocked"]],
            "surplus_total": sum(st.surplus.values()),
            "surplus_borrowers": sum(1 for v in st.surplus.values() if v > 0),
            "fallback_calls": len(fallback),
            "hf_below_one_after": sum(1 for f in final.values() if f["debt"] and f["hfAfter"] < ONE),
        },
    }
