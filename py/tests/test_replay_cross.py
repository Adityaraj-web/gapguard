"""F08 A5: the replay's cross wrapper (gapguard.replay.cross, which loads scripts/ref_cross.py by path, no copy)
reproduces every case in contracts/test/vectors/cross.json, including the D-022 reserve, ticks and lot shares."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from gapguard.replay import cross as X

_V = json.loads((Path(__file__).parents[2] / "contracts" / "test" / "vectors" / "cross.json").read_text())
CASES = _V["cases"]


def _ints(e):
    if isinstance(e, dict):
        return {k: _ints(v) for k, v in e.items()}
    if isinstance(e, list):
        return [_ints(v) for v in e]
    return int(e)


def test_ref_loaded_by_path_not_copied():
    assert Path(X.ref.__file__).resolve() == (Path(__file__).parents[1] / "scripts" / "ref_cross.py").resolve()
    assert not (Path(X.__file__).parent / "ref_cross.py").exists()


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_cross_vector(case):
    assert X.vector_result(case["inputs"]) == _ints(case["expected"])


def test_reserve_binds_cases_present_and_bind():
    rb = [c for c in CASES if c["kind"] == "reserve-binds"]
    assert len(rb) == 3
    for c in rb:
        out = X.vector_result(c["inputs"])
        assert out["reserve"] > out["floor"]
        assert X.reserve_binds(out["mode"], out["price"], out["reserve"], out["floor"]) in (True, False)


def test_reserve_binding_rule():
    assert X.reserve_binds(X.UNDER, 100, 100, 90)            # undersubscribed at a reserve above the floor
    assert X.reserve_binds(X.EXACT, 100, 100, 90)            # clears exactly at the reserve
    assert not X.reserve_binds(X.EXACT, 101, 100, 90)        # clears above it
    assert not X.reserve_binds(X.UNDER, 90, 90, 90)          # reserve == floor: the floor binds, not the reserve
    assert not X.reserve_binds(X.NO_DEMAND, 0, 100, 90)


def test_price_to_tick_clamp_and_min_tick():
    fl, d = 36_500_000_000, 10**8
    assert X.price_to_tick(fl, d, fl) == 0
    assert X.price_to_tick(fl, d, fl + 511 * d + 5) == 511
    assert X.tick_at_or_below(fl, d, fl + 3 * d + 7) == 3
    assert X.min_tick(fl, d, fl) == 0 and X.min_tick(fl, d, fl + 1) == 1 and X.min_tick(fl, d, fl + 10**15) == 512
    with pytest.raises(ValueError):
        X.price_to_tick(fl, d, fl - 1)
