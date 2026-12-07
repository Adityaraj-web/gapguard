"""F04 A3: F03 run history (results/f03/runs.jsonl), append-only, rendered in REPORT."""
import json

from gapguard.model import runs

DEC = {"checkpoints": {k: {"use_signal": False, "widen_w": w} for k, w in
                       (("freeze", 1.0812728019827809), ("mid", 1.0518695198296846),
                        ("late", 1.0812728019827809), ("resume", 1.0812728019827809))},
       "fallback": {"widen_w": 1.0}}


def test_entry_fields():
    e = runs.entry("ab" * 32, "abc1234", DEC)
    assert set(e) == {"manifest_sha256", "git_commit", "use_signal", "widen_w", "fallback_w"}
    assert e["use_signal"] == {"freeze": False, "mid": False, "late": False, "resume": False}
    assert e["widen_w"]["mid"] == 1.0518695198296846 and e["fallback_w"] == 1.0


def test_append_only_on_change(tmp_path):
    p = tmp_path / "runs.jsonl"
    e = runs.entry("ab" * 32, "abc1234", DEC)
    assert runs.append_if_changed(p, e) is True
    b1 = p.read_bytes()
    assert runs.append_if_changed(p, e) is False
    # another commit, same content: still no new line
    assert runs.append_if_changed(p, {**e, "git_commit": "fff0000"}) is False
    assert p.read_bytes() == b1
    e2 = json.loads(json.dumps(e))
    e2["widen_w"]["mid"] = 1.06
    assert runs.append_if_changed(p, e2) is True
    lines = p.read_text().splitlines()
    assert len(lines) == 2 and lines[0] == b1.decode().rstrip("\n")
    assert runs.load(p) == [e, e2]


def test_append_keeps_earlier_lines_verbatim(tmp_path):
    p = tmp_path / "runs.jsonl"
    p.write_text('{"fallback_w": 1.0, "git_commit": "x", "manifest_sha256": "a", "use_signal": {}, "widen_w": {}}\n')
    before = p.read_bytes()
    runs.append_if_changed(p, runs.entry("b" * 64, "y", DEC))
    assert p.read_bytes().startswith(before)


def test_table_renders_every_run_and_marks_current():
    a = runs.entry("a" * 64, "0873f30", {**DEC, "checkpoints": {k: {"use_signal": False, "widen_w": 1.0220045079270563 if k == "mid" else 1.051827979893665}
                                                               for k in runs.K}})
    b = runs.entry("b" * 64, "502c6bf", DEC)
    t = runs.table([a, b], current_sha="b" * 64)
    txt = "\n".join(t)
    assert "aaaaaaaa" in txt and "bbbbbbbb" in txt
    assert "1.0518" in txt and "1.0220" in txt and "1.0813" in txt and "1.0519" in txt
    rows = [r for r in t if r.startswith("| `")]
    assert len(rows) == 2 and "current" in rows[1] and "current" not in rows[0]


def test_table_is_byte_deterministic():
    e = runs.entry("c" * 64, "z", DEC)
    assert runs.table([e], "c" * 64) == runs.table([json.loads(json.dumps(e))], "c" * 64)


def test_committed_history_is_valid_and_ends_with_current_params():
    from gapguard import paths
    rs = runs.load(runs.RUNS)
    assert len(rs) >= 2
    p = json.loads((paths.PARAMS / "band_params.json").read_text())
    assert rs[-1]["manifest_sha256"] == p["data_manifest_sha256"]
    assert {k: rs[-1]["widen_w"][k] for k in runs.K} == {k: p["checkpoints"][k]["widen_w"] for k in runs.K}
    assert len({json.dumps(runs.content(r), sort_keys=True) for r in rs}) == len(rs)
