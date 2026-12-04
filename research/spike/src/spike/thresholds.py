"""Pure §4 definitions and S2 exposure."""
from __future__ import annotations

import numpy as np
import pandas as pd


EPS = 1e-12


def d_liq(H: float) -> float:
    return 1 - 1 / H


def d_bad(H: float, c: float, b: float) -> float:
    return 1 - c * (1 + b) / H


def loss(d: float, H: float, c: float, b: float) -> float:
    return max(0.0, 1 - (1 - d) * H / (c * (1 + b)))


def lif(lltv: float) -> float:
    return min(1.15, 1 / (0.3 * lltv + 0.7))


def stalled(slippage: float, b: float, kappa: float = 0.005) -> bool:
    return bool(slippage > b - kappa)


def drop(g):
    return np.maximum(0.0, -np.asarray(g, dtype=float))


def exposure(gaps: pd.DataFrame, cb: dict[str, tuple[float, float]], H_grid) -> pd.DataFrame:
    rows = []
    for t, d in gaps.groupby("ticker"):
        if t not in cb:
            continue
        c, b = cb[t]
        dd = drop(d.g)
        for H in H_grid:
            # EPS only absorbs float error at the boundary (e.g. 1-0.7*1.05/1.05 = 0.30000000000000004)
            liq = dd >= d_liq(H) - EPS
            bad = dd >= d_bad(H, c, b) - EPS
            losses = [loss(x, H, c, b) for x in dd[bad]]
            rows.append(dict(ticker=t, H=H, c=c, b=b, n=len(dd), d_liq=d_liq(H), d_bad=d_bad(H, c, b),
                             n_liq=int(liq.sum()), share_liq=float(liq.mean()), n_bad=int(bad.sum()),
                             share_bad=float(bad.mean()), mean_loss_bad=float(np.mean(losses)) if losses else 0.0))
    return pd.DataFrame(rows)


def basket(gaps: pd.DataFrame, cb: dict[str, tuple[float, float]], H: float, tickers: list[str]) -> dict:
    """Equal value-weight basket of `tickers` at H; c and b are the simple means (equal value weights)."""
    c = float(np.mean([cb[t][0] for t in tickers]))
    b = float(np.mean([cb[t][1] for t in tickers]))
    g = gaps[gaps.ticker.isin(tickers)].pivot_table(index="closure_id", columns="ticker", values="g")
    g = g.dropna()
    gb = g.mean(axis=1)
    L = gb.apply(lambda x: loss(max(0.0, -x), H, c, b))
    worst = L.idxmax() if L.max() > 0 else gb.idxmin()   # no loss anywhere -> report the worst basket gap
    return dict(closure_id=worst, worst_g_basket=float(gb.min()), d_bad_basket=d_bad(H, c, b), d_liq=d_liq(H), g_basket=float(gb[worst]), loss=float(L[worst]), c=c, b=b, H=H,
                n_closures=int(len(g)), n_loss=int((L > 0).sum()))
