"""HIP-3 (Hyperliquid) client, reference prices, candle merge and signal metrics."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
from scipy import stats

from spike import config

UTC = timezone.utc
INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "1h": 3_600_000, "4h": 14_400_000}


@dataclass
class Ref:
    price: float
    close_time: datetime
    error_s: float
    resolution: str


def _ms(d: datetime) -> int:
    return int(round(d.timestamp() * 1000))


def ref_price(candles: list[dict], target: datetime, interval: str, now: datetime | None = None,
              max_error_s: float = 12 * 3600) -> Ref | None:
    """Close of the last *completed* candle whose close time (t + interval) <= target."""
    iv = INTERVAL_MS[interval]
    tgt = _ms(target)
    cutoff = _ms(now) if now else None
    best = None
    for c in candles:
        close = c["t"] + iv
        if close <= tgt and (cutoff is None or close <= cutoff):
            if best is None or c["t"] > best["t"]:
                best = c
    if best is None:
        return None
    close_dt = datetime.fromtimestamp((best["t"] + iv) / 1000, UTC)
    err = (tgt - (best["t"] + iv)) / 1000
    if err > max_error_s:
        return None
    return Ref(float(best["c"]), close_dt, err, interval)


def merge_candles(old: list[dict], new: list[dict]) -> list[dict]:
    """Deduplicate by (coin, open time); newer wins; sorted."""
    key = lambda c: (c.get("s") or "", int(c["t"]))
    by = {key(c): c for c in old}
    by.update({key(c): c for c in new})
    return [by[k] for k in sorted(by)]


def signal_metrics(r_hl, g) -> dict:
    r, g = np.asarray(r_hl, float), np.asarray(g, float)
    n = len(r)
    out = {"n": n}
    if n >= 3:
        out["pearson"] = float(stats.pearsonr(r, g)[0])
        out["spearman"] = float(stats.spearmanr(r, g)[0])
        lr = stats.linregress(r, g)
        out.update(alpha=float(lr.intercept), beta=float(lr.slope), r2=float(lr.rvalue ** 2))
    out["rmse_signal"] = float(np.sqrt(np.mean((g - r) ** 2))) if n else float("nan")
    out["rmse_zero"] = float(np.sqrt(np.mean(g ** 2))) if n else float("nan")
    big = np.abs(g) >= 0.02
    out["sign_n"] = int(big.sum())
    out["sign_hit"] = float(np.mean(np.sign(r[big]) == np.sign(g[big]))) if big.any() else float("nan")
    out["n_discovery_bound"] = int((np.abs(r) >= 0.045).sum())
    return out


# ---------------- I/O ----------------
def info(body: dict, cache: bool = False):
    from spike import http
    return http.client().post_json(config.HL_API, body, cache=cache)


def discover_coins() -> dict:
    """Map tickers to HIP-3 coins: prefer dex 'xyz'; fall back to other dexs; record the choice."""
    raw = config.RAW / "hl"
    raw.mkdir(parents=True, exist_ok=True)
    from spike import http
    p = raw / "coins.json"
    if http.client().offline and p.exists():
        return json.loads(p.read_text())
    dexs = [d["name"] for d in info({"type": "perpDexs"}) if d]
    (raw / "perpDexs.json").write_text(json.dumps(dexs))
    found: dict[str, list[str]] = {}
    for dex in ["xyz"] + [d for d in dexs if d != "xyz"]:
        meta = info({"type": "meta", "dex": dex})
        (raw / f"meta_{dex}.json").write_text(json.dumps(meta))
        for u in meta["universe"]:
            tk = u["name"].split(":")[-1]
            if tk in config.TICKERS:
                found.setdefault(tk, []).append(u["name"])
    coins = {"dexs": dexs, "chosen": {t: v[0] for t, v in found.items()}, "all": found}
    p.write_text(json.dumps(coins, indent=1))
    return coins


def candles(coin: str, interval: str, start_ms: int | None = None, end_ms: int | None = None) -> list[dict]:
    """candleSnapshot (latest 5000 only), merged into the on-disk cache, deduplicated by open time."""
    from spike import http
    p = config.RAW / "hl" / f"candles_{coin.replace(':', '_')}_{interval}.json"
    old = json.loads(p.read_text()) if p.exists() else []
    if http.client().offline:
        if not old:
            raise http.OfflineMiss(f"no cached candles {coin} {interval}")
        return old
    now = int(time.time() * 1000)
    end_ms = end_ms or now
    if start_ms is None:
        start_ms = 0 if interval == "4h" else end_ms - 5000 * INTERVAL_MS[interval]
    new = info({"type": "candleSnapshot", "req": {"coin": coin, "interval": interval, "startTime": start_ms, "endTime": end_ms}}) or []
    merged = merge_candles(old, new)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(merged))
    return merged


def l2book(coin: str) -> dict:
    return info({"type": "l2Book", "coin": coin})
