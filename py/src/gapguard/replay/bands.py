"""Bands for the replay (F08 plan §2.6) and risk mode (§2.10).

Leave one closure out: the band for closure c uses σ and fallback quantiles fitted without c
(`evaluate.fallback_folds`), and the two widen factors `band.compute` reads with use_signal false (cp.widen_w for the
band, fallback.widen_w for fallbackLo) recomputed without c's rows via `evaluate.widen` (Q8). No maths is re-derived:
the band itself is `model.band.compute`.

Risk mode is an exact port of GapguardOracle.quote (L84–108) and GapguardMarket._riskCf (L430–434).
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from gapguard import paths
from gapguard.model import band as B
from gapguard.model import evaluate as E
from gapguard.model import fit as F

CHECKPOINTS = F.CHECKPOINTS
NORMAL, STRESS, PAUSED = 0, 1, 2
MAX_WIDTH_BPS = 2000            # GapguardOracle.maxWidthBps default
STRESS_CF_BPS = 8000            # GapguardMarket.stressCfMultiplierBps default
BPS = 10_000


def shipped_params() -> dict:
    return json.loads((paths.PARAMS / "band_params.json").read_text())


@dataclass(frozen=True)
class Loco:
    """Per closure: everything band.compute reads, fitted without that closure."""
    per: dict                    # closure_id -> {"sigma", "fallback", "w": {k: w}, "w_fb"}
    shipped_w: dict              # k -> w on all rows (equals band_params.json), "fallback" -> w
    shared: dict                 # min_width, dex_pad, max_signal_age_min
    manifest_sha256: str

    def params(self, c: str) -> dict:
        p = self.per[c]
        return {"checkpoints": {k: {"use_signal": False, "widen_w": p["w"][k]} for k in CHECKPOINTS},
                "fallback": {**p["fallback"], "widen_w": p["w_fb"]}, "sigma": p["sigma"], **self.shared}

    def changed(self) -> dict:
        """Closures whose w differs from the shipped (all-rows) value, per checkpoint and for the fallback."""
        out = {k: sorted(c for c, p in self.per.items() if p["w"][k] != self.shipped_w[k]) for k in CHECKPOINTS}
        out["fallback"] = sorted(c for c, p in self.per.items() if p["w_fb"] != self.shipped_w["fallback"])
        return out


def _w_without(rows, c, w_all):
    if c not in set(rows.closure_id):
        return w_all
    return float(E.widen(rows[rows.closure_id != c].reset_index(drop=True))[0])


def build_loco(ds, cache: bool = True) -> Loco:
    """LOCO params for every closure in ds.gaps. Cached in py/data/raw/f08/ by manifest hash (gitignored)."""
    sp = shipped_params()
    shared = {k: sp[k] for k in ("min_width", "dex_pad", "max_signal_age_min")}
    cp = paths.RAW / "f08" / f"loco_{ds.manifest_sha256[:16]}.json"
    if cache and cp.exists():
        d = json.loads(cp.read_text())
        return Loco(d["per"], d["shipped_w"], shared, ds.manifest_sha256)
    folds = E.fallback_folds(ds)
    rows = {k: E.loco_fallback(F.pairs(ds.signals, k), folds) for k in CHECKPOINTS}
    rows_fb = E.loco_fallback(E.gap_pairs(ds.gaps), folds)
    w_all = {k: float(E.widen(rows[k])[0]) for k in CHECKPOINTS}
    w_all["fallback"] = float(E.widen(rows_fb)[0])
    per = {}
    for c, f in folds.items():
        per[c] = {"sigma": f["sigma"], "fallback": {m: f["fallback"][m] for m in ("normal", "stress")},
                  "w": {k: _w_without(rows[k], c, w_all[k]) for k in CHECKPOINTS},
                  "w_fb": _w_without(rows_fb, c, w_all["fallback"])}
    lo = Loco(per, w_all, shared, ds.manifest_sha256)
    if cache:
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps({"per": per, "shipped_w": w_all}, sort_keys=True))
    return lo


def bands_for(loco: Loco, c: str, ticker: str, P: int, D_freeze: int | None = None) -> dict:
    """{(checkpoint, mode): Band} for one closure and token. D (DEX widening) only on the freeze band (B6)."""
    pr = loco.params(c)
    return {(k, m): B.compute(pr, P=P, ticker=ticker, checkpoint=k, mode=m, D=D_freeze if k == "freeze" else None)
            for k in CHECKPOINTS for m in ("normal", "stress")}


# ---------------------------------------------------------------- risk mode (GapguardOracle.quote, FROZEN phase)
def quote(price: int, lo: int | None, hi: int | None, fallback_lo: int | None, anchor: int | None,
          mode: int = 0, fresh: bool = True, max_width_bps: int = MAX_WIDTH_BPS) -> tuple[int, int]:
    """(borrowPrice, riskLevel) during FROZEN/RESUMING. lo None = no band for the window."""
    if lo is None:
        return 0, PAUSED
    cap = lo
    if not fresh and fallback_lo < cap:
        cap = fallback_lo
    bp = price if price < cap else cap
    if not fresh:
        return bp, PAUSED
    if mode == 1 or (hi - lo) * BPS > max_width_bps * anchor:
        return bp, STRESS
    return bp, NORMAL


def risk_cf(cf: int, level: int, stress_bps: int = STRESS_CF_BPS) -> int:
    if level == NORMAL:
        return cf
    if level == STRESS:
        return cf * stress_bps // BPS
    return 0
