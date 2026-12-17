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

    def target(p):
        g = p.add_mutually_exclusive_group(required=True)
        g.add_argument("--dry-run", action="store_true", help="Anvil fork of 46630 at 127.0.0.1 (local-fixture.sh start)")
        g.add_argument("--chain", type=int, help="46630 only: the owner's testnet run (D-019)")
        p.add_argument("--rpc", default="http://127.0.0.1:8545", help="dry run only; must be http://127.0.0.1")

    target(dm.add_parser("deploy", help="Deploy.s.sol + Schedule.s.sol live (shadow registry only, Q7)"))
    f = dm.add_parser("fund", help="Fund.s.sol: top every wallet up to its 3x budget from the deployer")
    target(f)
    r = dm.add_parser("run", help="one demo weekend: predict, seed, window, bands, cross, fallback, compare")
    target(r)
    r.add_argument("--scenario", required=True)
    target(dm.add_parser("reset", help="close positions and return stock tokens to the deployer (Q8)"))
    target(dm.add_parser("verify", help="code hashes and wiring of the deployment (read-only)"))
    b = dm.add_parser("budget", help="ETH per wallet: Anvil gas x gas price x 3 (F4)")
    b.add_argument("--live", action="store_true", help="read-only on 46630: eth_gasPrice and eth_estimateGas of the creations")
    sm = dm.add_parser("summary", help="re-render summary.md from a run's saved files (offline)")
    sm.add_argument("--scenario", required=True)
    g2 = sm.add_mutually_exclusive_group(required=True)
    g2.add_argument("--dry-run", action="store_true")
    g2.add_argument("--chain", type=int)
    w = dm.add_parser("wallets", help="write deployments/wallets.robinhood-testnet.json (public addresses only)")
    w.add_argument("--cre-address", required=True, help="the CRE wallet's address (its key stays in cre/.env)")
    w.add_argument("--expect-deployer", required=True,
                   help="the dev wallet address gapguard-dev must resolve to (stops on any other)")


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
    if args.sub in ("deploy", "fund", "run", "reset", "verify"):
        return _chain_cmd(args)
    if args.sub == "budget":
        return _budget(args)
    if args.sub == "wallets":
        return _wallets(args)
    if args.sub == "summary":
        from gapguard.demo import runner
        if not args.dry_run and args.chain != 46630:
            raise SystemExit("summary: --dry-run or --chain 46630")
        out = runner.RUNS / ("anvil" if args.dry_run else "testnet") / args.scenario / "summary.md"
        out.write_text(runner.render_summary(args.scenario, args.dry_run))
        print("wrote", out)
        return 0
    print("usage: gg demo <subcommand> (see gg demo -h)")
    return 2


def _ctx(args):
    from gapguard.demo import runner
    if not args.dry_run and args.chain != 46630:
        raise SystemExit(f"refusing chain {args.chain}: only --dry-run (Anvil) or --chain 46630 (D-019, E7)")
    return runner.Ctx(dry=args.dry_run, rpc_url=args.rpc if args.dry_run else None)


def _chain_cmd(args) -> int:
    import json
    from gapguard.demo import budget, runner
    cx = _ctx(args)
    if args.sub == "deploy":
        out = runner.deploy(cx)
        print(json.dumps(out["wallets"], indent=1))
    elif args.sub == "fund":
        if cx.dry:
            bal = runner.fund(cx, {r: runner.DRY_FUND_TARGET for r in cx.wallets}, 0)
        else:
            from gapguard.demo import l1
            gp = cx.rpc.gas_price()
            rep = budget.live_report(l1.costs(l1.transactions(), l1.Pricer(cx.rpc)), gp,
                                     balances={r: cx.rpc.balance(a) for r, a in cx.wallets.items()},
                                     max_fee=l1.live_max_fee(cx.rpc)["maxFee"])
            tg = rep["fund_target_wei_per_wallet"]      # budget; the CRE wallet: + one write's upfront (10M × maxFee)
            bal = runner.fund(cx, {r: tg.get(r, 0) for r in cx.wallets if r != "deployer"}, tg.get("deployer", 0))
        print(json.dumps(bal, indent=1))
    elif args.sub == "run":
        res = runner.run(cx, args.scenario)
        print(json.dumps({k: v for k, v in res.items() if k != "gas"}, indent=1))
    elif args.sub == "reset":
        runner.reset(cx)
    elif args.sub == "verify":
        res = budget.verify(cx.rpc, cx.dep())
        for r in res:
            print(f"{'PASS' if r['ok'] else 'FAIL'} {r['check']} {r['detail']}")
        return 0 if all(r["ok"] for r in res) else 1
    return 0


