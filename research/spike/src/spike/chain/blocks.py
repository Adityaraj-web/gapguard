"""Block-by-timestamp search: the first block whose timestamp >= T.

Rate-free: uses only header timestamps. Known headers (any cached ones) narrow the bracket; interpolation
steps alternate with bisection steps, so the read count stays logarithmic even across the Denim switch
(2 s -> 200 ms blocks, ~5 blocks per whole-second timestamp).
"""
from __future__ import annotations

import bisect
import json
from pathlib import Path
from typing import Callable


class BlockFinder:
    def __init__(self, ts_of: Callable[[int], int], head: int, known: dict[int, int] | None = None,
                 cache_path: Path | None = None):
        self._ts_of = ts_of
        self.head = head
        self.known: dict[int, int] = dict(known or {})
        self.cache_path = Path(cache_path) if cache_path else None
        self.results: dict[int, int] = {}
        if self.cache_path and self.cache_path.exists():
            self.results = {int(k): v for k, v in json.loads(self.cache_path.read_text()).items()}

    def ts(self, n: int) -> int:
        if n not in self.known:
            self.known[n] = self._ts_of(n)
        return self.known[n]

    def save(self):
        if self.cache_path:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps({str(k): v for k, v in sorted(self.results.items())}))

    def block_at(self, T: int) -> int:
        T = int(T)
        if T in self.results and self.results[T] <= self.head:
            return self.results[T]
        if T > self.ts(self.head):
            raise ValueError(f"T={T} is after head ts {self.ts(self.head)}")
        if self.ts(0) >= T:
            return 0
        # bracket from known headers: ts(lo) < T <= ts(hi)
        lo, hi = 0, self.head
        ks = sorted(k for k in self.known if 0 <= k <= self.head)
        for k in ks:
            t = self.known[k]
            if t < T and k > lo:
                lo = k
            elif t >= T and k < hi:
                hi = k
        step = 0
        while hi - lo > 1:
            tlo, thi = self.ts(lo), self.ts(hi)
            if step % 2 == 0 and thi > tlo:
                g = lo + int((T - tlo) * (hi - lo) / (thi - tlo))
                g = min(max(g, lo + 1), hi - 1)
            else:
                g = (lo + hi) // 2
            if self.ts(g) < T:
                lo = g
            else:
                hi = g
            step += 1
        self.results[T] = hi
        return hi


def finder_for(rpc, cache_name: str = "at_ts") -> BlockFinder:
    """BlockFinder over an RPC, seeded with every cached header; results cached to data/raw/blocks/."""
    from spike import config
    rpc._load_headers()
    head = rpc.block_number()
    return BlockFinder(rpc.block_ts, head=head, known=dict(rpc._headers),
                       cache_path=config.RAW / "blocks" / f"{cache_name}_{rpc.name}.json")
