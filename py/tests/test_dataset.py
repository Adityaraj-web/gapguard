import json

import pytest

from gapguard.data import manifest as M
from gapguard.model import dataset as DS

SPEC = {"a.csv": dict(range=("t", "t"), sources=["x"], schema=["t", "v"], onchain=[])}


def _root(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/a.csv").write_text("t,v\n2026-01-01,1.5\n")
    from datetime import datetime, timezone
    M.write(tmp_path, SPEC, "abc", datetime(2026, 1, 1, tzinfo=timezone.utc), {})
    return tmp_path


def test_verified_ok_and_sha(tmp_path):
    root = _root(tmp_path)
    sha = DS.verify(root, SPEC)
    assert sha == M.sha256_file(root / "data/manifest.json")


def test_tampered_file_refused(tmp_path):
    root = _root(tmp_path)
    (root / "data/a.csv").write_text("t,v\n2026-01-01,9\n")
    with pytest.raises(DS.DatasetError, match="sha256"):
        DS.verify(root, SPEC)
