"""F10b step 1: block times, function selectors and chain evidence for testnet window 90000006 (docs/specs/F10b-plan.md §7).

Read-only over the public RPC of diag_f10_public_rpc.py: eth_chainId, eth_blockNumber, eth_getTransactionByHash,
eth_getTransactionReceipt, eth_getBlockByNumber, eth_call. No key, no .env, no transaction.

For every transaction of the acceptance run it checks block, status, sender and target against the committed txs.json
and reads the block's timestamp and the 4-byte selector. For the `cre clear` transactions of the three runs it decodes
the Cleared log: the cross id is mapped to its asset through crossIdOf(asset, closureId), and oraclePrice and reserve
must equal the scenario's reopened price and observed.json's reserve (H1). The refused borrow's amount comes from its
calldata and must equal prediction.json riskMode.borrow (H1). OpeningCross's constants are read from the chain and
compared with its source.

Any failed read or difference prints both values and exits 1; then nothing is written. No time is ever estimated and no
cross id is written.
Output: py/demo/runs/testnet/f10-acceptance-2025-04-04/tx_times.json. Usage: uv run python scripts/diag_f10b_tx_times.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error

from diag_f10_public_rpc import ADDR, DEP, URL, Http429, post
from eth_abi import decode, encode
from eth_utils import keccak
from gapguard import paths

RUNS = paths.REPO / "py" / "demo" / "runs" / "testnet"
SCEN = paths.REPO / "py" / "demo" / "scenarios"
MAIN = "f10-acceptance-2025-04-04"
# run folder → scenario whose reopened prices it pushed
CLEAR_RUNS = {"2020-03-13": "2020-03-13", "2025-04-04": "2025-04-04", MAIN: "2025-04-04"}
CHAIN_ID = 46630
BATCH = 10
PAUSE_S = 1.0
BACKOFF_S = (2, 4, 8, 16, 32)

SIGS = (
    "mint(address,uint256)", "approve(address,uint256)", "transfer(address,uint256)", "supply(uint256)",
    "depositCollateral(address,uint256)", "withdrawCollateral(address,uint256)", "borrow(uint256)",
    "repay(uint256,address)", "withdrawSurplus()", "push(int256)", "addWindows((uint64,uint64,uint64,uint64)[])",
    "bid(address,uint256,uint256)", "withdraw(uint256)", "claim(uint256)", "sweepDust(address,uint64)",
    "report(address,bytes,bytes,bytes[])",
)
SELECTORS = {"0x" + keccak(text=s)[:4].hex(): s.split("(")[0] for s in SIGS}

RESULT_T = "(uint8,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256)"
CLEARED_TOPIC = "0x" + keccak(text=f"Cleared(bytes32,{RESULT_T},uint256,uint256,uint256)").hex()
# IOpeningCross.Cross, field order as in contracts/src/interfaces/IOpeningCross.sol
CROSS_T = ("(bool,address,uint64,uint64,uint64,uint64,uint256,uint256,uint256,uint256,uint256,uint256,uint256,uint256,"
           f"uint256,uint256,uint256,uint256,uint256,uint256,uint256,{RESULT_T},uint256,uint256,uint256,uint256,bool)")
CROSS_IX = {"clearAt": 4, "crossEndsAt": 5, "maxBonus": 8, "tickSize": 10, "maxBids": 12, "minBidBudget": 14}


class Differs(RuntimeError):
    """A value read from the chain is missing or differs from the committed one."""


def same(what: str, chain, committed) -> None:
    if chain != committed:
        raise Differs(f"{what}: chain {chain!r}, committed {committed!r}")


def source_constants(sol: str) -> dict[str, int]:
    """OpeningCross's defaults from its source; each pattern must match exactly once."""
    pats = {"tickBps": r"uint256 public tickBps = (\d+);", "settleBuffer": r"uint64 public settleBuffer = (\d+);",
            "maxBidsPerCross": r"uint256 public constant MAX_BIDS_CAP = (\d+);",
            "minBidBudget": r"minBidBudget = (\d+) \* 10 \*\* usdcDecimals;"}
    out = {}
    for k, p in pats.items():
        m = re.findall(p, sol)
        if len(m) != 1:
            raise Differs(f"OpeningCross.sol: {k} pattern matched {len(m)} times")
        out[k] = int(m[0])
    out["minBidBudget"] *= 10**6  # MockUSDC has 6 decimals
    return out


def check_tx(want: dict, tx: dict | None, rc: dict | None) -> dict:
    """One transaction against its txs.json entry; returns block, selector and function name."""
    h = want["hash"]
    if not tx or not rc:
        raise Differs(f"{h}: not found on the RPC")
    same(f"{h} block", int(rc["blockNumber"], 16), want["block"])
    same(f"{h} block (transaction)", int(tx["blockNumber"], 16), want["block"])
    same(f"{h} status", int(rc["status"], 16), want["status"])
    same(f"{h} from", tx["from"].lower(), want["from"].lower())
    same(f"{h} to", (tx["to"] or "").lower(), want["to"].lower())
    sel = tx["input"][:10].lower()
    if sel not in SELECTORS:
        raise Differs(f"{h}: selector {sel} of step {want['step']!r} is not a known signature")
    return {"hash": h, "block": want["block"], "selector": sel, "fn": SELECTORS[sel]}


