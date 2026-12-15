"""Inputs of the replay, pinned by docs/specs/F08-plan.md §1: snapshots as integers, reserve and liquidation configs,
gaps, depth curves, the real weekends, the manifest pin and the ground-truth HF check (§2.2, B4, B7)."""
from __future__ import annotations

import json
import math
from dataclasses import replace, dataclass, field
from pathlib import Path

import pandas as pd

from gapguard import paths
from gapguard.replay import aavemath as AM
from gapguard.replay.depth import Curve

TICKERS = ("AAPL", "AMZN", "GOOGL", "META", "MSFT", "NVDA", "TSLA")
RESERVE_SYMBOLS = ("AAPLc", "AMZNc", "GOOGLc", "METAc", "MSFTc", "NVDAc", "TSLAc", "USDC", "SPCXc")
PINNED_MANIFEST = "1dc48c30909f188488902b597385aacb906c3fe4d8859bc5a8898325ab484aa6"
PRIMARY = "2026-12-12_freeze_69234122"
SENSITIVITY = ("2026-11-28_freeze_63186122", "2026-12-05_freeze_66210122")
# F05 D2 at Base block 65,944,386 (contracts/test/market/utils/AaveParams.sol L13–16; liquidation.json "config")
LIQ_CFG = AM.LiquidationConfig(1_240_000_000_000_000_000, 900_000_000_000_000_000, 9000)
SPCX = "SPCX"


class PinError(RuntimeError):
    pass


@dataclass(frozen=True)
class TokenCfg:
    ticker: str
    cf: int
    max_bonus: int
    fee: int


@dataclass(frozen=True)
class Market:
    tokens: tuple[TokenCfg, ...]          # the 7 tickers, TICKERS order
    cfg: AM.LiquidationConfig
    usdc_px: int
    spcx_px: int
    spcx_cf: int


@dataclass(frozen=True)
class Book:
    """One snapshot as integers. amounts[i][j]: raw units of TICKERS[j] for position i."""
    name: str
    closure_id: str
    block: int
    keys: tuple[str, ...]
    amounts: tuple[tuple[int, ...], ...]
    debts: tuple[int, ...]
    spcx: tuple[int, ...]
    prices: tuple[int, ...]               # P_freeze per ticker (8 decimals)
    usdc_px: int
    spcx_px: int
    hf: tuple[float | None, ...] = field(default=())
    avg_cf: tuple[float | None, ...] = field(default=())
    debt_usd: tuple[float, ...] = field(default=())
    coll_other_usd: tuple[float, ...] = field(default=())


def px_int(x: float) -> int:
    return int(round(float(x) * 10**8))


# ---------------------------------------------------------------- configs
def load_reserves(path: Path | None = None) -> dict[str, TokenCfg]:
    """CF / maxBonus / fee in BPS from research/spike/data/aave_reserves.csv (block 65,965,204). Asserts the reserve
    list is exactly the 9 known reserves, so the snapshot's coll_other_usd can only be SPCXc (plan §2.3)."""
    r = pd.read_csv(path or paths.SPIKE / "data" / "aave_reserves.csv")
    if tuple(r.symbol) != RESERVE_SYMBOLS:
        raise PinError(f"aave_reserves.csv reserves {tuple(r.symbol)} != {RESERVE_SYMBOLS}")
    out = {}
    for t in r.itertuples(index=False):
        if t.symbol == "USDC":
            continue
        tk = t.symbol.removesuffix("c")
        out[tk] = TokenCfg(tk, int(round(t.collateral_factor * 1e4)), int(round(10_000 + t.max_liquidation_bonus * 1e4)),
                           int(round(t.liquidation_fee * 1e4)))
    return out


def market_for(book: Book, reserves: dict[str, TokenCfg], usdc_px: int | None = None) -> Market:
    return Market(tuple(reserves[t] for t in TICKERS), LIQ_CFG, usdc_px or book.usdc_px, book.spcx_px, reserves[SPCX].cf)


# ---------------------------------------------------------------- snapshots
def snapshot_dir() -> Path:
    return paths.SPIKE / "data" / "snapshots" / "positions"


def load_book(name: str, d: Path | None = None) -> Book:
    d = Path(d or snapshot_dir())
    meta = json.loads((d / f"{name}.json").read_text())
    df = pd.read_csv(d / f"{name}.csv", dtype={"position_key": str})
    op = meta["oracle_prices"]
    prices = tuple(px_int(op[f"{t}c"]) for t in TICKERS)
    if op.get("SPCXc") is None:                    # SPCXc not yet listed (snapshots before 2026-11-07)
        if (df.coll_other_usd > 0).any():
            raise PinError(f"{name}: coll_other_usd > 0 but no SPCXc price")
        spcx_px = 0
    else:
        spcx_px = px_int(op["SPCXc"])
    amounts = tuple(tuple(int(v) for v in row) for row in df[[f"coll_{t}_raw" for t in TICKERS]].itertuples(index=False))
    debts = tuple(int(round(v * 10**6)) for v in df.debt_usdc)
    spcx = tuple(int(round(v / (spcx_px / 1e8) * 1e8)) if v > 0 else 0 for v in df.coll_other_usd)
    hf = tuple(None if pd.isna(v) else float(v) for v in df.hf)
    acf = tuple(None if pd.isna(v) else float(v) for v in df.avg_cf)
    return Book(name, meta["closure_id"], int(meta["block"]), tuple(df.position_key), amounts, debts, spcx, prices,
                px_int(op["USDC"]), spcx_px, hf, acf, tuple(float(v) for v in df.debt_usd),
                tuple(float(v) for v in df.coll_other_usd))


