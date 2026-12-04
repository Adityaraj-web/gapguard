import json

from spike import config, results


def test_clear_step_deviations_keeps_other_steps(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    results.deviation("S3", "a")
    results.deviation("S6", "stale")
    results.deviation("S6", "stale")          # deduplicated
    results.clear_deviations("S6")
    results.deviation("S6", "fresh")
    d = json.loads((tmp_path / "deviations_auto.json").read_text())
    assert d == [{"step": "S3", "text": "a"}, {"step": "S6", "text": "fresh"}]
