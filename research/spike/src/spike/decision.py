"""§6 decision rule (pre-registered, D-003). Pure."""
from __future__ import annotations


def A_i(exposure_rows, min_share: float = 0.005, min_tickers: int = 2) -> dict:
    """(i) at H=1.05 or H=1.10, d >= d_bad in >= 0.5% of closures for >= 2 tickers."""
    out = {}
    for H in (1.05, 1.10):
        tick = sorted(r["ticker"] for r in exposure_rows if abs(r["H"] - H) < 1e-9 and r["share_bad"] >= min_share)
        out[H] = tick
    return {"holds": any(len(v) >= min_tickers for v in out.values()), "tickers_by_H": out}


def A_ii(stalled_250k_sunday: dict[str, bool], share_liq_105: dict[str, float], min_tokens: int = 3, min_share: float = 0.02) -> dict:
    """(ii) >=3 tokens with the $250k sale stalled at the Sunday 19:55 ET block AND d>=d_liq(1.05) in >=2% of closures."""
    tok = sorted(t for t, s in stalled_250k_sunday.items() if s and share_liq_105.get(t, 0) >= min_share)
    return {"holds": len(tok) >= min_tokens, "tokens": tok}


def verdict(A_i: bool, A_ii: bool, corr: float, n: int) -> dict:
    A = bool(A_i or A_ii)
    B = bool(corr >= 0.7 and n >= 30)
    if n < 30:
        v = "INCONCLUSIVE"
    elif A and B:
        v = "GO"
    elif B and not A:
        v = "REFRAME"
    elif corr < 0.5:
        v = "RETHINK"
    else:
        v = "DISCUSS"
    return {"verdict": v, "A": A, "B": B, "A_i": A_i, "A_ii": A_ii, "corr": corr, "n": n}
