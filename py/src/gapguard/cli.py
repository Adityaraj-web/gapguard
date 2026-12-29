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


def cmd_replay(args) -> int:
    from gapguard import io
    io.set_offline(True)
    if args.sub == "run":
        from gapguard.replay import run as RN
        cfgs = RN.select({"positions": args.positions if args.positions != "latest" else "",
                          "depth": args.depth if args.depth != "latest" else "",
                          "order": args.order if args.order != "size" else "", "m": args.m if args.m != "1" else ""})
        r = RN.run(cfgs)
        print({"seconds": r["seconds"], "runs": r["runs"]})
        return 0
    if args.sub == "report":
        from gapguard.replay import report
        r = report.run()
        print(r["changed"])
        print(r["headline"])
        return 0
    if args.sub == "check":
        from gapguard.replay import check
        r = check.run()
        for s in r["snapshots"]:
            print(f"  {s['snapshot']:32s} n_debt {s['n_debt']:4d}  max|dHF| {s['max_abs_diff']:.3e}  "
                  f"max|d avg_cf| {s['max_avg_cf_diff']:.3e}  fails {s['n_fails']}  "
                  f"after D1: off rows {s['after_d1']['n_off_rows']} fails {s['after_d1']['n_fails']} "
                  f"max|dHF| {s['after_d1']['max_abs_diff']:.2e}  no-debt avg_cf mismatch {s['no_debt_avg_cf_mismatch']}")
        print(f"  price mismatches {len(r['price_mismatches'])}  B7 missing {r['b7_missing_depth']}  "
              f"non-concave curves {len(r['non_concave'])}  free-money violations {r['free_money_violations']}")
        print("OK" if r["ok"] else "FAIL: stop and report (F08-plan §2.2)")
        return 0 if r["ok"] else 1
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
    rp = sub.add_parser("replay").add_subparsers(dest="sub")
    rr = rp.add_parser("run")
    rr.add_argument("--positions", choices=["latest", "all3"], default="latest")
    rr.add_argument("--depth", choices=["latest", "median", "worst", "qty"], default="latest")
    rr.add_argument("--order", choices=["size", "random"], default="size")
    rr.add_argument("--m", default="1", help="comma list, e.g. 1,2,4")
    rp.add_parser("report")
    rp.add_parser("check")
    dc = sub.add_parser("docs").add_subparsers(dest="sub").add_parser("check")
    dc.add_argument("--external", action="store_true", help="also request each outside URL once")
    from gapguard.demo import cli as demo_cli
    demo_cli.register(sub)
    args = ap.parse_args(argv)
    if args.cmd == "demo":
        return demo_cli.dispatch(args)
    if args.cmd == "replay" and args.sub:
        return cmd_replay(args)
    if args.cmd == "model" and args.sub:
        return cmd_model(args)
    if args.cmd == "data" and args.sub == "build":
        return cmd_build(args)
    if args.cmd == "data" and args.sub == "check":
        return cmd_check(args)
    if args.cmd == "docs" and args.sub:
        from gapguard.docscheck import run as docs_run
        return docs_run.cmd(args.external)
    if args.cmd == "schedule":
        return cmd_schedule(args)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
