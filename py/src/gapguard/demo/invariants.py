"""F05 I1–I5 and F06 X1–X5 as read-only checks after a demo run (the forge invariant suites, on live state).
Every cross of every demo window of the deployment is checked; wallets = the demo wallets (the only actors)."""
from __future__ import annotations

from gapguard.demo.observe import Chain
from gapguard.replay import cross as X

ACTIVE, WITHDRAWN = 1, 2


def check(ch: Chain, wallets: list[str], bad_debt_before: int) -> list[dict]:
    res: list[dict] = []

    def ok(name: str, cond: bool, detail: str = ""):
        res.append({"invariant": name, "ok": bool(cond), "detail": detail})

    m = lambda fn, *a: ch.view("GapguardMarket", fn, *a)          # noqa: E731
    x = lambda fn, *a: ch.view("OpeningCross", fn, *a)            # noqa: E731
    market, cross, usdc = ch.addr["GapguardMarket"], ch.addr["OpeningCross"], ch.addr["MockUSDC"]

    # I1 USDC accounting
    lhs = ch.token(usdc, "balanceOf", market) + m("totalDebt") + m("totalPending") + m("badDebt") - m("totalSurplus")
    rhs = m("totalSupplied") - m("totalWithdrawn")
    ok("I1 usdc accounting", lhs == rhs, f"{lhs} == {rhs}")
    # I2 collateral held
    for t, a in ch.stocks.items():
        s = sum(m("collateralOf", w, a) for w in wallets)
        tc, bal = m("totalCollateral", a), ch.token(a, "balanceOf", market)
        ok(f"I2 collateral {t}", tc == s == bal, f"total {tc} = Σ users {s} = balance {bal}")
    # I3 borrowers and totals
    owes = {w.lower() for w in wallets if m("debtOf", w) + m("pendingOf", w) > 0}
    listed = {b.lower() for b in m("borrowers")}
    ok("I3 borrowers()", owes == listed, f"{len(owes)} owing, {len(listed)} listed")
    for tot, per in (("totalDebt", "debtOf"), ("totalPending", "pendingOf"), ("totalSurplus", "surplusOf")):
        s = sum(m(per, w) for w in wallets)
        ok(f"I3 {tot}", m(tot) == s, f"{m(tot)} == {s}")
    # I4
    bd = m("badDebt")
    ok("I4 bad debt never decreases", bd >= bad_debt_before, f"{bad_debt_before} → {bd}")
    # I5 open lots at the current venue
    venue = m("crossVenue").lower()
    lots = [m("lotOf", w, a) for w in wallets for a in ch.stocks.values()]
    open_ = [lt for lt in lots if int(lt["venue"], 16) != 0]
    ok("I5 lots at current venue", m("openLots") == len(open_) and all(lt["venue"].lower() == venue for lt in open_),
       f"openLots {m('openLots')}, open {len(open_)}")

    # X1–X5 over every cross of every window of this registry
    reg = lambda fn, *a: ch.view("BandRegistry", fn, *a)          # noqa: E731
    windows = [reg("windowAtIndex", i) for i in range(reg("windowCount"))]
    n_bids = x("nextBidId") - 1
    bids = [x("bidOf", i) for i in range(1, n_bids + 1)]
    held_u = 0
    held_q = {a: 0 for a in ch.stocks.values()}
    for w in windows:
        for t, a in ch.stocks.items():
            c = x("crossOf", a, w["closureId"])
            if not c["opened"]:
                continue
            xid = x("crossIdOf", w["closureId"], a)
            act = [b for b in bids if b["crossId"] == xid and b["status"] == ACTIVE]
            u = sum(b["budget"] for b in act) + c["claimedSpent"] - c["paidToLots"]
            q = c["supply"] - c["returnedToLots"] - c["claimedCollateral"]
            if c["swept"]:
                u -= c["claimedSpent"] - c["paidToLots"]
                q = 0
            held_u += u
            held_q[a] += q
            r = c["result"]
            tag = f"{t} {w['closureId']}"
            if X.PRO_RATA <= r["mode"] <= X.UNDER:
                ok(f"X4 prices {tag}", r["price"] >= c["reserve"] >= c["floor"] and r["sold"] <= c["supply"],
                   f"price {r['price']} ≥ reserve {c['reserve']} ≥ floor {c['floor']}, sold {r['sold']} ≤ {c['supply']}")
            n = x("lotCount", a, w["closureId"])
            uns = [i for i in range(n) if not x("lotAt", a, w["closureId"], i)["settled"]]
            if r["mode"] != 0:
                ok(f"X3 lots settled once {tag}", not uns and c["unsettledLots"] == 0, f"{n} lots, {len(uns)} unsettled")
            ticks: dict[int, list] = {}
            for b in bids:
                if b["crossId"] == xid and b["status"] != WITHDRAWN:
                    ticks.setdefault(b["tick"], []).append(b)
            for tk, bs in ticks.items():
                tb, tc = x("tickBudget", xid, tk), x("tickBidCount", xid, tk)
                exp_b = sum(b["budget"] for b in bs)          # forge X5: every bid not withdrawn
                ok(f"X5 tick aggregates {tag} tick {tk}", tb == exp_b and tc == len(bs),
                   f"budget {tb} == {exp_b}, count {tc} == {len(bs)}")
    ok("X1 cross USDC held", ch.token(usdc, "balanceOf", cross) == held_u,
       f"{ch.token(usdc, 'balanceOf', cross)} == {held_u}")
    for t, a in ch.stocks.items():
        ok(f"X2 cross {t} held", ch.token(a, "balanceOf", cross) == held_q[a],
           f"{ch.token(a, 'balanceOf', cross)} == {held_q[a]}")
    return res
