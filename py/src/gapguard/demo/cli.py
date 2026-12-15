"""`gg demo …` subcommands (F09). Every subcommand that touches a chain goes through gapguard.demo.chain guards."""
from __future__ import annotations

import argparse


def register(sub) -> None:
    dm = sub.add_parser("demo", help="F09 testnet deployment and demo").add_subparsers(dest="sub")
    p = dm.add_parser("params", help="write contracts/script/config/*.json from their sources")
    p.add_argument("--check", action="store_true")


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
    print("usage: gg demo <subcommand> (see gg demo -h)")
    return 2