def _budget(args) -> int:
    """Offline: Anvil gas × the D3 gas price × 3 → runs/anvil/budget.json. --live (read-only on 46630): per
    transaction Anvil exec + live L1 gas (NodeInterface eth_call), × eth_gasPrice × 3, the upfront floors at
    maxFee = 2 × base fee + eth_maxPriorityFeePerGas (CRE: gasLimit 10M per write), against every wallet's
    eth_getBalance at the same block → runs/testnet/budget.json."""
    import json
    import os
    from gapguard.demo import budget, chain, l1
    if args.live:
        url = os.environ.get("RH_TESTNET_RPC_URL") or ""
        if not url:
            raise SystemExit("RH_TESTNET_RPC_URL is not set")
        rpc = chain.Rpc(url)
        chain.guard_testnet(url, rpc.client(), rpc.chain_id())
        blk = rpc.block("latest")
        tag = blk["number"]                       # every read at one block
        gp = int(rpc.call("eth_gasPrice", []), 16)
        pr = l1.Pricer(rpc, block=tag)
        rows = l1.costs(l1.transactions(), pr)
        from gapguard.demo import runner
        wallets, _ = runner.testnet_wallets()
        bal = {r: int(rpc.call("eth_getBalance", [a, tag]), 16) for r, a in wallets.items()}
        fee = l1.live_max_fee(rpc, block=tag)
        rep = budget.live_report(rows, gp, balances=bal, max_fee=fee["maxFee"])
        rep["max_fee_reads"] = fee
        rep["block"] = {"number": int(tag, 16), "timestamp": int(blk["timestamp"], 16)}
        rep["gas_price_source"] = f"eth_gasPrice on 46630 at block {int(tag, 16)} (read-only)"
        rep["node_interface"] = pr.facts
        rep["live_fee_reads"] = budget.fee_reads(rpc, "0x" + "ad" * 20)   # any value-0 sender
        rep["largest_transactions"] = [{k: r[k] for k in ("run", "step", "role", "anvil_gas", "l1_gas", "total")}
                                       for r in sorted(rows, key=lambda r: -r["total"])[:10]]
    else:
        gp = json.loads(budget.DIAG_GAS.read_text())["gas_price_wei"]
        rep = budget.report(gp)
        rep["gas_price_source"] = str(budget.DIAG_GAS.name)
    out = budget.budget_path(args.live)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=1) + "\n")
    print(json.dumps(rep, indent=1))
    print(f"wrote {out}")
    return 0 if rep["ok"] else 1


def _wallets(args) -> int:
    import json
    import os
    import subprocess
    from gapguard.demo import book, runner
    pw = os.environ.get("ETH_PASSWORD")
    if not pw:
        raise SystemExit("ETH_PASSWORD (path of the keystore password file) is not set")
    w, ks = {}, book.keystores()
    for r in ks:
        out = subprocess.run(["cast", "wallet", "address", "--account", ks[r], "--password-file", pw],
                             capture_output=True, text=True, check=True).stdout.strip()
        w[r] = out
    if w["deployer"].lower() != args.expect_deployer.lower():
        raise SystemExit(f"gapguard-dev resolves to {w['deployer']}, not {args.expect_deployer}: wrong key imported")
    if args.cre_address.lower() in {a.lower() for a in w.values()}:
        raise SystemExit("the CRE wallet must be its own address, not one of the 11 keystores")
    w["cre"] = args.cre_address
    p = runner.DEPLOYMENTS / "wallets.robinhood-testnet.json"
    p.write_text(json.dumps({"note": "public addresses only; keys stay in the encrypted keystores and cre/.env",
                             "wallets": w, "keystores": ks}, indent=1) + "\n")
    print(f"wrote {p}")
    return 0
