"""The comparable shape (E4). `project(prediction)` and `observe(chain)` produce the same keys, so compare.diff is a
plain exact diff. Observed values come from the run's own transaction receipts (events) and view calls; nothing
observed is read from the prediction except the order to put records in (which is checked, not assumed).

Fields:
  seed[who]          amount, debt, hf                 positionOf / healthFactor after Seed (at the anchor)
  bands[T][cp]       anchor, lo, hi, fallbackLo, mode BandUpdated (CRE band at each checkpoint)
  riskMode           borrowPrice, riskHf, reverted    oracle.quote; revert data HealthFactorBelowOne(hf); receipt
  frozenBid          floor, price, budget, withdrawn  CrossOpened(TSLA).floor, BidPlaced, BidWithdrawn
  crosses[T]         supply, lots[who, repay, seized, protocolFee]                    LotEnlisted
                     (supply > 0) floor, tickSize, reserve, mode, price, sold, raised  CrossOpened, Cleared
                     bids[bidder, tick, price, budget, collateral, spent, refund]     BidPlaced, Claimed
                     settlements[who, sold, proceeds, returned, paid, unpaid, surplus] LotSettled, Settled
                     usdcDust, collateralDust                                         DustSwept
  fallback[]         who, asset, repay, seized, toLiquidator, protocolFee, bonus     Liquidated (normal path)
  surplusPaid[who]   SurplusWithdrawn
  final[who]         collateral, debt                 positionOf after the run
  badDebt            market.badDebt() − badDebt before the run
"""
from __future__ import annotations

from gapguard.demo import chain as CH
from gapguard.replay import cross as X

CP = ("freeze", "mid", "late", "resume")


def _low(a: str) -> str:
    return a.lower()


def project(p: dict) -> dict:
    out = {
        "seed": {_low(s["who"]): {"amount": s["amount"], "debt": s["debt"], "hf": s["hf"]} for s in p["seed"]},
        "bands": {t: {k: {f: b[f] for f in ("anchor", "lo", "hi", "fallbackLo", "mode")} for k, b in bd.items()}
                  for t, bd in p["bands"].items()},
        "riskMode": {"borrowPrice": p["riskMode"]["borrowPrice"], "riskHf": p["riskMode"]["riskHf"], "reverted": True},
        "frozenBid": {"floor": p["crosses"]["TSLA"]["floor"], "price": p["frozenBid"]["price"],
                      "budget": p["frozenBid"]["budget"], "withdrawn": True},
        "crosses": {},
        "fallback": [{"who": _low(f["who"]), "asset": f["asset"], "repay": f["repay"], "seized": f["seized"],
                      "toLiquidator": f["toLiquidator"], "protocolFee": f["protocolFee"], "bonus": f["bonus"]}
                     for f in p["fallback"]],
        "surplusPaid": {},
        "final": {_low(w): {"collateral": f["collateral"], "debt": f["debt"]} for w, f in p["final"].items()},
        "badDebt": p["badDebt"],
    }
    for t, c in p["crosses"].items():
        x = {"supply": c["supply"], "lots": [{"who": _low(lt["who"]), "repay": lt["repay"], "seized": lt["seized"],
                                              "protocolFee": lt["protocolFee"]} for lt in c["lots"]]}
        if c["supply"]:
            x.update(floor=c["floor"], tickSize=c["tickSize"], reserve=c["reserve"], mode=c["mode"], price=c["price"],
                     sold=c["sold"], raised=c["raised"],
                     bids=[{"bidder": _low(b["bidder"]), "tick": b["tick"], "price": b["price"], "budget": b["budget"],
                            "collateral": b["collateral"], "spent": b["spent"], "refund": b["refund"]} for b in c["bids"]],
                     settlements=[{"who": _low(lt["who"]), "sold": lt["sold"], "proceeds": lt["proceeds"],
                                   "returned": lt["returned"], "paid": lt["paid"], "unpaid": lt["unpaid"],
                                   "surplus": lt["surplus"]} for lt in c["lots"]],
                     usdcDust=c["usdcDust"], collateralDust=c["collateralDust"])
        out["crosses"][t] = x
        for lt in c["lots"]:
            if lt.get("surplus"):
                out["surplusPaid"][_low(lt["who"])] = out["surplusPaid"].get(_low(lt["who"]), 0) + lt["surplus"]
    return out


