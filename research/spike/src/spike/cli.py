"""CLI: uv run spike <s1..s8|all|snapshot> [--offline]."""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="spike")
    p.add_argument("step", choices=["s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "all", "snapshot", "report"])
    p.add_argument("--offline", action="store_true", help="cache only; a miss is an error")
    p.add_argument("--refresh", action="store_true", help="re-fetch price data")
    p.add_argument("--backfill-only", action="store_true")
    p.add_argument("--collect-only", action="store_true")
    p.add_argument("--out", default=None)
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    from spike import http
    http.set_offline(a.offline)
    from spike import steps
    return steps.run(a)


if __name__ == "__main__":
    sys.exit(main())
