import pytest

from spike import http


def test_offline_miss_raises(tmp_path, monkeypatch):
    c = http.Client(cache_dir=tmp_path, offline=True)
    with pytest.raises(http.OfflineMiss):
        c.post_json("https://example.org/x", {"a": 1})


def test_cache_hit_no_io(tmp_path, monkeypatch):
    calls = []

    def fake(method, url, headers, body, params, timeout):
        calls.append(url)
        return 200, {}, '{"ok": 1}'

    monkeypatch.setattr(http, "_transport", fake)
    c = http.Client(cache_dir=tmp_path)
    assert c.post_json("https://example.org/x", {"a": 1}) == {"ok": 1}
    assert c.post_json("https://example.org/x", {"a": 1}) == {"ok": 1}
    assert len(calls) == 1
    c2 = http.Client(cache_dir=tmp_path, offline=True)
    assert c2.post_json("https://example.org/x", {"a": 1}) == {"ok": 1}


def test_retry_on_429(tmp_path, monkeypatch):
    seq = [(429, {"retry-after": "0"}, "slow"), (200, {}, '{"v": 2}')]
    monkeypatch.setattr(http, "_transport", lambda *a: seq.pop(0))
    monkeypatch.setattr(http.time, "sleep", lambda s: None)
    c = http.Client(cache_dir=tmp_path)
    assert c.post_json("https://example.org/y", {}, cache=False) == {"v": 2}
    assert c.counts["example.org"] == 2
