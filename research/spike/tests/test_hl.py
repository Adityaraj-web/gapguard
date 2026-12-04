import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from spike import hl

FX = Path(__file__).parent / "fixtures"
UTC = timezone.utc
c1h = json.loads((FX / "hl_candles_1h.json").read_text())   # t = 22:00..03:00 on 11-29/30, the 01:00 candle missing


def dt(s):
    return datetime.fromisoformat(s).replace(tzinfo=UTC)


def test_ref_exact_boundary():
    # the 22:00 candle closes at 23:00 exactly -> usable at target 23:00
    p = hl.ref_price(c1h, dt("2026-11-29T23:00:00"), "1h")
    assert p.price == 100.5 and p.close_time == dt("2026-11-29T23:00:00") and p.error_s == 0


def test_ref_one_ms_before_close_uses_previous():
    p = hl.ref_price(c1h, dt("2026-11-29T23:59:59.999"), "1h")
    assert p.price == 100.5 and p.error_s == pytest.approx(3599.999)


def test_ref_gap_in_candles():
    # the 01:00-02:00 candle is missing; target 02:30 -> last close is the 00:00 candle closing at 01:00
    p = hl.ref_price(c1h, dt("2026-11-30T02:30:00"), "1h")
    assert p.price == 102.5 and p.close_time == dt("2026-11-30T01:00:00") and p.error_s == 5400
    assert p.resolution == "1h"


def test_ref_before_first_candle_is_none():
    assert hl.ref_price(c1h, dt("2026-11-29T22:30:00"), "1h") is None


def test_ref_incomplete_candle_excluded():
    now = dt("2026-11-30T03:30:00")   # last candle 03:00-04:00 is still open
    p = hl.ref_price(c1h, dt("2026-11-30T05:00:00"), "1h", now=now)
    assert p.close_time == dt("2026-11-30T03:00:00")


def test_merge_dedupe_newer_wins_idempotent():
    a = json.loads((FX / "hl_candles_1m_a.json").read_text())
    b = json.loads((FX / "hl_candles_1m_b.json").read_text())
    m = hl.merge_candles(a, b)
    ts = [c["t"] for c in m]
    assert ts == sorted(set(ts)) and len(m) == 9
    assert m[4]["c"] == "104" and m[5]["c"] == "105"    # overlap: newer wins
    assert hl.merge_candles(m, b) == m


def test_signal_metrics():
    r = np.array([0.01, -0.02, 0.03, -0.05, 0.0, 0.025])
    g = r * 0.9 + np.array([0.001, -0.001, 0.002, 0.0, -0.002, 0.001])
    m = hl.signal_metrics(r, g)
    assert m["n"] == 6 and m["pearson"] > 0.99 and 0.8 < m["beta"] < 1.0
    assert m["rmse_signal"] < m["rmse_zero"]
    assert m["sign_n"] == 3 and m["sign_hit"] == 1.0         # |g| >= 2%: 3 cases
    assert m["n_discovery_bound"] == 1                        # |r_hl| >= 4.5%
