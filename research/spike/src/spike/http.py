"""Polite cached HTTP client.

- per-host minimum interval (rate limit)
- retry with exponential backoff + jitter on 429/5xx/timeouts, honours Retry-After
- disk cache keyed by sha256(method+url+params+body); offline mode = cache only
- request counters per host
"""
from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import httpx

from spike import config

RATE = {  # host -> max requests per second
    "base-mainnet.g.alchemy.com": 10.0,
    "robinhood-testnet.g.alchemy.com": 10.0,
    "api.v4.aave.com": 2.0,
}
DEFAULT_RATE = 1.0


class OfflineMiss(RuntimeError):
    pass


class HTTPFailure(RuntimeError):
    def __init__(self, status: int, text: str):
        super().__init__(f"HTTP {status}: {text[:300]}")
        self.status = status
        self.text = text


_client: httpx.Client | None = None


def _transport(method, url, headers, body, params, timeout):
    """The only function that performs network I/O."""
    global _client
    if _client is None:
        _client = httpx.Client(follow_redirects=True, headers={"User-Agent": "gapguard-spike/0.1"})
    r = _client.request(method, url, headers=headers, content=body, params=params, timeout=timeout)
    return r.status_code, dict(r.headers), r.text


class Client:
    def __init__(self, cache_dir: Path | None = None, offline: bool = False, max_tries: int = 6):
        self.cache_dir = Path(cache_dir or config.CACHE)
        self.offline = offline
        self.max_tries = max_tries
        self.counts: Counter[str] = Counter()
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def _key(self, method, url, params, body) -> Path:
        h = hashlib.sha256(json.dumps([method, url, params, body], sort_keys=True, default=str).encode()).hexdigest()
        return self.cache_dir / (urlparse(url).hostname or "x") / h[:2] / f"{h}.json"

    def _wait(self, host: str):
        rate = RATE.get(host, DEFAULT_RATE)
        with self._lock:
            now = time.monotonic()
            nxt = self._last.get(host, 0) + 1.0 / rate
            if now < nxt:
                time.sleep(nxt - now)
            self._last[host] = time.monotonic()

    def request(self, method: str, url: str, *, body=None, params=None, cache: bool = True,
                parse_json: bool = True, timeout: float = 60.0, ok_statuses=(200,)):
        path = self._key(method, url, params, body)
        if cache and path.exists():
            text = json.loads(path.read_text())["text"]
            return json.loads(text) if parse_json else text
        if self.offline:
            raise OfflineMiss(f"{method} {config.host_of(url)} not in cache")
        host = urlparse(url).hostname or "?"
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        delay = 1.0
        last_err = None
        for attempt in range(self.max_tries):
            self._wait(host)
            self.counts[host] += 1
            try:
                status, hdrs, text = _transport(method, url, headers, payload, params, timeout)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_err = HTTPFailure(0, repr(e))
                time.sleep(delay + random.random() * 0.5)
                delay = min(delay * 2, 32)
                continue
            if status in ok_statuses:
                if cache:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    tmp = path.with_suffix(".tmp")
                    tmp.write_text(json.dumps({"url_host": host, "fetched": time.time(), "text": text}))
                    tmp.replace(path)
                return json.loads(text) if parse_json else text
            last_err = HTTPFailure(status, text)
            if status == 429 or status >= 500:
                ra = {k.lower(): v for k, v in hdrs.items()}.get("retry-after")
                wait = float(ra) if ra and ra.replace(".", "").isdigit() else delay + random.random() * 0.5
                time.sleep(wait)
                delay = min(delay * 2, 32)
                continue
            raise last_err
        raise last_err  # type: ignore[misc]

    def post_json(self, url, body, **kw):
        return self.request("POST", url, body=body, **kw)

    def get_json(self, url, params=None, **kw):
        return self.request("GET", url, params=params, **kw)

    def get_text(self, url, params=None, **kw):
        return self.request("GET", url, params=params, parse_json=False, **kw)


_default: Client | None = None
_offline = False


def set_offline(flag: bool):
    global _offline, _default
    _offline = flag
    if _default is not None:
        _default.offline = flag


def client() -> Client:
    global _default
    if _default is None:
        _default = Client(offline=_offline)
    return _default