def freeze_snapshot_for(closure_id: str, d: Path | None = None) -> str:
    """The single freeze snapshot of a closure (B7: no fallback)."""
    d = Path(d or snapshot_dir())
    hits = [js.stem for js in sorted(d.glob("*_freeze_*.json"))
            if json.loads(js.read_text()).get("closure_id") == closure_id and js.with_suffix(".csv").exists()]
    if len(hits) != 1:
        raise PinError(f"{closure_id}: {len(hits)} freeze snapshots (need exactly 1)")
    return hits[0]


# ---------------------------------------------------------------- HF ground truth (plan §2.2, B4)
def hf_check(book: Book, mk: Market) -> dict:
    """Recompute every position's HF at the snapshot's own prices; compare with the snapshot's hf column."""
    from gapguard.replay import engine as EN
    fails, max_diff, max_acf, n = [], 0.0, 0.0, 0
    for i, key in enumerate(book.keys):
        debt = book.debts[i]
        acct = EN.account(book.amounts[i], debt, book.spcx[i], book.prices, mk)
        if debt == 0:
            if book.hf[i] is not None:
                fails.append({"key": key, "why": "debt 0 but hf set"})
            continue
        n += 1
        hf = acct.health_factor / 1e18
        e_spcx = 0.55 * (5e-7 + 5e-9 * book.spcx_px / 1e8) / book.debt_usd[i] if book.coll_other_usd[i] > 0 else 0.0
        tol = 1e-8 + book.hf[i] * 2 / debt + e_spcx
        diff = abs(hf - book.hf[i]) if book.hf[i] is not None else math.inf
        max_diff = max(max_diff, diff)
        if book.avg_cf[i] is not None and acct.total_collateral_value:
            max_acf = max(max_acf, abs(acct.weighted / (1e4 * acct.total_collateral_value) - book.avg_cf[i]))
        if not diff <= tol:
            fails.append({"key": key, "hf_port": hf, "hf": book.hf[i], "diff": diff, "tol": tol})
    return {"snapshot": book.name, "block": book.block, "n_debt": n, "max_abs_diff": max_diff,
            "max_avg_cf_diff": max_acf, "fails": fails, "ok": not fails}


def _match(book: Book, mk: Market, i: int, amt, sp) -> bool:
    from gapguard.replay import engine as EN
    acct = EN.account(amt, book.debts[i], sp, book.prices, mk)
    hf = acct.health_factor / 1e18
    e_spcx = 0.55 * (5e-7 + 5e-9 * book.spcx_px / 1e8) / book.debt_usd[i] if sp else 0.0
    tol = 1e-8 + book.hf[i] * 2 / book.debts[i] + e_spcx
    acf = acct.weighted / (1e4 * acct.total_collateral_value) if acct.total_collateral_value else 0.0
    return abs(hf - book.hf[i]) <= tol and book.avg_cf[i] is not None and abs(acf - book.avg_cf[i]) <= 1e-12


def infer_off(book: Book, mk: Market) -> list[dict]:
    """D1 (owner, B8 checkpoint): for each HF-check failure, the supplied tokens that are not enabled as collateral are
    the unique subset whose removal reproduces both the snapshot's hf and avg_cf. No unique match: PinError."""
    import itertools
    fails = {f["key"] for f in hf_check(book, mk)["fails"]}
    out = []
    for i, key in enumerate(book.keys):
        if key not in fails:
            continue
        if not book.debts[i] or book.hf[i] is None:
            raise PinError(f"{book.name}: HF-check failure without debt/hf (row {i})")
        held = [j for j in range(len(TICKERS)) if book.amounts[i][j]] + ([SPCX] if book.spcx[i] else [])
        hits = []
        for r in range(1, len(held)):
            for off in itertools.combinations(held, r):
                amt = tuple(0 if j in off else a for j, a in enumerate(book.amounts[i]))
                if _match(book, mk, i, amt, 0 if SPCX in off else book.spcx[i]):
                    hits.append(off)
        if len(hits) != 1:
            raise PinError(f"{book.name}: row {i} has {len(hits)} collateral-off matches (need exactly 1)")
        for j in hits[0]:
            out.append({"snapshot": book.name, "position_key": key, "token": SPCX if j == SPCX else TICKERS[j],
                        "debt_usd": book.debt_usd[i], "hf": book.hf[i], "_i": i, "_j": j})
    return out


def apply_off(book: Book, off: list[dict]) -> Book:
    """Remove not-enabled collateral from HF and from seizure (it stays the borrower's, outside the model)."""
    amounts, spcx = [list(a) for a in book.amounts], list(book.spcx)
    for o in off:
        if o["_j"] == SPCX:
            spcx[o["_i"]] = 0
        else:
            amounts[o["_i"]][o["_j"]] = 0
    return replace(book, amounts=tuple(tuple(a) for a in amounts), spcx=tuple(spcx))


