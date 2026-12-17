"""`gg demo deploy | fund | run | reset | budget | verify` (F09 plan §4–§6).

Every action is decided from chain state (liquidate what is under HF 1 after crossEndsAt, claim the active bids,
withdraw the surplus that exists); the prediction supplies only the demand bids (E2) and the expectations that the
observation is compared with (E4). Any model ↔ chain difference stops the run and writes compare.json.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from eth_utils import keccak, to_checksum_address

from gapguard import paths
from gapguard.demo import book as BK
from gapguard.demo import chain as CH
from gapguard.demo import compare as CMP
from gapguard.demo import gas as GS
from gapguard.demo import invariants as INV
from gapguard.demo import l1 as L1
from gapguard.demo import observe as OB
from gapguard.demo import predict as PR
from gapguard.demo import scenario as SC
from gapguard.demo import steps as STP
from gapguard.demo import summary as SM
from gapguard.demo import wconfig as WC

DEPLOYMENTS = paths.REPO / "deployments"
RUNS = paths.PY / "demo" / "runs"
DEMO_BASE = 90_000_000
FAUCET_SLOT_BASE = 0x52c63247e1f47db19d5ce0460030c497f067ca4cebf71ba98eeadabe20bace00  # OZ v5 ERC20 _balances (D1)
DRY_DEPLOYER_ETH = 10**18          # fork-only top-up of the deployer; Fund.s.sol then funds the others
DRY_FUND_TARGET = 10**16           # per wallet on the fork (gas there is what is measured, not the ETH)


class Mismatch(RuntimeError):
    pass


# ---------------------------------------------------------------- wallets
def dry_wallets() -> dict[str, str]:
    """Deterministic, keyless addresses for the Anvil dry run (impersonated). Never used on a real chain."""
    return {r: to_checksum_address(keccak(text=f"gapguard-f09-dryrun/{r}")[-20:]) for r in BK.ROLES}


def testnet_wallets() -> tuple[dict[str, str], dict[str, str]]:
    """deployments/wallets.robinhood-testnet.json: {"wallets": {role: address}, "keystores": {role: name}} (public)."""
    j = json.loads((DEPLOYMENTS / "wallets.robinhood-testnet.json").read_text())
    w = {r: to_checksum_address(a) for r, a in j["wallets"].items()}
    missing = [r for r in BK.ROLES if r not in w]
    if missing:
        raise SystemExit(f"wallets file lacks roles {missing}")
    acc = {w[r]: j["keystores"][r] for r in BK.ROLES if r != "cre"}
    return w, acc


def testnet_url(env, chain_id) -> str:
    """The one RPC URL of every testnet read, forge script and cast send: RH_TESTNET_RPC_URL. Refused if empty or if
    eth_chainId there (read-only) is not 46630. Never printed."""
    url = (env.get("RH_TESTNET_RPC_URL") or "").strip()
    if not url:
        raise SystemExit("RH_TESTNET_RPC_URL is not set (repo-root .env)")
    cid = chain_id(url)
    if cid != CH.TESTNET:
        raise SystemExit(f"RH_TESTNET_RPC_URL answers eth_chainId {cid}, not {CH.TESTNET}")
    return url


def refuse_foreign_forge_files(wallets: dict[str, str], root: Path | None = None) -> None:
    """Testnet only: refuse to start while contracts/{broadcast,cache}/*/46630 holds a run that is not a testnet run
    of these wallets (e.g. an Anvil dry run of the 46630 fork). Nothing is moved or deleted."""
    bad = STP.foreign_forge_dirs(wallets.values(), root=root or STP.CONTRACTS)
    if bad:
        base = root or STP.CONTRACTS
        raise SystemExit("testnet: forge files from a non-testnet run share the 46630 folders; move them aside by hand "
                         "first:\n" + "\n".join(f"  contracts/{d.relative_to(base)}" for d in bad))


def _written_cre_limits() -> dict:
    """gasLimit of the config the runner wrote for this run (run.sh demo reads the same file)."""
    return json.loads(WC.config_path("demo").read_text())["gasLimit"]


class Preflight:
    """E6/Q18: before every testnet send, each sender must pass the node's upfront check, balance ≥ gasLimit ×
    maxFeePerGas, with maxFee = 2 × the live base fee + tip (l1.live_max_fee). Per sender:
    - CRE (`cre …` steps): l1.cre_floor over the run's remaining CRE writes, gasLimit from the config the runner
      wrote (10M per write), costs = dry-run execution + live L1 gas × the live gas price.
    - cast send (gas_limit given): that gas limit × maxFee.
    - forge: its largest step, Σ (exec + live L1) × 1.3 × maxFee (l1.forge_need).
    L1 gas comes from NodeInterface (cached 60 s). Otherwise stop before anything is sent. rows: l1.transactions().
    Only the senders are checked, so deploy and fund run before the other wallets hold ETH. `run` names the
    scenario whose CRE writes remain; runner.run sets it."""

    def __init__(self, rpc, wallets: dict[str, str], rows: list[dict], pricer=None, cre_limits=None):
        self.rpc = rpc
        self.role_of = {STP.akey(a): r for r, a in wallets.items()}
        self.pricer = pricer or L1.Pricer(rpc)
        self.cre_limits = cre_limits or _written_cre_limits
        self.by_role: dict[str, list[dict]] = {}
        for r in rows:
            self.by_role.setdefault(r["role"], []).append(r)
        self.run: str | None = None

    def _need(self, step: str, role: str, gp: int, mf: int, gas_limit: int | None, limits) -> tuple[int, str]:
        if gas_limit is not None:
            return gas_limit * mf, f"gasLimit {gas_limit:,} × maxFee {mf}"
        if role == "cre" and step.startswith("cre "):
            if self.run is None:
                raise RuntimeError(f"preflight: CRE step {step!r} outside a scenario run")
            lim = limits or self.cre_limits()
            rows = L1.costs([r for r in self.by_role.get("cre", []) if r["run"] == self.run], self.pricer)
            return (L1.cre_floor(rows, step, gp, mf, lim),
                    f"gasLimit {L1.cre_limit(step, lim):,} × maxFee {mf} + the run's remaining CRE writes")
        if role in self.by_role:
            return L1.forge_need(L1.costs(self.by_role[role], self.pricer), mf)[role], f"forge, maxFee {mf}"
        return 0, ""

    def __call__(self, step: str, senders: list[str], gas_limit: int | None = None, limits=None,
                 label: str | None = None) -> None:
        gp = self.rpc.gas_price()
        mf = L1.live_max_fee(self.rpc)["maxFee"]
        need, have = {}, {}
        for a in dict.fromkeys(STP.akey(x) for x in senders):
            role = self.role_of.get(a)
            if role is None:
                continue
            n, why = self._need(step, role, gp, mf, gas_limit, limits)
            if n:
                k = f"{role} {a} ({why})"
                need[k], have[k] = n, self.rpc.balance(a)
        GS.preflight(label or step, need, 1, have, factor=1)

    def run_start(self, sid: str, cre: str) -> None:
        """Before a run touches the chain: the CRE wallet must cover every CRE write of the run, at the gas limits
        the runner is about to write (a stop at the first band would abandon a scheduled window)."""
        self.run = sid
        self(L1.CRE_STEPS[0], [cre], limits=WC.GAS_LIMIT, label=f"start of run {sid} (CRE floor)")


def testnet_preflight(rpc, wallets: dict[str, str], rows: list[dict], pricer=None, cre_limits=None) -> Preflight:
    return Preflight(rpc, wallets, rows, pricer=pricer, cre_limits=cre_limits)


def live_testnet_gas_price() -> dict:
    """Dry run only: one read-only eth_gasPrice on 46630 (owner-approved), used as the fork tip so the fork charges
    about the testnet price. The RPC URL is never printed or recorded."""
    url = os.environ.get("RH_TESTNET_RPC_URL") or ""
    if not url:
        raise SystemExit("dry run: RH_TESTNET_RPC_URL is not set (needed for one read-only eth_gasPrice on 46630)")
    rpc = CH.Rpc(url)
    CH.guard_testnet(url, rpc.client(), rpc.chain_id())
    b = rpc.block("latest")
    return {"eth_gasPrice_wei": rpc.gas_price(), "source": "eth_gasPrice on 46630 (read-only), used as the dry-run tip",
            "block": int(b["number"], 16), "timestamp": int(b["timestamp"], 16)}


# ---------------------------------------------------------------- context
class Ctx:
    def __init__(self, dry: bool, rpc_url: str | None, log=print):
        self.dry = dry
        self.log = log
        if dry:
            url = rpc_url or "http://127.0.0.1:8545"
            self.rpc = CH.Rpc(url)
            CH.guard_dry(url, self.rpc.client(), self.rpc.chain_id())
            if self.rpc.chain_id() != CH.TESTNET:
                raise CH.GuardError("dry run needs the Anvil fork of 46630 (cre/scripts/local-fixture.sh start)")
            self.network, self.mode = "local-fork", "dry"
            self.wallets, accounts = dry_wallets(), {}
            self.rpc.call("anvil_autoImpersonateAccount", [True])
            self.fee = live_testnet_gas_price()
            tip = self.fee["eth_gasPrice_wei"]
        else:
            url = testnet_url(os.environ, lambda u: CH.Rpc(u).chain_id())
            self.rpc = CH.Rpc(url)
            CH.guard_testnet(url, self.rpc.client(), self.rpc.chain_id())
            self.network, self.mode = "robinhood-testnet", "testnet"
            self.wallets, accounts = testnet_wallets()
            refuse_foreign_forge_files(self.wallets)
            self.fee, tip = {"source": "testnet: forge, cast and the CRE take fees from the RPC; no tip is passed"}, None
        self.x = STP.Exec(self.mode, self.rpc, url, self.network, self.wallets, accounts, log=log, tip=tip)
        if not dry:
            self.x.preflight = testnet_preflight(self.rpc, self.wallets, L1.transactions())
        self.dep_path = DEPLOYMENTS / f"{self.network}.json"
        self.runs = RUNS / ("anvil" if dry else "testnet")

    def dep(self) -> dict:
        return json.loads(self.dep_path.read_text())

    def chain(self) -> OB.Chain:
        return OB.Chain(self.rpc, self.dep())

    def w(self, r: str) -> str:
        return self.wallets[r]


# ---------------------------------------------------------------- deploy / fund
def deploy(cx: Ctx) -> dict:
    x = cx.x
    if cx.dry and cx.rpc.balance(cx.w("deployer")) < DRY_DEPLOYER_ETH:
        cx.rpc.call("anvil_setBalance", [cx.w("deployer"), hex(DRY_DEPLOYER_ETH)])
    dep = cx.w("deployer")
    x.step("deploy", x.forge, "script/Deploy.s.sol:Deploy", "run(string)", [cx.network], [dep])
    x.step("schedule-live", x.forge, "script/Schedule.s.sol:ScheduleScript", "live(string)", [cx.network], [dep])
    if not cx.dry:                                         # E9: never write Anvil addresses into the committed config
        cx.log(f"  wired {WC.wire_shadow(cx.dep()).name}: registry and bandReceiver = ShadowBandRegistry")
    out = {"fee": cx.fee, "steps": GS.per_step(x.records), "wallets": _roles(cx, GS.per_wallet(x.records))}
    _write(cx.runs / "deploy" / "gas.json", out)
    _write(cx.runs / "deploy" / "txs.json", [{"step": r["step"], **t} for r in x.records for t in r["txs"]])
    return out


def fund(cx: Ctx, targets: dict[str, int], deployer_keep: int) -> dict:
    roles = [r for r in BK.ROLES if r not in ("deployer",) and r in targets]
    ws = [cx.w(r) for r in roles]
    arr = lambda v: "[" + ",".join(str(i) for i in v) + "]"     # noqa: E731
    cx.x.step("fund", cx.x.forge, "script/Fund.s.sol:Fund", "run(string,address[],uint256[],uint256)",
              [cx.network, arr(ws), arr([targets[r] for r in roles]), str(deployer_keep)], [cx.w("deployer")])
    return {r: cx.rpc.balance(cx.w(r)) for r in BK.ROLES}


# ---------------------------------------------------------------- the run
def run(cx: Ctx, sid: str, stop_on_mismatch: bool = True) -> dict:
    s = SC.load(sid)
    x, log = cx.x, cx.log
    x.records.clear()
    pred = PR.predict(s, cx.wallets)
    expect = OB.project(pred)
    ch = cx.chain()
    dep_addr = cx.w("deployer")
    out_dir = cx.runs / sid
    log(f"[{SC.LABEL}]\nscenario {sid}: {cx.mode} on {cx.network}")
    _write(out_dir / "prediction.json", pred)
    if isinstance(x.preflight, Preflight):                     # testnet: CRE floor before anything is sent
        x.preflight.run_start(sid, cx.w("cre"))

    _await_previous_window(cx, ch)                             # a rerun after a stop: the old window must be over
    _reset_if_needed(cx, ch)
    if cx.dry:
        _fork_faucet(cx, ch)                                   # fork only: one faucet claim (5 TSLA, 5 AMZN)
        if cx.rpc.balance(cx.w("lender")) == 0:
            fund(cx, {r: DRY_FUND_TARGET for r in BK.ROLES}, 0)
    bad0 = ch.view("GapguardMarket", "badDebt")

    # anchor + seed + pre-check
    for t in SC.TICKERS:
        x.step(f"anchor {t}", x.forge, "script/Demo.s.sol:Demo", "push(string,string,int256)",
               [cx.network, t, str(s["tickers"][t]["anchor"])], [dep_addr])
    plan = BK.seed_plan(s, cx.wallets, PR.market())
    plan_path = DEPLOYMENTS / f"{cx.network}.seed.json"
    plan_path.write_text(json.dumps(plan, indent=1))
    senders = [dep_addr, cx.w("lender")] + [p["who"] for p in plan["positions"]] + [cx.w("tb")]
    x.step("seed", x.forge, "script/Seed.s.sol:Seed", "run(string,string)",
           [cx.network, f"../deployments/{plan_path.name}"], senders)
    seed_obs = {w.lower(): _pos_view(ch, w, p["asset"]) for w, p in ((p["who"], p) for p in plan["positions"])}
    _check("seed", expect["seed"], seed_obs, stop_on_mismatch, out_dir)

    # schedule the demo window
    n = ch.view("BandRegistry", "windowCount")
    cid = DEMO_BASE + n + 1
    w, cps, tl = WC.demo_window(cid, cx.rpc.now())
    x.step("schedule-demo", x.forge, "script/Schedule.s.sol:ScheduleScript", "demo(string,(uint64,uint64,uint64,uint64))",
           [cx.network, f"({cid},{w['freezeStart']},{w['resumeAt']},{w['crossEndsAt']})"], [dep_addr])
    WC.write("local" if cx.dry else "demo", WC.workflow_config("local" if cx.dry else "demo", cx.dep(), w, cps))
    log(f"  window {cid}: freeze {w['freezeStart']} resume {w['resumeAt']} clearAt {tl['clearAt']} "
        f"crossEnds {w['crossEndsAt']}")

    # FROZEN: bands at each checkpoint; after the first: FROZEN bid + withdraw, risk-mode over-borrow
    risk = {}
    for k in WC.CHECKPOINTS:
        x.until(cps[k])
        _cre(cx, ch, f"band {k}", cps[k])
        if k == "freeze":
            fb = pred["frozenBid"]
            x.step("frozen bid + withdraw", x.forge, "script/Demo.s.sol:Demo",
                   "frozenBid(string,address,address,uint256,uint256)",
                   [cx.network, cx.w("bid1"), ch.stocks["TSLA"], str(fb["price"]), str(fb["budget"])], [cx.w("bid1")])
            risk = _over_borrow(cx, ch, pred["riskMode"])

    # RESUMING: reopen, ENLIST, bids, CLEAR + settle, claims, surplus, dust
    x.until(w["resumeAt"])
    for t in SC.TICKERS:
        x.step(f"reopen {t}", x.forge, "script/Demo.s.sol:Demo", "push(string,string,int256)",
               [cx.network, t, str(s["tickers"][t]["resume"])], [dep_addr])
    x.until(tl["enlistAt"])
    _cre(cx, ch, "enlist", tl["enlistAt"])
    _check("lots", {t: c["lots"] for t, c in expect["crosses"].items()}, OB.lots(ch, _events(cx, ch)),
           stop_on_mismatch, out_dir)
    x.until(tl["bidsAt"])
    for t in SC.TICKERS:
        bl = pred["crosses"][t]["bids"]
        if bl:
            who = bl[0]["bidder"]
            x.step(f"bids {t}", x.forge, "script/Demo.s.sol:Demo", "bids(string,address,address,uint256[],uint256[])",
                   [cx.network, who, ch.stocks[t], "[" + ",".join(str(b["price"]) for b in bl) + "]",
                    "[" + ",".join(str(b["budget"]) for b in bl) + "]"], [who])
    x.until(tl["clearAt"] + 60)
    _cre(cx, ch, "clear", tl["clearAt"] + 60)
    _claims(cx, ch)
    borrowers = [cx.w(r) for r in BK.BORROWERS]
    if any(ch.view("GapguardMarket", "surplusOf", u) for u in borrowers):
        with_s = [u for u in borrowers if ch.view("GapguardMarket", "surplusOf", u)]
        x.step("withdraw surplus", x.forge, "script/Demo.s.sol:Demo", "withdrawSurplus(string,address[])",
               [cx.network, "[" + ",".join(with_s) + "]"], with_s)
    for t, a in ch.stocks.items():
        c = ch.view("OpeningCross", "crossOf", a, cid)
        if c["opened"] and c["result"]["mode"] != 0 and not c["swept"] and c["unclaimedBids"] == 0 \
                and c["unsettledLots"] == 0:
            x.step(f"sweep dust {t}", x.forge, "script/Demo.s.sol:Demo", "sweepDust(string,address,uint64)",
                   [cx.network, a, str(cid)], [dep_addr])

    # after crossEndsAt: the normal path for every position still under HF 1
    x.until(tl["fallbackAt"])
    for u in sorted(borrowers, key=str.lower):
        for _ in range(8):
            if ch.view("GapguardMarket", "debtOf", u) == 0 or ch.view("GapguardMarket", "healthFactor", u) >= 10**18:
                break
            pos = ch.view("GapguardMarket", "positionOf", u)
            asset = next(a for a, q in zip(pos["assets"], pos["amounts"]) if q > 0)
            x.step(f"fallback liquidation {u[:8]}", x.forge, "script/Demo.s.sol:Demo",
                   "liquidate(string,address,address,address)", [cx.network, cx.w(BK.HOLDERS[1]), u, asset],
                   [cx.w(BK.HOLDERS[1])])

    # observe, compare, invariants
    final = {}
    for p in plan["positions"]:
        v = _pos_view(ch, p["who"], p["asset"])
        final[p["who"].lower()] = {"collateral": v["amount"], "debt": v["debt"]}
    ctx = {"closureId": cid, "seed": seed_obs, "riskMode": risk, "final": final, "badDebtBefore": bad0,
           "badDebtAfter": ch.view("GapguardMarket", "badDebt")}
    obs = OB.observe(ch, _events(cx, ch), ctx)
    diffs = CMP.diff(expect, obs)
    inv = INV.check(ch, [cx.w(r) for r in BK.ROLES], bad0)
    gas = {"fee": cx.fee, "steps": GS.per_step(x.records), "wallets": _roles(cx, GS.per_wallet(x.records))}
    txs = [{"step": r["step"], **t} for r in x.records for t in r["txs"]]
    _write(out_dir / "observed.json", obs)
    _write(out_dir / "compare.json", {"label": SC.LABEL, "exact": not diffs, "differences": diffs,
                                      "fields_compared": _count_leaves(expect)})
    _write(out_dir / "invariants.json", inv)
    _write(out_dir / "gas.json", gas)
    _write(out_dir / "txs.json", txs)
    _write(out_dir / "window.json", {k: w[k] for k in ("closureId", "freezeStart", "resumeAt", "crossEndsAt")})
    (out_dir / "summary.md").write_text(render_summary(sid, cx.dry))
    log(f"  compare: {'EXACT' if not diffs else f'{len(diffs)} difference(s)'} over {_count_leaves(expect)} fields; "
        f"invariants {sum(i['ok'] for i in inv)}/{len(inv)}")
    if diffs and stop_on_mismatch:
        raise Mismatch(f"{len(diffs)} model ↔ chain difference(s): see {out_dir / 'compare.json'}")
    return {"exact": not diffs, "invariants_ok": all(i["ok"] for i in inv), "gas": gas, "dir": str(out_dir)}


def reset(cx: Ctx) -> None:
    _reset_if_needed(cx, cx.chain(), force=True)


# ---------------------------------------------------------------- helpers
def _pos_view(ch: OB.Chain, who: str, ticker: str) -> dict:
    p = ch.view("GapguardMarket", "positionOf", who)
    amt = dict(zip([a.lower() for a in p["assets"]], p["amounts"])).get(ch.stocks[ticker].lower(), 0)
    return {"amount": amt, "debt": p["debt"], "hf": ch.view("GapguardMarket", "healthFactor", who)}


def _check(what: str, exp, obs, stop: bool, out_dir: Path) -> None:
    d = CMP.diff(exp, obs)
    if d:
        _write(out_dir / f"compare.{what}.json", {"label": SC.LABEL, "differences": d})
        if stop:
            raise Mismatch(f"{what}: {len(d)} model ↔ chain difference(s): see {out_dir / f'compare.{what}.json'}")


def _events(cx: Ctx, ch: OB.Chain) -> list[dict]:
    logs = [lg for r in cx.x.records for lg in r["logs"]]
    return ch.decode(logs)


def _cre(cx: Ctx, ch: OB.Chain, name: str, at: int) -> None:
    """Every CRE report must land as a status-1 forwarder tx whose receipt holds ReportAccepted for exactly that
    report (keccak of its bytes): the MockForwarder swallows receiver reverts (D2), so status alone proves nothing."""
    x = cx.x
    recv_of = lambda kind: ch.addr["BandRegistry"] if kind == 1 else ch.addr["CrossKeeper"]   # noqa: E731
    if cx.dry:
        reports, _ = x.cre(at)
        for kind, hx, summ in reports:
            rec = x.step(f"cre {name}: {summ}", x.deliver, recv_of(kind), hx, cx.rpc.now())
            if not STP.accepted_in(rec, recv_of(kind), kind, hx):
                raise RuntimeError(f"cre {name}: report kind {kind} was not accepted by the receiver")
    else:
        def broadcast():
            b0 = cx.rpc.block_number()          # lower bound of the ReportAccepted search only (T2), not accounting
            reports, writes = x.cre(at)
            for (kind, hx, _), w in zip(reports, writes):
                x.cre_receipt(recv_of(kind), kind, hx, w, b0)
            return reports
        reports = x.step(f"cre {name}", broadcast)
    if not reports:
        cx.log(f"  cre {name}: no report")


def revert_evidence(rpc, market_abi, to: str, data: str, frm: str, rec: dict) -> dict:
    """Q10 evidence: the receipt is status 0 and the same call at the block before reverts with HealthFactorBelowOne."""
    h = rec.get("transactionHash")
    if int(rec["status"], 16) != 0:
        raise RuntimeError(f"over-borrow: transaction {h} did not revert")
    blk = int(rec["blockNumber"], 16) - 1
    try:
        rpc.eth_call(to, data, frm, block=blk)
        err = None
    except CH.RpcError as e:
        err = market_abi.error_of(e.data)
    if err is None or err[0] != "HealthFactorBelowOne":
        raise RuntimeError(f"over-borrow: transaction {h}: call at block {blk} gave {err}, not HealthFactorBelowOne")
    return {"reverted": True, "hash": h, "error": err[0], "hf": err[1][0]}


def overborrow_exec_gas() -> int:
    """Execution gas of the over-borrow: the largest of the committed Anvil runs. It reverts, so eth_estimateGas
    cannot measure it live."""
    return max(r["anvil_gas"] for r in L1.transactions() if r["step"].startswith("over-borrow"))


def overborrow_gas(data: str, to: str, *, rpc, dry: bool) -> dict:
    """Q10 gas limit = (execution + live L1 gas) × 1.3. L1 is read from NodeInterface just before the send, never
    cached (ttl 0). The Anvil fork has no NodeInterface and charges no L1, so a dry run uses L1 = 0."""
    ex = overborrow_exec_gas()
    l1 = 0 if dry else L1.Pricer(rpc, ttl=-1).l1(to, False, data)
    return {"exec": ex, "l1": l1, "gasLimit": L1.gas_limit(ex, l1)}


def _over_borrow(cx: Ctx, ch: OB.Chain, rm: dict) -> dict:
    """Q10: eth_call shows the revert reason; one transaction with an explicit gas limit (execution + live L1 gas,
    × 1.3) is the explorer evidence."""
    m = ch.abi["GapguardMarket"]
    data = m.call("borrow", rm["borrow"])
    tb = cx.w("tb")
    q = ch.view("GapguardOracle", "quote", ch.stocks[rm["asset"]])
    try:
        cx.rpc.eth_call(ch.addr["GapguardMarket"], data, tb)
        err = None
    except CH.RpcError as e:
        err = m.error_of(e.data)
    if err is None or err[0] != "HealthFactorBelowOne":
        raise Mismatch(f"over-borrow: expected HealthFactorBelowOne, got {err}")
    g = overborrow_gas(data, ch.addr["GapguardMarket"], rpc=cx.rpc, dry=cx.dry)
    cx.x.log(f"  over-borrow gas limit {g['gasLimit']:,} = (exec {g['exec']:,} + L1 {g['l1']:,}) × 1.3")
    rec = cx.x.step("over-borrow (expected revert)", cx.x.send_expect_revert, "tb", ch.addr["GapguardMarket"], data,
                    g["gasLimit"], expect_revert=True)
    ev = revert_evidence(cx.rpc, m, ch.addr["GapguardMarket"], data, tb, rec)
    if ev["hf"] != err[1][0]:
        raise Mismatch(f"over-borrow: hf {ev['hf']} at the tx's prior block differs from the pre-call {err[1][0]}")
    return {"borrowPrice": q["borrowPrice"], "riskHf": err[1][0], "reverted": ev["reverted"]}


def _claims(cx: Ctx, ch: OB.Chain) -> None:
    n = ch.view("OpeningCross", "nextBidId") - 1
    by: dict[str, list[int]] = {}
    for i in range(1, n + 1):
        b = ch.view("OpeningCross", "bidOf", i)
        if b["status"] == 1:
            by.setdefault(b["bidder"], []).append(i)
    for who, ids in by.items():
        cx.x.step(f"claims {who[:8]}", cx.x.forge, "script/Demo.s.sol:Demo", "claims(string,address,uint256[])",
                  [cx.network, who, "[" + ",".join(map(str, ids)) + "]"], [who])


def rerun_wait(now: int, last_cross_ends: int | None) -> int | None:
    """The time to wait for before a run starts: the last scheduled window's crossEndsAt while it is still current
    (BandRegistry.windowAt: t < crossEndsAt), else None. A run that stopped after schedule-demo leaves its window
    behind, unused; the next window must start at or after its crossEndsAt (WindowOrder), and the reset must not
    run inside it."""
    return last_cross_ends if last_cross_ends is not None and now < last_cross_ends else None


def _await_previous_window(cx: Ctx, ch: OB.Chain) -> None:
    n = ch.view("BandRegistry", "windowCount")
    last = ch.view("BandRegistry", "windowAtIndex", n - 1) if n else None
    t = rerun_wait(cx.rpc.now(), last["crossEndsAt"] if last else None)
    if t is not None:
        cx.log(f"  window {last['closureId']} is still current: waiting until its crossEndsAt {t}")
        cx.x.until(t)


def _reset_if_needed(cx: Ctx, ch: OB.Chain, force: bool = False) -> None:
    borrowers = [cx.w(r) for r in BK.BORROWERS]
    holders = [cx.w(r) for r in BK.HOLDERS]
    m = lambda fn, *a: ch.view("GapguardMarket", fn, *a)       # noqa: E731
    dirty = any(m("debtOf", u) or m("surplusOf", u) or any(m("collateralOf", u, a) for a in ch.stocks.values())
                or any(ch.token(a, "balanceOf", u) for a in ch.stocks.values()) for u in borrowers) \
        or any(ch.token(a, "balanceOf", h) for h in holders for a in ch.stocks.values())
    if not (dirty or force):
        return
    arr = lambda v: "[" + ",".join(v) + "]"                    # noqa: E731
    cx.x.step("reset", cx.x.forge, "script/Demo.s.sol:Demo", "reset(string,address[],address[])",
              [cx.network, arr(borrowers), arr(holders)], [cx.w("deployer"), *borrowers, *holders])


def _fork_faucet(cx: Ctx, ch: OB.Chain) -> None:
    """Fork only (never on 46630): give the deployer one faucet claim (5 TSLA, 5 AMZN) by writing the OZ v5 balance
    slot (F09 D1), if it holds less. The testnet path requires the owner's real faucet claim (Seed checks)."""
    assert cx.dry
    d = cx.w("deployer")
    for t, a in ch.stocks.items():
        if ch.token(a, "balanceOf", d) >= BK.FAUCET_PER_CLAIM:
            continue
        slot = keccak(bytes.fromhex(d[2:].rjust(64, "0")) + FAUCET_SLOT_BASE.to_bytes(32, "big"))
        cx.rpc.call("anvil_setStorageAt", [a, "0x" + slot.hex(), "0x" + BK.FAUCET_PER_CLAIM.to_bytes(32, "big").hex()])
        if ch.token(a, "balanceOf", d) != BK.FAUCET_PER_CLAIM:
            raise RuntimeError(f"fork faucet: {t} balance slot write did not take")


def _roles(cx: Ctx, per: dict[str, int]) -> dict[str, int]:
    inv = {a.lower(): r for r, a in cx.wallets.items()}
    return {inv.get(a, a): g for a, g in per.items()}


def render_summary(sid: str, dry: bool) -> str:
    """summary.md from the saved run files only (offline; no chain read): reproducible after the run."""
    d = RUNS / ("anvil" if dry else "testnet") / sid
    j = lambda n: json.loads((d / n).read_text())       # noqa: E731
    cmp = j("compare.json")
    return SM.run_summary(j("prediction.json"), j("observed.json"), cmp["differences"], j("invariants.json"),
                          j("gas.json"), "dry" if dry else "testnet", "local-fork" if dry else "robinhood-testnet",
                          j("window.json"), j("txs.json"), None if dry else _explorer_url())


def _explorer_url() -> str:
    """contracts/script/config/46630.json "explorer" (a URL string; source in its _source, F09 D4)."""
    return json.loads((paths.REPO / "contracts" / "script" / "config" / "46630.json").read_text())["explorer"]


def _count_leaves(d) -> int:
    if isinstance(d, dict):
        return sum(_count_leaves(v) for v in d.values())
    if isinstance(d, list):
        return sum(_count_leaves(v) for v in d)
    return 1


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, default=str) + "\n")
