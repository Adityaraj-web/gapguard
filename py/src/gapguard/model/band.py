"""The single band implementation (F03 §3). F08 imports `compute`; F07 must reproduce it via band_vectors.json.

float64 operation order (written into band_vectors.json `formula`):
  c = beta*r                                (fallback: c = 0.0)
  s_lo = sigma*q_lo ; s_lo = s_lo*w ; lo_ret = c + s_lo      (same for hi)
  if hi_ret - lo_ret < min_width: h = min_width/2 ; lo_ret = c - h ; hi_ret = c + h
  lo = floor(P*(1 + lo_ret)) ; hi = ceil(P*(1 + hi_ret))
  if D < lo: lo = floor(D*(1 - dex_pad)) ; if D > hi: hi = ceil(D*(1 + dex_pad))
  fallbackLo: x = sigma*fallback.stress.q_lo ; x = x*fallback.widen_w ; y = 1 + x ; fallbackLo = floor(P*y)
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import datetime

MODES = {"normal": 0.05, "stress": 0.01}


@dataclass(frozen=True)
class Band:
    lo: int
    hi: int
    lo_ret: float
    hi_ret: float
    kind: str               # signal | fallback
    reason: str             # ok | no_signal | stale | use_signal_false
    dex: str                # none | lo | hi
    min_width_clamped: bool
    fallbackLo: int

    def to_dict(self) -> dict:
        return asdict(self)


def band_returns(beta: float, r: float, sigma: float, q_lo: float, q_hi: float, w: float, min_width: float) -> tuple[float, float, bool]:
    c = beta * r
    s_lo = sigma * q_lo
    s_lo = s_lo * w
    s_hi = sigma * q_hi
    s_hi = s_hi * w
    lo, hi = c + s_lo, c + s_hi
    if hi - lo < min_width:
        h = min_width / 2
        return c - h, c + h, True
    return lo, hi, False


def to_prices(P: int, lo_ret: float, hi_ret: float) -> tuple[int, int]:
    return math.floor(P * (1 + lo_ret)), math.ceil(P * (1 + hi_ret))


def dex_widen(lo: int, hi: int, D: int | None, pad: float) -> tuple[int, int, str]:
    if D is None:
        return lo, hi, "none"
    if D < lo:
        return math.floor(D * (1 - pad)), hi, "lo"
    if D > hi:
        return lo, math.ceil(D * (1 + pad)), "hi"
    return lo, hi, "none"


def sigma_of(params: dict, ticker: str) -> float:
    s = params["sigma"]
    return s[ticker] if ticker in s and ticker != "default" else s["default"]


def beta_of(cp: dict, ticker: str) -> float:
    b = cp["beta"]
    if isinstance(b, dict):
        return b.get(ticker, cp["beta_default"])
    return b


def fallback_lo(params: dict, P: int, ticker: str) -> int:
    fb = params["fallback"]
    x = sigma_of(params, ticker) * fb["stress"]["q_lo"]
    x = x * fb["widen_w"]
    y = 1 + x
    return math.floor(P * y)


def choose(params: dict, checkpoint: str, r: float | None, signal_age_min: float | None) -> tuple[str, str]:
    cp = params["checkpoints"][checkpoint]
    if not cp["use_signal"]:
        return "fallback", "use_signal_false"
    if r is None:
        return "fallback", "no_signal"
    if signal_age_min is None or signal_age_min > params["max_signal_age_min"]:
        return "fallback", "stale"
    return "signal", "ok"


def compute(params: dict, *, P: int, ticker: str, checkpoint: str, mode: str, r: float | None = None,
            signal_age_min: float | None = None, D: int | None = None) -> Band:
    cp = params["checkpoints"][checkpoint]
    kind, reason = choose(params, checkpoint, r, signal_age_min)
    sig = sigma_of(params, ticker)
    if kind == "signal":
        q, w, beta, rr = cp[mode], cp["widen_w"], beta_of(cp, ticker), r
    else:
        fb = params["fallback"]
        q = fb[mode]
        w = cp["widen_w"] if reason == "use_signal_false" else fb["widen_w"]
        beta, rr = 0.0, 0.0
    lo_ret, hi_ret, mw = band_returns(beta, rr, sig, q["q_lo"], q["q_hi"], w, params["min_width"])
    lo, hi = to_prices(P, lo_ret, hi_ret)
    lo, hi, dx = dex_widen(lo, hi, D, params["dex_pad"])
    return Band(lo=lo, hi=hi, lo_ret=lo_ret, hi_ret=hi_ret, kind=kind, reason=reason, dex=dx, min_width_clamped=mw,
                fallbackLo=fallback_lo(params, P, ticker))


def select_checkpoint(checkpoints: dict[str, datetime], freeze_utc: datetime, resume_utc: datetime, tau: datetime) -> str | None:
    """Latest kept checkpoint at or before tau, for freeze_utc <= tau < resume_utc (20:00 ET oracle resume); else None."""
    if tau < freeze_utc or tau >= resume_utc:
        return None
    best = None
    for k, t in sorted(checkpoints.items(), key=lambda kv: kv[1]):
        if t <= tau:
            best = k
    return best
