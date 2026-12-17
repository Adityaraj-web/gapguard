"""L1 (parent-chain posting) gas on Robinhood Chain testnet (46630), an Arbitrum Orbit chain that posts to Sepolia.

A transaction there pays L2 execution gas plus its L1 posting cost converted to L2 gas units (posterCost / L2 base
fee). The L1 part depends on the calldata and on the chain's L1 price per byte, which moves with the batch poster's
costs: F09 D3 read 0 at block 165,533,671 and at 165,816,341, but 47.7 gwei per calldata byte at 165,803,303 (a plain
transfer then needed 752,329 L1 gas on top of 21,000). Anvil forks charge none of it, so the Anvil gas of the dry runs
is execution gas only.

- `calldata.json` (committed, py/demo/runs/anvil/): the exact input of every dry-run transaction, by hash. forge's
  broadcast files give 224 of 248; the CRE forwarder calls (21) and the over-borrow attempts (3) are rebuilt from the
  scenario predictions and window.json the way the runner built them. `extract()` writes it (offline).
- `Pricer`: NodeInterface (0x…C8) `gasEstimateL1Component(to, contractCreation, data)` by read-only eth_call, cached
  per input for `ttl` seconds.
- `costs`: per transaction, Anvil execution gas + live L1 gas = total.
- Upfront: the node accepts a transaction only if balance ≥ gasLimit × maxFeePerGas + value. Every sender of ours
  gets maxFeePerGas = 2 × the latest base fee + tip (`max_fee`; tip from eth_maxPriorityFeePerGas, 0 on 46630):
  forge and cast by alloy's default estimator, the CRE CLI by go-ethereum's bind (v1.17.4 base.go createDynamicTx,
  basefeeWiggleMultiplier 2). The gas limit differs: forge sets its estimate × 1.3 (`gas_limit`), our cast send
  passes (exec + live L1) × 1.3, and the CRE simulator (chainlink core/capabilities/fakes/evm_chain.go WriteReport)
  passes the workflow config's gasLimit for the report's kind, 10M, far above any estimate (`cre_floor`).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from eth_abi import decode, encode
from eth_utils import keccak

from gapguard import paths
from gapguard.demo import chain as CH

NODE_INTERFACE = "0x00000000000000000000000000000000000000C8"
SEL_L1 = "0x" + keccak(text="gasEstimateL1Component(address,bool,bytes)")[:4].hex()
BASEFEE_MULTIPLIER = 2             # maxFeePerGas = 2 × base fee + tip (alloy default estimator; go-ethereum bind)
CRE_STEPS = ("cre band freeze", "cre band mid", "cre band late", "cre band resume", "cre enlist", "cre clear")
RUNS = paths.PY / "demo" / "runs" / "anvil"
CALLDATA = RUNS / "calldata.json"
BROADCASTS = (paths.REPO / "contracts" / "broadcast-dry", paths.REPO / "contracts" / "broadcast")   # dry runs: -dry
CHECKPOINTS = ("freeze", "mid", "late", "resume")
STEP_SECONDS = 300                 # demo window: checkpoints 5 min apart from freezeStart (Schedule.s.sol demo)


# ---------------------------------------------------------------- committed calldata
def _role_of() -> dict[str, str]:
    from gapguard.demo import runner as RN
    return {a.lower(): r for r, a in RN.dry_wallets().items()}


def transactions(path: Path = CALLDATA) -> list[dict]:
    """Every dry-run transaction with its input, role and Anvil gas (from the committed txs.json files)."""
    cd = json.loads(path.read_text())
    by = {t["hash"]: t for t in cd["txs"]}
    role = _role_of()
    out = []
    for f in sorted(RUNS.glob("*/txs.json")):
        for t in json.loads(f.read_text()):
            c = by[t["hash"].lower()]
            out.append({"hash": t["hash"].lower(), "run": f.parent.name, "step": t["step"],
                        "role": role[t["from"].lower()], "anvil_gas": t["gasUsed"], "to": c["to"],
                        "create": c["create"], "input": cd["inputs"][c["input"]], "source": c["source"]})
    return out


def _band_report(sel: int, at: int, updates: list[tuple]) -> bytes:
    t = "(address,uint64,uint256,uint256,uint256,uint256,uint8,uint8,bool)[]"
    return encode(["uint8", "uint64", "uint64", "bytes"], [1, sel, at, encode([t], [updates])])


def _forwarder_call(report: bytes, receiver: str, cre: str, at: int) -> str:
    raw = CH.raw_report(report, owner=cre, name=b"gapguard\x00\x00", execution_id=at.to_bytes(32, "big"), timestamp=at)
    return "0x" + (keccak(text="report(address,bytes,bytes,bytes[])")[:4] + encode(
        ["address", "bytes", "bytes", "bytes[]"], [receiver, raw, b"", []])).hex()


def rebuild_run(run: Path, dep: dict, wallets: dict[str, str]) -> dict[str, dict]:
    """The CRE forwarder calls and over-borrow attempts of one scenario run, rebuilt by hash. Sizes are exact (same
    ABI shapes and counts as delivered); values follow the prediction and window, so L1 pricing matches to within
    calldata compression of a few words."""
    txs = json.loads((run / "txs.json").read_text())
    pred = json.loads((run / "prediction.json").read_text())
    win = json.loads((run / "window.json").read_text())
    sel, cre = int(dep["chainSelector"]), wallets["cre"]
    c = {n: v["address"] for n, v in dep["contracts"].items()}
    stock = {s: dep["stocks"][s]["address"] if isinstance(dep["stocks"][s], dict) else dep["stocks"][s]
             for s in dep["stocks"]}
    out = {}
    for t in txs:
        s, h = t["step"], t["hash"].lower()
        if s.startswith("cre band "):
            cp = s.split()[2].rstrip(":")
            i = CHECKPOINTS.index(cp)
            at = win["freezeStart"] + i * STEP_SECONDS
            ups = [(stock[a], win["closureId"], b[cp]["anchor"], b[cp]["lo"], b[cp]["hi"], b[cp]["fallbackLo"],
                    b[cp]["mode"], i, b[cp].get("kind") == "signal") for a, b in pred["bands"].items()]
            assert f"{len(ups)} band(s)" in s, s
            data, to, src = _forwarder_call(_band_report(sel, at, ups), c["BandRegistry"], cre, at), CH.FORWARDER, "rebuilt:band"
        elif s.startswith("cre enlist: ENLIST "):
            a, n = s.split()[3], int(s.split()[4])
            users = sorted((lot["who"] for lot in pred["crosses"][a]["lots"]), key=str.lower)
            assert len(users) == n, (s, users)
            at = win["resumeAt"] + 60
            rep = encode(["uint8", "uint64", "uint64", "bytes"], [2, sel, at, encode(["address", "address[]"], [stock[a], users])])
            data, to, src = _forwarder_call(rep, c["CrossKeeper"], cre, at), CH.FORWARDER, "rebuilt:enlist"
        elif s.startswith("cre clear: CLEAR "):
            a = s.split()[3]
            at = win["resumeAt"] + 600
            rep = encode(["uint8", "uint64", "uint64", "bytes"], [3, sel, at, encode(["address", "uint64"], [stock[a], win["closureId"]])])
            data, to, src = _forwarder_call(rep, c["CrossKeeper"], cre, at), CH.FORWARDER, "rebuilt:clear"
        elif s.startswith("over-borrow"):
            data = CH.Abi.load("GapguardMarket").call("borrow", pred["riskMode"]["borrow"])
            to, src = c["GapguardMarket"], "rebuilt:prediction"
        else:
            continue
        out[h] = {"to": to, "create": False, "data": data, "source": src}
    return out


def extract(dep: dict, wallets: dict[str, str], path: Path = CALLDATA) -> dict:
    """Offline: write calldata.json from contracts/broadcast-dry/*/46630 (forge's record of the dry runs; the older
    ones under contracts/broadcast/ if not moved yet; matched by the committed dry-run hashes) plus the
    rebuilt CRE and over-borrow calls. Fails unless every committed dry-run transaction is covered."""
    want = {t["hash"].lower(): f.parent for f in RUNS.glob("*/txs.json") for t in json.loads(f.read_text())}
    got: dict[str, dict] = {}
    for f in [f for b in BROADCASTS for f in sorted(b.glob("*/46630/*.json"))]:
        for t in json.loads(f.read_text()).get("transactions", []):
            h = (t.get("hash") or "").lower()
            if h in want and h not in got:
                tx = t["transaction"]
                cr = t.get("transactionType") == "CREATE"
                got[h] = {"to": None if cr else tx["to"], "create": cr,
                          "data": tx.get("input") or tx.get("data") or "0x", "source": "broadcast"}
    for run in sorted({p for p in want.values() if (p / "prediction.json").exists()}):
        for h, v in rebuild_run(run, dep, wallets).items():
            got.setdefault(h, v)
    missing = sorted(set(want) - set(got))
    if missing:
        raise RuntimeError(f"calldata: {len(missing)} dry-run transaction(s) not covered, e.g. {missing[:3]}")
    inputs, txs = {}, []
    for h in sorted(got):
        v = got[h]
        k = keccak(bytes.fromhex(v["data"][2:])).hex()[:16]
        inputs[k] = v["data"]
        txs.append({"hash": h, "to": v["to"].lower() if v["to"] else None, "create": v["create"], "input": k,
                    "source": v["source"]})
    doc = {"note": "Input of every F09 Anvil dry-run transaction, by hash (l1.extract). 'broadcast' = forge's record; "
                   "'rebuilt:*' = rebuilt from the run's prediction.json and window.json as the runner built it.",
           "inputs": dict(sorted(inputs.items())), "txs": txs}
    path.write_text(json.dumps(doc, indent=1) + "\n")
    return doc