class Chain:
    """Addresses and ABIs of one deployment."""

    def __init__(self, rpc: CH.Rpc, dep: dict):
        self.rpc = rpc
        c = {n: v["address"] for n, v in dep["contracts"].items()}
        self.addr = c
        self.stocks = {t: a for t, a in dep["stocks"].items()}
        self.asset_ticker = {a.lower(): t for t, a in self.stocks.items()}
        self.abi = {"BandRegistry": CH.Abi.load("BandRegistry"), "GapguardMarket": CH.Abi.load("GapguardMarket"),
                    "OpeningCross": CH.Abi.load("OpeningCross"), "GapguardOracle": CH.Abi.load("GapguardOracle"),
                    "CrossKeeper": CH.Abi.load("CrossKeeper"), "MockUSDC": CH.Abi.load("MockUSDC"),
                    "ERC20": CH.Abi.load("IERC20")}
        self.by_addr = {c["BandRegistry"].lower(): "BandRegistry", c["GapguardMarket"].lower(): "GapguardMarket",
                        c["OpeningCross"].lower(): "OpeningCross", c["CrossKeeper"].lower(): "CrossKeeper"}

    def view(self, contract: str, fn: str, *args, at: str | None = None, frm: str | None = None):
        a = self.addr.get(contract) or at
        return self.abi[contract if contract in self.abi else "ERC20"].ret(
            fn, self.rpc.eth_call(a, self.abi[contract if contract in self.abi else "ERC20"].call(fn, *args), frm))

    def token(self, address: str, fn: str, *args):
        e = self.abi["ERC20"]
        return e.ret(fn, self.rpc.eth_call(address, e.call(fn, *args)))

    def decode(self, logs: list[dict]) -> list[dict]:
        out = []
        for lg in logs:
            name = self.by_addr.get(lg["address"].lower())
            if name is None:
                continue
            d = self.abi[name].decode_log(lg)
            if d is not None:
                d["contract"] = name
                out.append(d)
        return out


def lots(ch: Chain, events: list[dict]) -> dict[str, list[dict]]:
    """LotEnlisted per asset, in lot order (the ENLIST check, before any clearing)."""
    xt = {e["crossId"]: ch.asset_ticker[e["asset"]] for e in events if e["event"] == "CrossOpened"}
    out = {t: [] for t in ("TSLA", "AMZN")}
    for e in sorted((e for e in events if e["event"] == "LotEnlisted"), key=lambda e: (xt[e["crossId"]], e["lotIndex"])):
        out[xt[e["crossId"]]].append({"who": e["user"], "repay": e["repay"], "seized": e["seized"],
                                      "protocolFee": e["protocolFee"]})
    return out