def cleared_log(rc: dict, cross: str) -> tuple[str, dict]:
    """The one Cleared log of a clear receipt: (cross id, decoded values)."""
    logs = [x for x in rc["logs"] if x["address"].lower() == cross.lower() and x["topics"][0].lower() == CLEARED_TOPIC]
    if len(logs) != 1:
        raise Differs(f"{rc['transactionHash']}: {len(logs)} Cleared logs, expected 1")
    r, floor, p, reserve = decode([RESULT_T, "uint256", "uint256", "uint256"], bytes.fromhex(logs[0]["data"][2:]))
    return logs[0]["topics"][1].lower(), {
        "mode": r[0], "price": r[1], "supply": r[4], "sold": r[10], "raised": r[11], "floor": floor,
        "oraclePrice": p, "reserve": reserve}


def borrow_amount(input_: str) -> int:
    same("refused borrow selector", SELECTORS.get(input_[:10].lower()), "borrow")
    return decode(["uint256"], bytes.fromhex(input_[10:]))[0]


def ordered(rows: list[dict]) -> None:
    for a, b in zip(rows, rows[1:]):
        if b["time"] < a["time"]:
            raise Differs(f"time goes backwards: {a['hash']} {a['time']} then {b['hash']} {b['time']}")


# ---------------------------------------------------------------- network
def batch(calls: list[tuple[str, list]]) -> list:
    """JSON-RPC results in call order, BATCH at a time, sequential, with backoff on 429 or a network error."""
    out: list = []
    for i in range(0, len(calls), BATCH):
        part = calls[i:i + BATCH]
        body = [{"jsonrpc": "2.0", "id": j, "method": m, "params": p} for j, (m, p) in enumerate(part)]
        for wait in (*BACKOFF_S, None):
            try:
                _, _, js = post(body)
                break
            except (Http429, urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if wait is None:
                    raise Differs(f"RPC still failing after {len(BACKOFF_S)} retries: {type(e).__name__}") from None
                print(f"  {type(e).__name__}, waiting {wait} s", flush=True)
                time.sleep(wait)
        if not isinstance(js, list) or len(js) != len(part):
            raise Differs(f"batch of {len(part)}: unexpected answer {str(js)[:200]}")
        by = {x["id"]: x for x in js}
        for j, (m, _) in enumerate(part):
            if "result" not in by[j]:
                raise Differs(f"{m}: {json.dumps(by[j].get('error'))[:200]}")
            out.append(by[j]["result"])
        time.sleep(PAUSE_S)
    return out


def call_of(to: str, sig: str, types=(), args=()) -> tuple[str, list]:
    data = keccak(text=sig)[:4] + (encode(list(types), list(args)) if types else b"")
    return "eth_call", [{"to": to, "data": "0x" + data.hex()}, "latest"]


def main() -> int:
    t0 = time.time()
    cross = ADDR["OpeningCross"]
    stocks = DEP["stocks"]
    load = lambda run, f: json.loads((RUNS / run / f).read_text())  # noqa: E731
    head = batch([("eth_chainId", []), ("eth_blockNumber", [])])
    same("chain id", int(head[0], 16), CHAIN_ID)
    print(f"chain {CHAIN_ID}, head {int(head[1], 16):,}, {URL}")

    # constants and stored crosses at latest
    src = source_constants((paths.REPO / "contracts/src/cross/OpeningCross.sol").read_text())
    names = list(src)
    keys = [(run, t, load(run, "window.json")["closureId"]) for run in CLEAR_RUNS for t in ("TSLA", "AMZN")]
    cid_t = ("uint64", "address")
    res = batch([call_of(cross, f"{n}()") for n in names]
                + [call_of(cross, "crossIdOf(uint64,address)", cid_t, (c, stocks[t])) for _, t, c in keys]
                + [call_of(cross, "crossOf(address,uint64)", ("address", "uint64"), (stocks[t], c)) for _, t, c in keys])
    chain_const = {n: int(res[i], 16) for i, n in enumerate(names)}
    for n in names:
        print(f"  {n}: chain {chain_const[n]}, source {src[n]}")
        same(n, chain_const[n], src[n])
    ids = {res[len(names) + i].lower(): k for i, k in enumerate(keys)}
    bonus = json.loads((paths.REPO / "contracts/script/config/market.json").read_text())["collateral"]
    for i, (run, t, c) in enumerate(keys):
        x = decode([CROSS_T], bytes.fromhex(res[len(names) + len(keys) + i][2:]))[0]
        w, o = load(run, "window.json"), load(run, "observed.json")["crosses"][t]
        got = {k: x[j] for k, j in CROSS_IX.items()}
        same(f"crossOf {t} {c}", got, {
            "clearAt": w["crossEndsAt"] - src["settleBuffer"], "crossEndsAt": w["crossEndsAt"],
            "maxBonus": bonus[t]["maxLiquidationBonus"], "tickSize": o["tickSize"], "maxBids": src["maxBidsPerCross"],
            "minBidBudget": src["minBidBudget"]})
    print(f"  crossOf: {len(keys)} stored crosses equal the committed values (max bonus, tick size, clearAt, minimum bid)")

    # the 86 transactions, and the clears of the other two runs
    txs = load(MAIN, "txs.json")
    others = [(run, x) for run in CLEAR_RUNS if run != MAIN for x in load(run, "txs.json") if x["step"] == "cre clear"]
    res = batch([(m, [x["hash"]]) for x in txs for m in ("eth_getTransactionByHash", "eth_getTransactionReceipt")]
                + [("eth_getTransactionReceipt", [x["hash"]]) for _, x in others])
    pairs = [(res[2 * i], res[2 * i + 1]) for i in range(len(txs))]
    rows = [check_tx(x, *p) for x, p in zip(txs, pairs)]
    blocks = sorted({r["block"] for r in rows})
    times = {}
    for n, b in zip(blocks, batch([("eth_getBlockByNumber", [hex(n), False]) for n in blocks])):
        if not b or int(b["number"], 16) != n:
            raise Differs(f"block {n}: not returned")
        times[n] = int(b["timestamp"], 16)
    rows = [{"hash": r["hash"], "block": r["block"], "time": times[r["block"]], "selector": r["selector"], "fn": r["fn"]}
            for r in rows]
    ordered(rows)

    # H1: the clears, by asset, and the refused borrow
    recs = [(MAIN, x, p[1]) for x, p in zip(txs, pairs) if x["step"] == "cre clear"]
    recs += [(run, x, res[2 * len(txs) + i]) for i, (run, x) in enumerate(others)]
    clears = []
    for run, x, rc in recs:
        if not rc:
            raise Differs(f"{x['hash']}: no receipt")
        same(f"{x['hash']} block", int(rc["blockNumber"], 16), x["block"])
        same(f"{x['hash']} status", int(rc["status"], 16), x["status"])
        xid, v = cleared_log(rc, cross)
        if xid not in ids or ids[xid][0] != run:
            raise Differs(f"{x['hash']}: the Cleared log's cross is not one of run {run}")
        _, t, c = ids[xid]
        o = load(run, "observed.json")["crosses"][t]
        scen = json.loads((SCEN / f"{CLEAR_RUNS[run]}.json").read_text())["tickers"][t]["resume"]
        same(f"{t} {c} oraclePrice (scenario's reopened price)", v["oraclePrice"], scen)
        for k in ("reserve", "floor", "mode", "price", "supply", "sold", "raised"):
            same(f"{t} {c} {k}", v[k], o[k])
        clears.append({"run": run, "closureId": c, "asset": t, "hash": x["hash"], "oraclePrice": v["oraclePrice"],
                       "reserve": v["reserve"]})
        print(f"  clear {c} {t}: {x['hash'][:12]}… oraclePrice {v['oraclePrice']}, reserve {v['reserve']}")
    same("clears found", sorted((c["run"], c["asset"]) for c in clears), sorted((r, t) for r, t, _ in keys))
    ob = [(x, p[0]) for x, p in zip(txs, pairs) if x["step"].startswith("over-borrow")]
    same("over-borrow transactions", len(ob), 1)
    amount = borrow_amount(ob[0][1]["input"])
    same("refused borrow amount", amount, load(MAIN, "prediction.json")["riskMode"]["borrow"])
    print(f"  refused borrow: {amount} (calldata) = riskMode.borrow")

    out = {
        "source": f"py/scripts/diag_f10b_tx_times.py over {URL} (chain {CHAIN_ID}), read-only",
        "readAt": int(t0), "headBlock": int(head[1], 16), "txs": rows, "clears": clears,
        "refusedBorrow": {"hash": ob[0][0]["hash"], "amount": amount}, "constants": chain_const,
    }
    dst = RUNS / MAIN / "tx_times.json"
    tmp = dst.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1) + "\n")
    os.replace(tmp, dst)
    fns: dict[str, int] = {}
    for r in rows:
        fns[r["fn"]] = fns.get(r["fn"], 0) + 1
    print(f"  {len(rows)} transactions, {len(blocks)} blocks, times {rows[0]['time']} → {rows[-1]['time']}")
    print(f"  functions: {', '.join(f'{k} {v}' for k, v in sorted(fns.items()))}")
    print(f"wrote {dst.relative_to(paths.REPO)} in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Differs as e:
        print(f"FAIL (nothing written): {e}", file=sys.stderr)
        sys.exit(1)
