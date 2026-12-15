"""Gas per step and per wallet (E6), the funding budget with a 3× margin (F4), and the preflight that stops before a
step whose estimate exceeds a sender's balance. Robinhood Chain testnet is an Arbitrum Orbit chain; F09 D3 measured
an L1 surcharge of 0 (eth_estimateGas of a plain transfer = 21,000), so Anvil gas units carry over; the live gas
price is read at the time of use."""
from __future__ import annotations

MARGIN = 3


class Short(RuntimeError):
    pass


def per_wallet(steps: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for s in steps:
        for t in s["txs"]:
            out[t["from"].lower()] = out.get(t["from"].lower(), 0) + t["gasUsed"]
    return out


def per_step(steps: list[dict]) -> list[dict]:
    out = []
    for s in steps:
        by: dict[str, int] = {}
        for t in s["txs"]:
            by[t["from"].lower()] = by.get(t["from"].lower(), 0) + t["gasUsed"]
        out.append({"step": s["step"], "txs": len(s["txs"]), "gas": sum(by.values()), "by_wallet": by})
    return out


def budget(wallet_gas: dict[str, int], gas_price: int, margin: int = MARGIN) -> dict[str, int]:
    return {w: g * gas_price * margin for w, g in wallet_gas.items()}


def covers(b: dict[str, int], deployer_balance: int) -> dict:
    need = sum(b.values())
    return {"need_wei": need, "have_wei": deployer_balance, "ok": deployer_balance >= need,
            "spare_wei": deployer_balance - need}


def preflight(step: str, est_gas: dict[str, int], gas_price: int, balances: dict[str, int], factor: float = 1.3) -> None:
    """est_gas: per sender, from the Anvil run of the same step. forge's default multiplier is 130 %."""
    short = []
    for w, g in est_gas.items():
        need = int(g * gas_price * factor)
        have = balances.get(w, balances.get(w.lower(), 0))
        if have < need:
            short.append(f"{w} needs {need} wei, holds {have}")
    if short:
        raise Short(f"stop before step {step}: " + "; ".join(short) + " (fund with `gg demo fund`)")