# ---------------------------------------------------------------- live L1 pricing (read-only)
class Pricer:
    def __init__(self, rpc, ttl: float = 60.0, clock=time.monotonic, block: str = "latest"):
        self.rpc, self.ttl, self.clock, self.block = rpc, ttl, clock, block
        self.cache: dict[tuple, tuple[float, int]] = {}
        self.facts: dict = {}

    def l1(self, to: str | None, create: bool, data: str) -> int:
        k = ((to or "").lower(), create, data)
        hit = self.cache.get(k)
        now = self.clock()
        if hit and now - hit[0] <= self.ttl:
            return hit[1]
        cd = SEL_L1 + encode(["address", "bool", "bytes"],
                             [to or "0x" + "00" * 20, create, bytes.fromhex(data[2:])]).hex()
        r = self.rpc.call("eth_call", [{"to": NODE_INTERFACE, "data": cd}, self.block])
        g, base, l1 = decode(["uint64", "uint256", "uint256"], bytes.fromhex(r[2:]))
        self.facts = {"basefee": base, "l1BaseFeeEstimate": l1}
        self.cache[k] = (now, g)
        return g


def costs(rows: list[dict], pricer: Pricer) -> list[dict]:
    out = []
    for r in rows:
        g = pricer.l1(r["to"], r["create"], r["input"])
        out.append({**r, "l1_gas": g, "total": r["anvil_gas"] + g})
    return out


