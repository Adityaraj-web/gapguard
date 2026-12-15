"""Synthetic fixtures for F08 (tests and the B8 timing run): position books with a realistic shape, and a small
dataset object with the fields the replay reads. Nothing here reads real positions."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from gapguard.replay.inputs import TICKERS, Book

PRICES = (339_64321883, 253_01999999, 269_58662782, 688_18587968, 441_79749638, 127_97880785, 350_40999999)
CFS = (7800, 7300, 7600, 6500, 7900, 7000, 6500)


def book(name: str = "synthetic", n: int = 618, seed: int = 0, prices=PRICES, usdc_px: int = 99_993_439,
         spcx_px: int = 144_33800000) -> Book:
    """n positions: 1–4 collaterals each, $100–$2M collateral (log-uniform), 65 % borrowing at HF 1.0–3.0 skewed to
    the low end, 15 % with SPCX. Deterministic in seed."""
    rng = np.random.default_rng(seed)
    keys, amts, debts, spcx = [], [], [], []
    for i in range(n):
        k = int(rng.integers(1, 5))
        toks = rng.choice(len(TICKERS), size=k, replace=False)
        usd = float(np.exp(rng.uniform(np.log(100), np.log(2e6))))
        w = rng.dirichlet(np.ones(k))
        a = [0] * len(TICKERS)
        for t, wt in zip(toks, w):
            a[int(t)] = int(usd * wt / (prices[int(t)] / 1e8) * 1e8)
        s = int(usd * 0.1 / (spcx_px / 1e8) * 1e8) if rng.random() < 0.15 else 0
        weighted = sum(a[j] * prices[j] * CFS[j] for j in range(len(TICKERS))) + s * spcx_px * 5500
        d = 0
        if rng.random() < 0.65:
            hf = 1.0 + 2.0 * rng.beta(1.2, 4.0) + 1e-3
            d = int(weighted / (1e6 * usdc_px) / hf)
        keys.append(f"{seed:02d}{i:014x}")
        amts.append(tuple(a))
        debts.append(d)
        spcx.append(s)
    return Book(name, "synthetic", 0, tuple(keys), tuple(amts), tuple(debts), tuple(spcx), tuple(prices), usdc_px,
                spcx_px)


@dataclass
class SynthDS:
    gaps: pd.DataFrame
    signals: pd.DataFrame
    closures: pd.DataFrame
    oracle_reopen: pd.DataFrame
    dex_weekend: pd.DataFrame
    manifest_sha256: str = "synthetic"


def dataset(n_closures: int = 40, n_signal: int = 12, seed: int = 1) -> SynthDS:
    rng = np.random.default_rng(seed)
    ids = [f"2015-01-{i:03d}_x" for i in range(n_closures - 1)] + ["2026-12-11_2026-12-14"]
    sig = {t: s for t, s in zip(TICKERS, (0.014, 0.013, 0.012, 0.013, 0.011, 0.024, 0.026))}
    g_rows, s_rows = [], []
    for c in ids:
        for t in TICKERS:
            g = float(rng.standard_t(4) * sig[t] / 1.4)
            if c == ids[min(5, len(ids) - 2)]:
                g = -0.25                                  # one crash closure: liquidations in every test run
            g_rows.append({"ticker": t, "closure_id": c, "type": "WEEKEND", "g": g})
    for c in ids[-n_signal:]:
        for t in TICKERS:
            g = next(r["g"] for r in g_rows if r["closure_id"] == c and r["ticker"] == t)
            for k in ("freeze", "mid", "late", "resume"):
                s_rows.append({"ticker": t, "closure_id": c, "type": "WEEKEND", "res": "", "checkpoint": k,
                               "r_k": g / 2 + float(rng.normal(0, 0.003)), "g": g})
    closures = pd.DataFrame({"closure_id": ids, "type": "WEEKEND"})
    return SynthDS(pd.DataFrame(g_rows), pd.DataFrame(s_rows), closures,
                   pd.DataFrame(columns=["closure_id", "ticker", "pre_answer", "post_answer"]),
                   pd.DataFrame(columns=["closure_id", "ticker", "checkpoint", "dex_price"]))
