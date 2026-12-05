from gapguard import paths


def test_roots():
    assert (paths.REPO / "CLAUDE.md").exists()
    assert paths.PY == paths.REPO / "py"
    assert paths.RAW == paths.PY / "data" / "raw"
    assert paths.CONFIG == paths.PY / "config"
    assert paths.SCHEDULE == paths.PY / "schedule"


def test_spike_importable_through_path_dependency():
    from spike import config, timeutil
    assert config.ROOT == paths.REPO / "research" / "spike"
    assert timeutil.Closure.from_id("2026-11-20_2026-11-23").type == "WEEKEND"
