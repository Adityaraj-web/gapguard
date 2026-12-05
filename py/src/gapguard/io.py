"""Thin, cached I/O layer over the spike's client, RPC and block finder.

The spike hardcodes its caches under research/spike/data/raw. F02 keeps its own caches under py/data/raw and
reads the spike's caches read-only, so nothing the spike already fetched is fetched again and nothing is
written into the spike's tree. This wraps spike classes (and touches the private attributes `_key`,
`_hdr_path`, `_headers`) instead of changing spike code (F02 spec §2).
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Callable

from spike import config as sconfig
from spike import http
from spike.chain.blocks import BlockFinder
from spike.chain.rpc import RPC

from gapguard import paths


class LayeredClient(http.Client):
    """Cache lookup: own dir, then each fallback dir (read-only). Misses go to the network and are written to the
    own dir only."""

    def __init__(self, cache_dir: Path, fallbacks: list[Path] | None = None, offline: bool = False, **kw):
        super().__init__(cache_dir=cache_dir, offline=offline, **kw)
        self.fallbacks = [Path(p) for p in (fallbacks or [])]
        self.cache_hits = 0
        self.cache_misses = 0

    def _cached_path(self, method, url, params, body) -> Path | None:
        own = self._key(method, url, params, body)
        if own.exists():
            return own
        rel = own.relative_to(self.cache_dir)
        for fb in self.fallbacks:
            if (fb / rel).exists():
                return fb / rel
        return None

    def is_cached(self, method, url, params=None, body=None) -> bool:
        return self._cached_path(method, url, params, body) is not None

    def request(self, method: str, url: str, *, body=None, params=None, cache: bool = True,
                parse_json: bool = True, **kw):
        if cache:
            p = self._cached_path(method, url, params, body)
            if p is not None:
                self.cache_hits += 1
                text = json.loads(p.read_text())["text"]
                return json.loads(text) if parse_json else text
        self.cache_misses += 1
        return super().request(method, url, body=body, params=params, cache=cache, parse_json=parse_json, **kw)


class CountingRPC(RPC):
    """Spike RPC with own header cache (seeded from the spike's) and CU counted only for live requests."""

    def __init__(self, url: str, client: LayeredClient, name: str, raw: Path = paths.RAW,
                 seed_headers: list[Path] | None = None):
        super().__init__(url, client=client, name=name)
        self._hdr_path = Path(raw) / "blocks" / f"headers_{name}.json"
        self._seed_headers = [Path(p) for p in (seed_headers or [])]
        self.cu_live = 0
        self.live_methods: Counter[str] = Counter()

    def _load_headers(self):
        if self._headers is None:
            h: dict[int, int] = {}
            for p in [*self._seed_headers, self._hdr_path]:
                if p.exists():
                    h.update({int(k): v for k, v in json.loads(p.read_text()).items()})
            self._headers = h

    def call(self, method: str, params: list, cache: bool = True, raw_error: bool = False):
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        live = not (cache and self.client.is_cached("POST", self.url, None, body))
        if live:
            self.live_methods[method] += 1
            if "alchemy" in self.url:
                self.cu_live += sconfig.CU.get(method, 26)
        return super().call(method, params, cache=cache, raw_error=raw_error)


def seeded_finder(ts_of: Callable[[int], int], head: int, known: dict[int, int], seed_paths: list[Path],
                  cache_path: Path) -> BlockFinder:
    """BlockFinder whose results start from the seed caches (read-only), overridden by its own cache."""
    f = BlockFinder(ts_of, head=head, known=known, cache_path=cache_path)
    for p in seed_paths:
        p = Path(p)
        if p.exists():
            for k, v in json.loads(p.read_text()).items():
                f.results.setdefault(int(k), v)
    return f


# ---------------- defaults (real network, used by builders, never by unit tests) ----------------
_offline = False
_client: LayeredClient | None = None
_rpc: CountingRPC | None = None


def set_offline(flag: bool):
    global _offline
    _offline = flag
    if _client is not None:
        _client.offline = flag


def client() -> LayeredClient:
    global _client
    if _client is None:
        _client = LayeredClient(cache_dir=paths.RAW / "cache", fallbacks=[sconfig.CACHE], offline=_offline)
    return _client


def base_rpc() -> CountingRPC:
    global _rpc
    if _rpc is None:
        _rpc = CountingRPC(sconfig.base_rpc(), client=client(), name="alchemy-base", raw=paths.RAW,
                           seed_headers=[sconfig.RAW / "blocks" / "headers_alchemy-base.json"])
    return _rpc


def finder(rpc: CountingRPC | None = None) -> BlockFinder:
    rpc = rpc or base_rpc()
    rpc._load_headers()
    head = max(rpc._headers) if client().offline else rpc.block_number()
    return seeded_finder(rpc.block_ts, head, dict(rpc._headers),
                         [sconfig.RAW / "blocks" / f"at_ts_{rpc.name}.json"],
                         paths.RAW / "blocks" / f"at_ts_{rpc.name}.json")
