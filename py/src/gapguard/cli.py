"""CLI `gg`."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

ORDER = ["P2", "P4", "P3", "P5", "P6", "P7", "P8"]   # dependency order (plan §5)


def steps():
    from gapguard.data import closures, depth, dex, manifest, oracle_reopen, positions, signals

    def p7(ctx):
        df = positions.load()
        return {"rows": len(df), "snapshots": int(df.block.nunique()), "kinds": df.groupby("kind").block.nunique().to_dict(),
                "writes": "none (loader only)"}
    return {"P2": closures.build, "P4": oracle_reopen.build, "P3": signals.build, "P5": dex.build, "P6": depth.build,
            "P7": p7, "P8": manifest.build}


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


def cmd_check(args) -> int:
    from gapguard import io
    from gapguard.build import Ctx
    from gapguard.data import manifest
    io.set_offline(True)
    probs = manifest.check(Ctx(now=datetime.now(timezone.utc), offline=True))
    for p in probs:
        print(f"FAIL {p}")
    print("data check: " + ("OK (schemas, manifest hashes, on-chain block/ts, P2 agreement, P3 F01 regression 408/408, addresses)"
                            if not probs else f"{len(probs)} problem(s)"))
    return 1 if probs else 0


def cmd_schedule(args) -> int:
    import json

    from gapguard import paths
    from gapguard.data import manifest
    from spike.timeutil import parse_iso
    now = parse_iso(args.now) if args.now else datetime.now(timezone.utc)
    sched = json.loads((paths.SCHEDULE / "closures_upcoming.json").read_text())
    print(manifest.format_closures(manifest.next_closures(sched, now, args.n)))
    return 0


def cmd_model(args) -> int:
    from gapguard import io
    io.set_offline(True)
    import importlib
    mod = {"fit": "fit", "eval": "evaluate", "vectors": "vectors", "report": "report"}[args.sub]
    print(importlib.import_module(f"gapguard.model.{mod}").run())
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gg")
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("data").add_subparsers(dest="sub")
    b = d.add_parser("build")
    b.add_argument("--offline", action="store_true")
    b.add_argument("--only", default="")
    d.add_parser("check")
    sc = sub.add_parser("schedule")
    sc.add_argument("--now", default="", help="ISO time (default: now)")
    sc.add_argument("-n", type=int, default=5)
    m = sub.add_parser("model").add_subparsers(dest="sub")
    for name in ("fit", "eval", "vectors", "report"):
        m.add_parser(name)
    args = ap.parse_args(argv)
    if args.cmd == "model" and args.sub:
        return cmd_model(args)
    if args.cmd == "data" and args.sub == "build":
        return cmd_build(args)
    if args.cmd == "data" and args.sub == "check":
        return cmd_check(args)
    if args.cmd == "schedule":
        return cmd_schedule(args)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
