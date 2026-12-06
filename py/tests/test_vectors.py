import itertools
import json
from datetime import datetime

import pytest

from gapguard import paths
from gapguard.model import band as B
from gapguard.model import vectors as V
from gapguard.util import sha256_file

PARAMS = paths.PARAMS / "band_params.json"
VECS = paths.PARAMS / "band_vectors.json"


@pytest.fixture(scope="module")
def pv():
    return json.loads(PARAMS.read_text()), json.loads(VECS.read_text())


def test_hashes_link_params_vectors_and_dataset(pv):
    p, v = pv
    assert v["params_sha256"] == sha256_file(PARAMS)
    assert p["data_manifest_sha256"] == v["data_manifest_sha256"] == sha256_file(paths.DATA / "manifest.json")


def test_every_case_round_trips_exactly_including_fallbackLo(pv):
    p, v = pv
    assert len(v["cases"]) >= 60
    for c in v["cases"]:
        prm = p if c["params"] == "shipped" else v["synthetic_params"]
        b = B.compute(prm, **{k: c[k] for k in ("P", "ticker", "checkpoint", "mode", "r", "signal_age_min", "D")})
        e = c["expect"]
        assert {k: getattr(b, k) for k in e} == e, c["id"]
        assert isinstance(e["fallbackLo"], int) and e["fallbackLo"] == B.fallback_lo(prm, c["P"], c["ticker"])


def test_matrix_complete(pv):
    _, v = pv
    got = {tuple(c["matrix"]) for c in v["cases"] if c.get("matrix")}
    want = set(itertools.product(["freeze", "mid", "late", "resume"], ["normal", "stress"], ["signal", "fallback"],
                                 ["no_dex", "dex_outside"], ["min_width_off", "min_width_on"]))
    assert want <= got
    on = [c for c in v["cases"] if c.get("matrix") and c["matrix"][4] == "min_width_on"]
    assert all(c["expect"]["min_width_clamped"] for c in on)
    outside = [c for c in v["cases"] if c.get("matrix") and c["matrix"][3] == "dex_outside"]
    assert all(c["expect"]["dex"] in ("lo", "hi") for c in outside)
    assert {"lo", "hi"} <= {c["expect"]["dex"] for c in outside}
    assert {"signal", "fallback"} <= {c["expect"]["kind"] for c in v["cases"]}


def test_selection_cases(pv):
    _, v = pv
    assert len(v["selection_cases"]) >= 10
    ts = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
    for s in v["selection_cases"]:
        cps = {k: ts(t) for k, t in s["checkpoints"].items()}
        assert B.select_checkpoint(cps, ts(s["freeze_utc"]), ts(s["resume_utc"]), ts(s["tau"])) == s["expect"], s["id"]
    assert any(s["dropped_checkpoints"] for s in v["selection_cases"])


def test_formula_names_fallbackLo_order(pv):
    _, v = pv
    f = "\n".join(v["formula"])
    assert "fallbackLo" in f and "x = sigma*fallback.stress.q_lo" in f and "x = x*fallback.widen_w" in f


def test_deterministic_serialisation(pv):
    p, _ = pv
    body = {k: x for k, x in p.items() if k not in ("generated_at", "git_commit")}
    a = V.stamped(body, old=p, now="2099-01-01T00:00:00Z", commit="zzz")
    assert a == V.dumps(p)                                                    # unchanged content keeps old stamps
    b = V.stamped({**body, "min_width": 0.02}, old=p, now="2099-01-01T00:00:00Z", commit="zzz")
    assert '"generated_at": "2099-01-01T00:00:00Z"' in b and '"git_commit": "zzz"' in b
