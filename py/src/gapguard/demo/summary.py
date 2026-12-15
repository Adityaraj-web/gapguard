"""Text for predictions and run summaries. Every "expected" line is rendered from the predictor's output (F2); nothing
here states an outcome of its own. Every summary starts with the E5 label."""
from __future__ import annotations

from gapguard.demo import scenario as SC
from gapguard.replay import cross as X

MODE = {X.NO_SUPPLY: "NO_SUPPLY", X.NO_DEMAND: "NO_DEMAND (nothing sold)", X.PRO_RATA: "PRO_RATA", X.BETWEEN: "BETWEEN",
        X.EXACT: "EXACT", X.UNDER: "UNDER (all supply sold below demand)", X.EXPIRED: "EXPIRED",
        X.NOT_REOPENED: "NOT_REOPENED"}


def usd8(p: int) -> str:
    return f"${p / 1e8:,.4f}"


def usdc(u: int) -> str:
    return f"{u / 1e6:,.6f} USDC"


def tok(q: int) -> str:
    return f"{q / 1e18:.18f}".rstrip("0").rstrip(".")


def expected_text(p: dict, header: str = "expected (predictor, F08 code)") -> str:
    L = [f"[{SC.LABEL}]", f"scenario {p['scenario']} ({p['closure_id']}, {p['kind']}): {header}"]
    for t, x in p["prices"].items():
        L.append(f"  {t}: anchor {x['anchor']} → resume {x['resume']} ({x['move_kind']} {x['move'] * 100:+.4f} %)")
    rm = p["riskMode"]
    L.append(f"  risk mode: tb borrow {usdc(rm['borrow'])} at band borrow price {rm['borrowPrice']} → riskHf "
             f"{rm['riskHf']} < 1e18 ⇒ {rm['expect']} (HF at the frozen anchor would be {rm['hfAtAnchor']})")
    fb = p["frozenBid"]
    L.append(f"  FROZEN: bid1 bids {usdc(fb['budget'])} on TSLA at the floor {fb['price']} and withdraws it")
    for t, c in p["crosses"].items():
        L.append(f"  {t} cross: floor {c['floor']} (first band lo {c['lo']}), tick {c['tickSize']}, reserve "
                 f"{c['reserve']}, resume {c['resume']}; resume − floor = {c['resume'] - c['floor']} "
                 f"({c['floorMarginBps']:+.2f} bps of the anchor){' → FLOOR-BLOCKED' if c['floorBlocked'] else ''}")
        if not c["supply"]:
            L.append(f"    no lots (no {t} position under HF 1 at the resume price)")
            continue
        L.append(f"    {len(c['lots'])} lot(s), supply {tok(c['supply'])}; {len(c['bids'])} demand bid(s); "
                 f"mode {MODE.get(c['mode'], c['mode'])}; price {c['price']}; sold {tok(c['sold'])}; "
                 f"raised {usdc(c['raised'])}")
        for lot in c["lots"]:
            L.append(f"    lot {lot['role']}: repay {lot['repay']} seized {lot['seized']} → sold {lot['sold']} "
                     f"proceeds {lot['proceeds']} returned {lot['returned']} paid {lot['paid']} unpaid {lot['unpaid']} "
                     f"surplus {lot['surplus']}")
        for b in c["bids"]:
            L.append(f"    bid {b['role']} tick {b['tick']} price {b['price']} budget {b['budget']} → collateral "
                     f"{b['collateral']} spent {b['spent']} refund {b['refund']}")
    for f in p["fallback"]:
        L.append(f"  after crossEndsAt: bid2 liquidates {f['role']} {f['asset']}: repay {f['repay']} seized "
                 f"{f['seized']} (fee {f['protocolFee']})")
    s = p["summary"]
    L.append(f"  totals: lots {s['lots']}, assets filled {s['assets_filled']}, surplus {usdc(s['surplus_total'])} to "
             f"{s['surplus_borrowers']} borrower(s), fallback calls {s['fallback_calls']}, bad debt {p['badDebt']}, "
             f"positions under HF 1 after {s['hf_below_one_after']}")
    return "\n".join(L)