def gas_limit(exec_gas: int, l1_gas: int) -> int:
    """The rule for every gas limit we set ourselves on 46630: ceil((execution + live L1 gas) × 1.3)."""
    return -(-(exec_gas + l1_gas) * 13 // 10)


def step_totals(rows: list[dict], key: str = "total") -> dict[str, dict[tuple, int]]:
    """Per role, per (run, step): Σ gas."""
    out: dict[str, dict[tuple, int]] = {}
    for r in rows:
        d = out.setdefault(r["role"], {})
        d[(r["run"], r["step"])] = d.get((r["run"], r["step"]), 0) + r[key]
    return out


def max_fee(base_fee: int, tip: int) -> int:
    return BASEFEE_MULTIPLIER * base_fee + tip


def live_max_fee(rpc, block: str = "latest") -> dict:
    """Read-only: the maxFeePerGas every sender of ours will set now (latest base fee, eth_maxPriorityFeePerGas)."""
    base = int(rpc.block(block)["baseFeePerGas"], 16)
    tip = int(rpc.call("eth_maxPriorityFeePerGas", []), 16)
    return {"baseFee": base, "tip": tip, "maxFee": max_fee(base, tip)}


def upfront_floor(txs: list[tuple[int, int]]) -> int:
    """txs: (cost, upfront) per transaction in send order. The balance needed before the first one so that each
    passes the node's check (balance ≥ its upfront) after the earlier ones have spent their cost."""
    need = spent = 0
    for cost, up in txs:
        need = max(need, spent + up)
        spent += cost
    return need


def cre_step(step: str) -> str:
    """'cre band freeze: 2 band(s), …' (dry-run record) or 'cre band freeze' (testnet step) → 'cre band freeze'."""
    s = step.split(":", 1)[0].strip()
    if s not in CRE_STEPS:
        raise ValueError(f"{step!r} is not a CRE step")
    return s


def cre_limit(step: str, limits: dict) -> int:
    """The workflow config's gasLimit for the report kind a CRE step writes (band 1, enlist 2, clear 3)."""
    s = cre_step(step)
    return int(limits["band" if s.startswith("cre band") else s.split()[1]])


def cre_floor(rows: list[dict], at_step: str, gas_price: int, max_fee_wei: int, limits: dict) -> int:
    """What the CRE wallet must hold before at_step of a run: rows are that run's CRE writes (l1.costs, any order),
    from at_step on each sends gasLimit(kind) × maxFee upfront and spends its estimated cost (exec + L1) × gas
    price. At least one write of at_step's own kind, even if the dry run had none."""
    i0 = CRE_STEPS.index(cre_step(at_step))
    rem = sorted((r for r in rows if CRE_STEPS.index(cre_step(r["step"])) >= i0),
                 key=lambda r: CRE_STEPS.index(cre_step(r["step"])))
    txs = [(r["total"] * gas_price, cre_limit(r["step"], limits) * max_fee_wei) for r in rem]
    return max(upfront_floor(txs), cre_limit(at_step, limits) * max_fee_wei)


def forge_need(rows: list[dict], max_fee_wei: int) -> dict[str, int]:
    """Per role: its largest step at forge's upfront, Σ over the step's transactions of gasLimit (estimate × 1.3)
    × maxFee. The whole step's sum, not the sequence floor: forge script sends a step as one batch."""
    per: dict[str, dict[tuple, int]] = {}
    for r in rows:
        d = per.setdefault(r["role"], {})
        k = (r["run"], r["step"])
        d[k] = d.get(k, 0) + gas_limit(r["total"], 0) * max_fee_wei
    return {role: max(s.values()) for role, s in per.items()}
