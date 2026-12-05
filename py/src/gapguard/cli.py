"""CLI `gg`."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

ORDER = ["P2", "P4", "P3", "P5", "P6", "P7", "P8"]   # dependency order (plan §5)


def steps():
    from gapguard.data import closures, depth, dex, oracle_reopen, signals
    return {"P2": closures.build, "P4": oracle_reopen.build, "P3": signals.build, "P5": dex.build, "P6": depth.build}


def cmd_build(args) -> int:
    from gapguard import io
    from gapguard.build import Ctx
    io.set_offline(args.offline)
    ctx = Ctx(now=datetime.now(timezone.utc), offline=args.offline)
    reg = steps()
    only = [s.strip().upper() for s in args.only.split(",")] if args.only else ORDER
    for s in ORDER:
        if s in only and s in reg:
            print(f"== {s}")
            print(f"   {reg[s](ctx)}")
    print(f"changed: {ctx.changed or 'nothing'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gg")
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("data").add_subparsers(dest="sub")
    b = d.add_parser("build")
    b.add_argument("--offline", action="store_true")
    b.add_argument("--only", default="")
    args = ap.parse_args(argv)
    if args.cmd == "data" and args.sub == "build":
        return cmd_build(args)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