def observe(ch: Chain, events: list[dict], ctx: dict) -> dict:
    """events: decoded logs of this run, in chain order. ctx: seed views, riskMode views, closureId, wallets order,
    final views, badDebt before/after (collected by the runner)."""
    cid = ctx["closureId"]
    ev = [e for e in events if e.get("closureId", cid) == cid or e["event"] in (
        "BidPlaced", "BidWithdrawn", "Claimed", "LotSettled", "LotEnlisted", "Cleared", "DustSwept", "Liquidated",
        "SurplusWithdrawn")]
    by = lambda n: [e for e in ev if e["event"] == n]                                     # noqa: E731
    out = {"seed": ctx["seed"], "bands": {}, "riskMode": ctx["riskMode"], "frozenBid": {}, "crosses": {},
           "fallback": [], "surplusPaid": {}, "final": ctx["final"], "badDebt": ctx["badDebtAfter"] - ctx["badDebtBefore"]}
    for e in by("BandUpdated"):
        t = ch.asset_ticker[e["asset"]]
        out["bands"].setdefault(t, {})[CP[e["checkpoint"]]] = {
            "anchor": e["anchor"], "lo": e["lo"], "hi": e["hi"], "fallbackLo": e["fallbackLo"], "mode": e["mode"]}
    opened = {e["crossId"]: e for e in by("CrossOpened")}
    cross_ticker = {cid_: ch.asset_ticker[e["asset"]] for cid_, e in opened.items()}
    placed = {e["bidId"]: e for e in by("BidPlaced")}
    withdrawn = {e["bidId"] for e in by("BidWithdrawn")}
    claimed = {e["bidId"]: e for e in by("Claimed")}
    fb = [b for i, b in placed.items() if i in withdrawn]
    if fb:
        b = fb[0]
        out["frozenBid"] = {"floor": opened[b["crossId"]]["floor"], "price": b["price"], "budget": b["budget"],
                            "withdrawn": True}
    settled_m = {}
    for e in by("Settled"):
        settled_m[(e["user"], ch.asset_ticker[e["asset"]])] = e
    for t in ("TSLA", "AMZN"):
        xid = next((k for k, v in cross_ticker.items() if v == t), None)
        lots = [e for e in by("LotEnlisted") if e["crossId"] == xid] if xid else []
        x = {"supply": sum(e["seized"] for e in lots),
             "lots": [{"who": e["user"], "repay": e["repay"], "seized": e["seized"], "protocolFee": e["protocolFee"]}
                      for e in sorted(lots, key=lambda e: e["lotIndex"])]}
        if x["supply"]:
            o = opened[xid]
            cl = next(e for e in by("Cleared") if e["crossId"] == xid)
            r = cl["result"]
            bids = [b for i, b in sorted(placed.items()) if b["crossId"] == xid and i not in withdrawn]
            ls = {e["user"]: e for e in by("LotSettled") if e["crossId"] == xid}
            dust = next((e for e in by("DustSwept") if e["crossId"] == xid), None)
            x.update(floor=o["floor"], tickSize=o["tickSize"], reserve=cl["reserve"], mode=r["mode"], price=r["price"],
                     sold=r["sold"], raised=r["raised"],
                     bids=sorted([{"bidder": b["bidder"], "tick": b["tick"], "price": b["price"], "budget": b["budget"],
                                   "collateral": claimed[b["bidId"]]["collateral"] if b["bidId"] in claimed else None,
                                   "spent": claimed[b["bidId"]]["spent"] if b["bidId"] in claimed else None,
                                   "refund": claimed[b["bidId"]]["refund"] if b["bidId"] in claimed else None}
                                  for b in bids], key=lambda b: -b["tick"]),
                     settlements=[{"who": lt["who"], "sold": ls[lt["who"]]["sold"], "proceeds": ls[lt["who"]]["proceeds"],
                                   "returned": ls[lt["who"]]["returned"],
                                   "paid": settled_m[(lt["who"], t)]["repaid"], "unpaid": settled_m[(lt["who"], t)]["unpaid"],
                                   "surplus": settled_m[(lt["who"], t)]["surplus"]} for lt in x["lots"]],
                     usdcDust=dust["usdc"] if dust else None, collateralDust=dust["collateral"] if dust else None)
        out["crosses"][t] = x
    for e in by("Liquidated"):
        out["fallback"].append({"who": e["user"], "asset": ch.asset_ticker[e["asset"]], "repay": e["repay"],
                                "seized": e["seized"], "toLiquidator": e["toLiquidator"],
                                "protocolFee": e["protocolFee"], "bonus": e["liquidationBonus"]})
    for e in by("SurplusWithdrawn"):
        out["surplusPaid"][e["user"]] = out["surplusPaid"].get(e["user"], 0) + e["amount"]
    return out


def mode_name(m: int) -> str:
    return {X.NO_SUPPLY: "NO_SUPPLY", X.NO_DEMAND: "NO_DEMAND"}.get(m, str(m))
