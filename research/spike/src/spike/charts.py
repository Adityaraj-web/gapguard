"""The four F01 charts. Each carries a title, axis units, data source and date range."""
from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from spike import config, results, thresholds, timeutil  # noqa: E402

COLORS = ["#2a6fdb", "#e0663b", "#2b9e74", "#9b59b6", "#c9a227", "#d64570", "#555555"]


def _foot(fig, text):
    fig.text(0.01, 0.005, text, fontsize=7, color="#555", ha="left", va="bottom")


def chart1():
    g = pd.read_csv(config.DATA / "gaps.csv")
    s2 = results.load("s2") or {}
    cb = {k: tuple(v) for k, v in (s2.get("cb") or {}).items()}
    fig, axes = plt.subplots(2, 4, figsize=(15, 7), sharey=False)
    for ax, t in zip(axes.flat, config.TICKERS):
        d = g[g.ticker == t].g * 100
        ax.hist(d, bins=np.arange(-40, 36, 1), color="#2a6fdb", alpha=.85)
        ax.set_yscale("log")
        c, b = cb.get(t, (config.PUBLISHED_CF.get(t, .7), .05))
        ax.axvline(-thresholds.d_liq(1.05) * 100, color="#e0663b", ls="--", lw=1, label="−d_liq(1.05)")
        ax.axvline(-thresholds.d_bad(1.05, c, b) * 100, color="#b0001e", ls="-", lw=1.2, label=f"−d_bad(1.05, c={c:.2f}, b={b:.3f})")
        ax.set_title(f"{t}  (n={len(d)}, min {d.min():.1f}%)", fontsize=10)
        ax.set_xlabel("closure gap g (%)")
        ax.set_ylabel("closures (log)")
        ax.legend(fontsize=6)
    axes.flat[-1].axis("off")
    fig.suptitle(f"Chart 1 — Closure gaps g = Open(d_next)/Close(d_prev) − 1, {g.d_prev.min()} → {g.d_next.max()}")
    _foot(fig, f"Source: Yahoo Finance daily OHLC (auto_adjust=False). c, b: {s2.get('cb_source', 'n/a')}.")
    fig.tight_layout(rect=(0, .02, 1, .96))
    fig.savefig(config.CHARTS / "01_gap_hist.png", dpi=120)
    plt.close(fig)


def chart2():
    d = pd.read_csv(config.DATA / "hl_closures.csv")
    s5 = results.load("s5") or {}
    fig, ax = plt.subplots(figsize=(8, 7))
    for col, (t, x) in zip(COLORS, d.groupby("ticker")):
        ax.scatter(x.r_hl * 100, x.g * 100, s=18, color=col, label=t, alpha=.8)
    lim = max(abs(d.r_hl).max(), abs(d.g).max()) * 105
    ax.plot([-lim, lim], [-lim, lim], color="#999", lw=1, ls=":", label="y = x")
    p = [m for m in s5.get("metrics", []) if m["scope"] == "pooled"][0]
    xs = np.linspace(-lim, lim, 10)
    ax.plot(xs, p["alpha"] * 100 + p["beta"] * xs, color="#b0001e", lw=1.2, label=f"OLS: g = {p['alpha']:.4f} + {p['beta']:.2f}·r_hl")
    ax.set_xlim(-lim, lim); ax.set_ylim(-lim, lim)
    ax.set_xlabel("HIP-3 signal r_hl = HL_resume / HL_close − 1 (%)")
    ax.set_ylabel("closure gap g (%)")
    ax.set_title(f"Chart 2 — HIP-3 weekend signal vs reopen gap\npooled Pearson = {p['pearson']:.3f}, pairs = {p['n']}, closures n = {s5['n_closures']}")
    ax.legend(fontsize=8)
    cl = sorted(d.closure_id)
    _foot(fig, f"Source: Hyperliquid candleSnapshot (xyz dex, 1h else 4h) + Yahoo daily. Closures {cl[0][:10]} → {cl[-1][-10:]}.")
    fig.tight_layout(rect=(0, .03, 1, 1))
    fig.savefig(config.CHARTS / "02_signal_scatter.png", dpi=120)
    plt.close(fig)


def chart3():
    d = pd.read_csv(config.DATA / "exit_depth_best.csv")
    d = d[d.point == "sunday_1955_ET"]
    fig, ax = plt.subplots(figsize=(9, 6))
    for col, (t, x) in zip(COLORS, d.groupby("token")):
        x = x.sort_values("size_usd")
        ax.plot(x.size_usd / 1000, x.slippage * 100, marker="o", color=col, label=t)
    b = d.b.max()
    ax.axhline(b * 100, color="#b0001e", lw=1.2, label=f"b = {b:.3f}")
    ax.axhline((b - config.KAPPA) * 100, color="#e0663b", lw=1, ls="--", label=f"b − κ (stalled above)")
    ax.set_xscale("log")
    ax.set_yscale("symlog", linthresh=1)
    ax.set_xlabel("sell size (USD thousands, log)")
    ax.set_ylabel("slippage vs $100 quote (%)")
    blk, ts = int(d.block.iloc[0]), d.block_ts.iloc[0]
    ax.set_title(f"Chart 3 — Exit depth at the Sunday 19:55 ET block (best single venue per size)")
    ax.legend(fontsize=8)
    _foot(fig, f"Source: eth_call quotes on Uniswap v3/v4 and Aerodrome classic/Slipstream, Base block {blk} ({ts}).")
    fig.tight_layout(rect=(0, .03, 1, 1))
    fig.savefig(config.CHARTS / "03_exit_depth.png", dpi=120)
    plt.close(fig)


def chart4():
    d = pd.read_csv(config.DATA / "oracle_freeze.csv", parse_dates=["ts", "updatedAt"])
    cls = list(dict.fromkeys(d.closure_id))
    fig, axes = plt.subplots(len(cls), 1, figsize=(12, 3.4 * len(cls)))
    axes = np.atleast_1d(axes)
    for ax, cid in zip(axes, cls):
        x = d[d.closure_id == cid]
        c = timeutil.Closure.from_id(cid)
        e0, e1 = timeutil.expected_freeze(c)
        ax.axvspan(e0, e1, color="#f2d7d5", alpha=.6, label="expected freeze (20:00 ET → 20:00 ET)")
        for col, (t, y) in zip(COLORS, x.groupby("token")):
            base = y.answer.iloc[0]
            ax.step(y.ts, (y.answer / base - 1) * 100, where="post", color=col, label=t, lw=1.2)
        ax.axvline(e0, color="#b0001e", lw=.8); ax.axvline(e1, color="#b0001e", lw=.8)
        ax.set_title(f"{cid} ({c.type})", fontsize=10)
        ax.set_ylabel("oracle answer vs first sample (%)")
        ax.set_xlabel("time (UTC)")
        ax.legend(fontsize=7, ncol=4)
    fig.suptitle(f"Chart 4 — Aave V4 c-token price sources across closures (hourly archive reads)")
    _foot(fig, f"Source: latestRoundData() of each AaveOracle reserve source on Base, blocks {d.block.min()}–{d.block.max()}.")
    fig.tight_layout(rect=(0, .02, 1, .97))
    fig.savefig(config.CHARTS / "04_oracle_freeze.png", dpi=120)
    plt.close(fig)


def all_charts():
    config.CHARTS.mkdir(exist_ok=True)
    for f, need in ((chart1, "gaps.csv"), (chart2, "hl_closures.csv"), (chart3, "exit_depth_best.csv"), (chart4, "oracle_freeze.csv")):
        if (config.DATA / need).exists():
            f()