def load_book_enabled(name: str, d: Path | None = None, reserves: dict | None = None) -> Book:
    """The book the replay uses: load_book, then D1. Refuses unless the corrected book passes the HF check."""
    b = load_book(name, d)
    mk = market_for(b, reserves or load_reserves())
    off = infer_off(b, mk)
    b2 = apply_off(b, off)
    r = hf_check(b2, mk)
    if not r["ok"]:
        raise PinError(f"{name}: HF check still fails after D1 ({len(r['fails'])} rows)")
    return b2


# ---------------------------------------------------------------- dataset pin, gaps
def load_dataset(pinned: str = PINNED_MANIFEST):
    from gapguard.model import dataset
    ds = dataset.load()
    if ds.manifest_sha256 != pinned:
        raise PinError(f"data/manifest.json sha256 {ds.manifest_sha256} != pinned {pinned} (F08-plan §1)")
    return ds


def gap_table(ds) -> dict[str, dict[str, float]]:
    """closure_id -> {ticker: g} (only finite g)."""
    out: dict[str, dict[str, float]] = {}
    for t in ds.gaps.itertuples(index=False):
        if pd.notna(t.g):
            out.setdefault(t.closure_id, {})[t.ticker] = float(t.g)
    return out


def resume_prices(p_freeze: tuple[int, ...], gaps: dict[str, float]) -> tuple[int, ...]:
    """P_resume = round-half-even(P · (1 + g)); a ticker with no g keeps P (plan §2.1)."""
    return tuple(int(round(p * (1 + gaps[t]))) if t in gaps else p for p, t in zip(p_freeze, TICKERS))


# ---------------------------------------------------------------- depth
def _curves(df: pd.DataFrame, label: str) -> dict[str, Curve]:
    out = {}
    for tok, g in df.groupby("token"):
        ref = g.ref_price.dropna()
        out[tok.removesuffix("c")] = Curve.from_grid(tok.removesuffix("c"), g.size_usd, g.out_usdc,
                                                     float(ref.iloc[0]) if len(ref) else None, label)
    if set(out) != set(TICKERS):
        raise PinError(f"{label}: curves for {sorted(out)}")
    return out


def summary_curves(curve: str) -> dict[str, Curve]:
    s = pd.read_csv(paths.DATA / "depth_summary.csv")
    return _curves(s[s.curve == curve], f"depth_summary:{curve}")


def point_curves(point: str, closure_id: str) -> dict[str, Curve]:
    d = pd.read_csv(paths.DATA / "depth.csv")
    g = d[(d.point == point) & (d.closure_id == closure_id)]
    if g.empty:
        raise PinError(f"no {point} depth point for {closure_id} (B7: no nearest-point fallback)")
    return _curves(g, f"depth:{point}:{closure_id}")


def latest_post_open() -> tuple[str, dict[str, Curve]]:
    d = pd.read_csv(paths.DATA / "depth.csv")
    c = sorted(d[d.point == "post_open"].closure_id.unique())[-1]
    return c, point_curves("post_open", c)


# ---------------------------------------------------------------- real weekends (B6, B7, Q14)
@dataclass(frozen=True)
class RealWeekend:
    closure_id: str
    snapshot: str
    p_resume: dict[str, int]
    pre_answer: dict[str, int]
    dex_freeze: dict[str, int | None]


def real_weekends(ds) -> list[RealWeekend]:
    o = ds.oracle_reopen
    x = ds.dex_weekend
    out = []
    for c in sorted(o.closure_id.unique()):
        g = o[o.closure_id == c]
        if sorted(g.ticker) != sorted(TICKERS):
            raise PinError(f"{c}: oracle_reopen tokens {sorted(g.ticker)}")
        xf = x[(x.closure_id == c) & (x.checkpoint == "freeze")]
        dex = {t: None for t in TICKERS}
        for r in xf.itertuples(index=False):
            if pd.notna(r.dex_price):
                dex[r.ticker] = math.floor(float(r.dex_price) * 1e8)
        out.append(RealWeekend(c, freeze_snapshot_for(c),
                               {r.ticker: px_int(r.post_answer) for r in g.itertuples(index=False)},
                               {r.ticker: px_int(r.pre_answer) for r in g.itertuples(index=False)}, dex))
    return out


def check_real_depth(closures: list[str]) -> list[str]:
    """B7: every real-weekend closure has its own pre_resume and post_open depth points."""
    d = pd.read_csv(paths.DATA / "depth.csv")
    missing = []
    for c in closures:
        for pt in ("pre_resume", "post_open"):
            if d[(d.point == pt) & (d.closure_id == c)].token.nunique() != len(TICKERS):
                missing.append(f"{c}:{pt}")
    return missing


def joint_drops() -> list[str]:
    """F01 S1 joint-drop closures, copied (A11)."""
    return list(json.loads((paths.SPIKE / "data" / "results_s1.json").read_text())["joint_drop_closures"])
