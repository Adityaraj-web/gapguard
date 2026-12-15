"""F08 B8: runtime of the full pre-registered grid on a synthetic full-size fixture (618 synthetic positions per
snapshot name, real gaps, real depth, real closure calendar). Reads no real positions; writes nothing.

    uv run python scripts/diag_f08_timing.py
"""
from __future__ import annotations

import time
import zlib

from gapguard.replay import inputs as IN
from gapguard.replay import run as RN
from gapguard.replay import synthetic as SY


def main() -> int:
    t0 = time.time()
    ds = IN.load_dataset()
    ctx = RN.context(ds, book_loader=lambda name: SY.book(name, n=618, seed=zlib.crc32(name.encode()) % 1000))
    print(f"context (dataset, LOCO, real-weekend list): {time.time() - t0:.1f} s")
    r = RN.run(ctx=ctx, write=False)
    total = time.time() - t0
    print(f"grid: {r['seconds']:.1f} s; total incl. context {total:.1f} s (budget 900 s)")
    for k, v in r["timing"].items():
        print(f"  {k:18s} {v:7.1f} s")
    return 0 if total < 900 else 1


if __name__ == "__main__":
    raise SystemExit(main())
