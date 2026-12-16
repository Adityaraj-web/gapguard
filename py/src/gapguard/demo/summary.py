"""Text for predictions and run summaries. Every "expected" line is rendered from the predictor's output (F2); nothing
here states an outcome of its own. Every summary starts with the E5 label."""
from __future__ import annotations

from gapguard.demo import scenario as SC
from gapguard.replay import cross as X

MODE = {X.NO_SUPPLY: "NO_SUPPLY", X.NO_DEMAND: "NO_DEMAND (nothing sold)", X.PRO_RATA: "PRO_RATA", X.BETWEEN: "BETWEEN",
        X.EXACT: "EXACT", X.UNDER: "UNDER (all supply sold below demand)", X.EXPIRED: "EXPIRED",
        X.NOT_REOPENED: "NOT_REOPENED"}


def dec(q: int, decimals: int, group: bool = False) -> str:
    """Exact (whole, fraction) text of an integer amount, no float: dec(1064961610233482096, 18) = ("1", "064961610233482096")."""
    sign, q = ("-" if q < 0 else ""), abs(int(q))
    whole, frac = divmod(q, 10 ** decimals)
    return f"{sign}{whole:,}" if group else f"{sign}{whole}", f"{frac:0{decimals}d}"


def usd8(p: int) -> str:
    w, f = dec(p, 8, group=True)
    return f"${w}.{f}"


def usdc(u: int) -> str:
    w, f = dec(u, 6, group=True)
    return f"{w}.{f} USDC"


def tok(q: int) -> str:
    w, f = dec(q, 18)
    f = f.rstrip("0")
    return f"{w}.{f}" if f else w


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


def run_summary(pred: dict, obs: dict, diffs: list, inv: list, gas: dict, mode: str, network: str, w: dict,
                txs: list, explorer: str | None) -> str:
    """summary.md for one run. Expected lines come from the predictor (F2); observed lines from the chain."""
    from gapguard.demo import scenario as SCN
    s = SCN.load(pred["scenario"])
    L = [f"# Demo run: {pred['scenario']} ({pred['closure_id']})", "", f"**{SC.LABEL}**", "",
         f"- mode: {'dry run, Anvil fork of 46630 at 127.0.0.1 (no key, no broadcast to a remote RPC)' if mode == 'dry' else 'Robinhood Chain testnet (46630)'}",
         f"- network: `{network}`; demo window {w['closureId']}: freezeStart {w['freezeStart']}, resumeAt {w['resumeAt']}, "
         f"crossEndsAt {w['crossEndsAt']}",
         f"- scenario kind: {s['kind']}; sources: " + "; ".join(f"{k}: {v}" for k, v in s["sources"].items()), ""]
    for n in s.get("notes", []):
        L.append(f"> {n}")
    L += ["", "## Expected (predictor, F08 code, before the run)", "```", expected_text(pred), "```", "",
          "## Observed on chain"]
    rm = obs["riskMode"]
    L.append(f"- risk mode: tb's borrow reverted with `HealthFactorBelowOne({rm.get('riskHf')})` at borrow price "
             f"{rm.get('borrowPrice')} (transaction reverted: {rm.get('reverted')})")
    fb = obs["frozenBid"]
    if fb:
        L.append(f"- FROZEN: bid at {fb['price']} for {usdc(fb['budget'])} placed and withdrawn (TSLA floor {fb['floor']})")
    for t, c in obs["crosses"].items():
        if not c["supply"]:
            L.append(f"- {t} cross: no lots")
            continue
        L.append(f"- {t} cross: {len(c['lots'])} lot(s), supply {tok(c['supply'])}; mode {MODE.get(c['mode'], c['mode'])}, "
                 f"price {c['price']}, sold {tok(c['sold'])}, raised {usdc(c['raised'])}; dust {c['usdcDust']} USDC units, "
                 f"{c['collateralDust']} collateral units")
        for st in c["settlements"]:
            L.append(f"  - lot {st['who']}: sold {st['sold']}, proceeds {st['proceeds']}, returned {st['returned']}, "
                     f"paid {st['paid']}, unpaid {st['unpaid']}, surplus {st['surplus']}")
    for f in obs["fallback"]:
        L.append(f"- after crossEndsAt, normal path: {f['who']} {f['asset']} repay {f['repay']} seized {f['seized']} "
                 f"fee {f['protocolFee']}")
    L.append(f"- surplus withdrawn: {sum(obs['surplusPaid'].values())} USDC units to {len(obs['surplusPaid'])} borrower(s); "
             f"bad debt added: {obs['badDebt']}")
    L += ["", "## Model ↔ chain (E4)",
          "EXACT: every compared field equal in integer units." if not diffs else
          f"**{len(diffs)} difference(s)** (run stopped):"]
    for d in diffs[:50]:
        L.append(f"- `{d['path']}`: predicted {d['predicted']}, observed {d['observed']}")
    L += ["", "## Invariants (read-only, F05 I1–I5, F06 X1–X5)", "", "| check | ok | detail |", "|---|---|---|"]
    for i in inv:
        L.append(f"| {i['invariant']} | {'yes' if i['ok'] else '**NO**'} | {i['detail']} |")
    L += ["", "## Gas (per step)", "", "| step | txs | gas |", "|---|---|---|"]
    for st in gas["steps"]:
        L.append(f"| {st['step']} | {st['txs']} | {st['gas']:,} |")
    L += ["", "## Gas (per wallet)", "", "| wallet | gas |", "|---|---|"]
    for r, g in sorted(gas["wallets"].items()):
        L.append(f"| {r} | {g:,} |")
    fee = gas.get("fee") or {}
    if "eth_gasPrice_wei" in fee:
        L += ["", f"Dry-run fee: tip = {fee['eth_gasPrice_wei']:,} wei, the live 46630 eth_gasPrice at block "
                  f"{fee['block']:,} (read-only); maxFee = fork base fee + tip."]
    if explorer:
        L += ["", "## Transactions", ""]
        for t in txs:
            L.append(f"- {t['step']}: [{t['hash'][:12]}…]({explorer.rstrip('/')}/tx/{t['hash']})"
                     f"{' (reverted, expected)' if t['status'] != 1 else ''}")
    return "\n".join(L) + "\n"
