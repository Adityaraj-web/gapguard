import json
from datetime import datetime, timezone

import pytest

from gapguard.data import manifest as M

SPEC = {"a.csv": dict(range=("t", "t"), sources=["x"], schema=["t", "v"], onchain=[]),
        "b.csv": dict(range=("t", "t"), sources=["y"], schema=["t", "block", "block_ts"], onchain=[("block", "block_ts")])}


def _files(root):
    (root / "data").mkdir()
    (root / "data/a.csv").write_text("t,v\n2026-01-02,1\n2026-01-01,2\n")
    (root / "data/b.csv").write_text("t,block,block_ts\n2026-02-01,5,2026-02-01T00:00:00Z\n")


def test_entry_hash_rows_columns_range(tmp_path):
    _files(tmp_path)
    e = M.entry(tmp_path / "data/a.csv", SPEC["a.csv"], old=None, commit="abc")
    assert e["rows"] == 2 and e["columns"] == ["t", "v"]
    assert e["sha256"] == M.sha256_file(tmp_path / "data/a.csv")
    assert e["range"] == {"from": "2026-01-01", "to": "2026-01-02"} and e["commit"] == "abc"
    assert M.entry(tmp_path / "data/a.csv", SPEC["a.csv"], old=e, commit="def")["commit"] == "abc"   # unchanged file
    (tmp_path / "data/a.csv").write_text("t,v\n2026-01-03,1\n")
    assert M.entry(tmp_path / "data/a.csv", SPEC["a.csv"], old=e, commit="def")["commit"] == "def"


def test_idempotent_second_write(tmp_path):
    _files(tmp_path)
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    assert M.write(tmp_path, SPEC, commit="abc", now=now, pending={"P4": []}) is True
    b1 = (tmp_path / "data/manifest.json").read_bytes()
    assert M.write(tmp_path, SPEC, commit="zzz", now=datetime(2026, 12, 7, tzinfo=timezone.utc), pending={"P4": []}) is False
    assert (tmp_path / "data/manifest.json").read_bytes() == b1


def test_check_catches_tamper_schema_and_missing_block(tmp_path):
    _files(tmp_path)
    M.write(tmp_path, SPEC, commit="abc", now=datetime(2026, 12, 6, tzinfo=timezone.utc), pending={})
    assert M.check_files(tmp_path, SPEC) == []
    (tmp_path / "data/a.csv").write_text("t,w\n2026-01-01,9\n")
    (tmp_path / "data/b.csv").write_text("t,block,block_ts\n2026-02-01,,\n")
    probs = " | ".join(M.check_files(tmp_path, SPEC))
    assert "a.csv: sha256" in probs and "a.csv: missing columns ['v']" in probs and "b.csv: 1 rows with block but no" not in probs
    assert "b.csv: 1 rows without block/block_ts" in probs


def test_next_closures_text():
    sched = {"closures": [dict(closure_id="A", type="WEEKEND", freeze_utc="2026-12-05T01:00:00Z", resume_utc="2026-12-07T01:00:00Z",
                               open_utc="2026-12-07T14:30:00Z", cross_ends_utc="2026-12-07T02:00:00Z"),
                          dict(closure_id="B", type="LONG", freeze_utc="2026-12-25T01:00:00Z", resume_utc="2026-12-28T01:00:00Z",
                               open_utc="2026-12-28T14:30:00Z", cross_ends_utc="2026-12-28T02:00:00Z")]}
    out = M.next_closures(sched, datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc), n=5)
    assert [c["closure_id"] for c in out] == ["B"]
    txt = M.format_closures(out)
    assert "2026-12-24 20:00 EST" in txt and "2026-12-27 20:00 EST" in txt and "2026-12-25T01:00:00Z" in txt


def test_gaps_table_in_spec():
    s = M.SPEC["gaps.csv"]
    assert {"ticker", "closure_id", "type", "g"} <= set(s["schema"]) and s["onchain"] == []
