"""`gg demo …` subcommands (F09). Every subcommand that touches a chain goes through gapguard.demo.chain guards."""
from __future__ import annotations

import argparse


def register(sub) -> None:
    dm = sub.add_parser("demo", help="F09 testnet deployment and demo").add_subparsers(dest="sub")
    p = dm.add_parser("params", help="write contracts/script/config/*.json from their sources")
    p.add_argument("--check", action="store_true")
    dm.add_parser("select", help="E3 rule: write py/demo/scenarios/*.json and selection.csv (offline)")
    pr = dm.add_parser("predict", help="predict a scenario in integer units (E4), offline")
    pr.add_argument("--scenario", required=True)
    pr.add_argument("--wallets", default="", help="wallets JSON (role → address); default: placeholder addresses")


def dispatch(args: argparse.Namespace) -> int:
    if args.sub == "params":
        from gapguard.demo import params
        if args.check:
            probs = params.check()
            for x in probs:
                print(f"FAIL {x}")
            print("params: in sync" if not probs else "params: run `uv run gg demo params`")
            return 1 if probs else 0
        print("wrote", ", ".join(params.write()))
        return 0
    if args.sub == "select":
        from gapguard import io
        io.set_offline(True)
        from gapguard.demo import build
        print(build.build_all())
        return 0
    if args.sub == "predict":
        import json
        from gapguard.demo import build, predict, scenario, summary
        w = json.loads(open(args.wallets).read())["wallets"] if args.wallets else build.PLACEHOLDER_WALLETS
        p = predict.predict(scenario.load(args.scenario), w)
        print(summary.expected_text(p))
        return 0
    print("usage: gg demo <subcommand> (see gg demo -h)")
    return 2
