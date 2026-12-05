import json

import pytest

from gapguard import io
from spike import http


def _seed(client: http.Client, method, url, body, text):
    p = client._key(method, url, None, body)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"text": text}))
    return p


def test_layered_hit_from_fallback_writes_nothing(tmp_path):
    own, spike = tmp_path / "own", tmp_path / "spike"
    _seed(http.Client(cache_dir=spike), "POST", "https://x.test/a", {"q": 1}, '{"result": 7}')
    c = io.LayeredClient(cache_dir=own, fallbacks=[spike])
    assert c.post_json("https://x.test/a", {"q": 1}) == {"result": 7}
    assert not own.exists() or not any(own.rglob("*.json"))
    assert c.cache_hits == 1 and c.cache_misses == 0


def test_layered_miss_writes_only_own_dir(tmp_path, monkeypatch):
    own, spike = tmp_path / "own", tmp_path / "spike"
    monkeypatch.setattr(http, "_transport", lambda *a, **k: (200, {}, '{"result": 9}'))
    c = io.LayeredClient(cache_dir=own, fallbacks=[spike])
    c._wait = lambda host: None
    assert c.post_json("https://x.test/b", {"q": 2}) == {"result": 9}
    assert len(list(own.rglob("*.json"))) == 1
    assert not spike.exists()
    assert c.cache_misses == 1


def test_layered_offline_miss_raises(tmp_path):
    c = io.LayeredClient(cache_dir=tmp_path / "own", fallbacks=[tmp_path / "spike"], offline=True)
    with pytest.raises(http.OfflineMiss):
        c.post_json("https://x.test/c", {"q": 3})


def test_counting_rpc_counts_cu_on_misses_only(tmp_path, monkeypatch):
    url = "https://base-mainnet.g.alchemy.com/v2/KEY"
    own = tmp_path / "own"
    c = io.LayeredClient(cache_dir=own, fallbacks=[])
    c._wait = lambda host: None
    body = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": "0x1", "data": "0x"}, "0x10"]}
    _seed(c, "POST", url, body, '{"result": "0x01"}')
    monkeypatch.setattr(http, "_transport", lambda *a, **k: (200, {}, '{"result": "0x02"}'))
    rpc = io.CountingRPC(url, client=c, name="t", raw=tmp_path)
    assert rpc.eth_call("0x1", "0x", 16) == "0x01"          # cached
    assert rpc.cu_live == 0
    assert rpc.eth_call("0x1", "0x", 17) == "0x02"          # miss
    assert rpc.cu_live == 26
    assert rpc.live_methods["eth_call"] == 1


def test_seeded_finder_uses_spike_results_without_reads(tmp_path):
    spike_cache = tmp_path / "at_ts_spike.json"
    spike_cache.write_text(json.dumps({"1000": 55}))

    def ts_of(n):
        raise AssertionError("header read")

    f = io.seeded_finder(ts_of, head=100, known={100: 5000}, seed_paths=[spike_cache], cache_path=tmp_path / "own.json")
    assert f.block_at(1000) == 55
    f.save()
    assert json.loads((tmp_path / "own.json").read_text()) == {"1000": 55}


def test_counting_rpc_header_path_is_own(tmp_path):
    rpc = io.CountingRPC("https://x.test", client=io.LayeredClient(cache_dir=tmp_path / "c", fallbacks=[]), name="t", raw=tmp_path)
    assert rpc._hdr_path == tmp_path / "blocks" / "headers_t.json"
