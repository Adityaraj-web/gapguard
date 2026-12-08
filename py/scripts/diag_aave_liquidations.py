"""F05 replay fixture: real Aave V4 liquidations on the Base "Coinbase Stocks" spoke, for the L3 parity test.

Source: the F01 Aave V4 GraphQL cache (research/spike/data/raw/aave/activities/<spoke>/page_*.json, LiquidatedActivity
records, fetched 2026-12-04..08 from https://api.v4.aave.com/graphql, no key). If the cache is missing, the script
stops and says so (re-run `uv run spike s3` in research/spike to refill it from the free API).
Per tx it adds point reads only: eth_getTransactionByHash (block, to) and the spoke's EIP-1967 implementation slot at
that block. No eth_getLogs. Writes contracts/test/fixtures/aave_liquidations.json: tx hashes, blocks, `to`, apiHF,
collateralReserveId, apiDebt (no user addresses; owner decision Q1, docs/specs/F05-plan.md §8).
Txs whose block runs a different spoke implementation go under "excluded" with the reason.
Usage: uv run python scripts/diag_aave_liquidations.py
"""
from __future__ import annotations

import base64
import glob
import json
import sys
from decimal import Decimal

from eth_abi import encode
from eth_utils import keccak

from _diag import Tee
from spike.chain import rpc as R

from gapguard import paths

SPOKE = "0x17905Db0e4A3514467539956c084180616AE7B8D"
IMPL = "0x81a73c282faa932de3b2541cee19549f4bf13b19"  # research/spike/config/addresses.json aave_spoke_impl
EIP1967_IMPL = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"
CACHE = paths.SPIKE / "data" / "raw" / "aave" / "activities" / SPOKE.lower()
OUT = paths.REPO / "contracts" / "test" / "fixtures" / "aave_liquidations.json"
CASES = paths.REPO / "contracts" / "test" / "fixtures" / "aave_cases"
# ISpoke.LiquidationCall / ReportDeficit at aave-v4 c1856d5 (ISpoke.sol L261-273, L280); same strings as test/fork/utils/AaveV4.sol
LIQ_TOPIC = "0x" + keccak(
    text="LiquidationCall(uint256,uint256,address,address,bool,uint256,uint256,(int256,int256,uint256),uint256,uint256,uint256)"
).hex()
DEFICIT_TOPIC = "0x" + keccak(text="ReportDeficit(uint256,address,uint256,(int256,int256,uint256))").hex()
DEPOSIT_TYPE = "0x7e"
# Tier A cases excluded by a D3 result (amendment 2: report, never patch, never substitute). Recorded by hand from the
# D3 run of 2026-12-08; docs/notes/aave-v4-liquidation.md "D3" has the diagnostic.
TIER_A_EXCLUDED: dict[str, str] = {}

# Excluded at commit 3 (D3 (g) status mismatch), restored by the halt-aware detector (owner fix, 2026-12-08), only after
# it passed (g), (h) and every Tier A parity field at 0 wei. Kept here so the history stays in the fixture.
TIER_A_RESTORED = {
    "0x469c7aa5ed8a92edd568ae04658bf845d2d6192bd627f8d466b023aee7ff7295": (
        "excluded at commit 3: earlier tx #116 0x6f1218a7b0c0232e587d9feef7b4e98f54325d936b126cd1dd474d4736a1040a ran "
        "out of gas on chain (gasUsed = gasLimit = 42000, status 0) and the state-diff detector read the halt as a "
        "success. Restored after the detector counts halts (frame gas > 0 and none left): (g) 0 mismatches over 366 "
        "earlier txs, (h) equal, Tier A parity exact."
    ),
}


def select(rows: list[dict]) -> list[dict]:
    """Pre-registered Tier A rule (plan §5 L3, amendment 2). Returns [{txHash, reasons}] in rule order."""
    hf = lambda r: (Decimal(r["apiHF"]), r["txHash"])
    debt = lambda r: (Decimal(r["apiDebt"]), r["txHash"])
    picks: dict[str, list[str]] = {}

    def add(r, why):
        picks.setdefault(r["txHash"], []).append(why)

    for r in sorted(rows, key=hf)[:2]:
        add(r, "lowest apiHF")
    for r in sorted(rows, key=debt, reverse=True)[:5]:
        add(r, "largest apiDebt")
    covered = {next(x for x in rows if x["txHash"] == h)["collateralReserveId"] for h in picks}
    for cid in sorted({r["collateralReserveId"] for r in rows} - covered):
        add(max((r for r in rows if r["collateralReserveId"] == cid), key=debt), f"largest apiDebt for collateral {cid}")
    add(min(rows, key=debt), "smallest apiDebt")
    return [{"txHash": h, "reasons": w} for h, w in picks.items()]


def case_file(r: R.RPC, row: dict) -> dict:
    blk = r.call("eth_getBlockByNumber", [hex(row["block"]), True])
    rcs = r.call("eth_getBlockReceipts", [hex(row["block"])])
    txs = blk["transactions"]
    assert [t["hash"] for t in txs] == [x["transactionHash"] for x in rcs], "block txs and receipts disagree"
    idx = next(i for i, t in enumerate(txs) if t["hash"].lower() == row["txHash"].lower())
    assert idx == row["txIndex"]
    prior, status, gas_limit, gas_used, skipped = [], [], [], [], []
    for t, rc in zip(txs[:idx], rcs[:idx]):
        if t["type"] == DEPOSIT_TYPE:
            skipped.append({"hash": t["hash"], "type": t["type"], "reason": "deposit (system) tx, type 0x7e"})
        else:
            prior.append(t["hash"])
            status.append(int(rc["status"], 16))
            gas_limit.append(int(t["gas"], 16))
            gas_used.append(int(rc["gasUsed"], 16))
    rc = rcs[idx]
    spoke = SPOKE.lower()
    liq = ["0x" + keccak(encode(["bytes32[]", "bytes"], [[bytes.fromhex(x[2:]) for x in lg["topics"]],
                                                          bytes.fromhex(lg["data"][2:])])).hex()
           for lg in rc["logs"] if lg["address"].lower() == spoke and lg["topics"][0] == LIQ_TOPIC]
    deficits = sum(1 for lg in rc["logs"] if lg["address"].lower() == spoke and lg["topics"][0] == DEFICIT_TOPIC)
    return {
        "source": "eth_getBlockByNumber(full) and eth_getBlockReceipts on Base; built by py/scripts/diag_aave_liquidations.py",
        "txHash": row["txHash"],
        "block": row["block"],
        "txIndex": idx,
        "header": row["header"],
        "receiptStatus": int(rc["status"], 16),
        "priorCount": len(prior),
        "priorHashes": prior,
        "priorStatus": status,
        "priorGasLimit": gas_limit,  # diagnostic only (replay gas vs receipt), not a pass rule
        "priorGasUsed": gas_used,
        "skipped": skipped,
        "liquidationLogCount": len(liq),
        "liquidationLogHashes": liq,
        "reportDeficitCount": deficits,
    }


def load_cache() -> list[dict]:
    rows: dict[str, dict] = {}

    def walk(o):
        if isinstance(o, dict):
            if o.get("__typename") == "LiquidatedActivity":
                rows[o["id"]] = o
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for f in sorted(glob.glob(str(CACHE / "page_*.json"))):
        walk(json.load(open(f)))
    return list(rows.values())


def main() -> int:
    t = Tee("aave_liquidations")
    acts = load_cache()
    if not acts:
        t(f"STOP: no LiquidatedActivity in {CACHE.relative_to(paths.REPO)} (refill with `uv run spike s3`)")
        return 1
    r = R.base()
    t(f"cache: {CACHE.relative_to(paths.REPO)}  LiquidatedActivity records: {len(acts)}")
    keep, excluded = [], []
    for a in sorted(acts, key=lambda x: x["timestamp"]):
        tx = r.call("eth_getTransactionByHash", [a["txHash"]])
        block = int(tx["blockNumber"], 16)
        hdr = r.call("eth_getBlockByNumber", [hex(block), False])
        slot = r.call("eth_getStorageAt", [SPOKE, EIP1967_IMPL, hex(block)])
        impl = "0x" + slot[-40:]
        rid = int(base64.b64decode(a["collateralReserve"]["id"]).decode().split("::")[-1])
        drid = int(base64.b64decode(a["debtReserve"]["id"]).decode().split("::")[-1])
        code = r.call("eth_getCode", [tx["to"], hex(block)])
        to_kind = "contract" if len(code) > 2 and not code.startswith("0xef0100") else (
            "eoa7702" if code.startswith("0xef0100") else "eoa")
        to_fields = {"to": R.checksum(tx["to"]), "toKind": to_kind} if to_kind == "contract" else {
            "toKind": to_kind, "toHash": "0x" + keccak(bytes.fromhex(tx["to"][2:])).hex()}
        row = {
            "txHash": a["txHash"],
            "block": block,
            **to_fields,
            "txIndex": int(tx["transactionIndex"], 16),
            "header": {
                "number": block,
                "timestamp": int(hdr["timestamp"], 16),
                "baseFee": int(hdr["baseFeePerGas"], 16),
                "coinbase": R.checksum(hdr["miner"]),
                "prevrandao": hdr["mixHash"],
            },
            "apiTimestamp": a["timestamp"],
            "apiHF": a["liquidationHealthFactor"],
            "collateralReserveId": rid,
            "debtReserveId": drid,
            "apiDebt": a["debt"]["amount"]["value"],
        }
        if impl.lower() != IMPL:
            row["reason"] = f"spoke impl at block is {impl}, not {IMPL}"
            excluded.append(row)
        else:
            keep.append(row)
        t(f"{a['txHash']} block {block} to {row.get('to', row['toKind'])} coll {rid} HF {row['apiHF'][:8]} debt {row['apiDebt']} impl_ok={impl.lower() == IMPL}")
    sel = select(keep)
    direct = [k for k in keep if k.get("to", "").lower() == SPOKE.lower()]
    bot = [k for k in keep if k.get("to", "").lower() != SPOKE.lower()]
    d3 = [{"txHash": direct[0]["txHash"], "reasons": ["D3 first direct-to-spoke"]},
          {"txHash": bot[0]["txHash"], "reasons": ["D3 first bot-routed"]}]
    t(f"Tier A selection ({len(sel)}):")
    for c in sel:
        t(f"  {c['txHash']}  {'; '.join(c['reasons'])}")
    CASES.mkdir(exist_ok=True)
    for c in d3 + sel:
        row = next(k for k in keep if k["txHash"] == c["txHash"])
        cf = case_file(r, row)
        (CASES / f"{c['txHash']}.json").write_text(json.dumps(cf, indent=1) + "\n")
        t(f"case {c['txHash'][:10]} block {cf['block']} idx {cf['txIndex']} prior {cf['priorCount']} "
          f"skipped {[x['hash'][:10] + ' ' + x['type'] for x in cf['skipped']]} reverted-prior {cf['priorStatus'].count(0)} "
          f"status {cf['receiptStatus']} liqLogs {cf['liquidationLogCount']} deficits {cf['reportDeficitCount']}")
    doc = {
        "source": "Aave V4 GraphQL API (https://api.v4.aave.com/graphql) LiquidatedActivity for spoke "
        f"{SPOKE}, F01 cache {CACHE.relative_to(paths.REPO)}; block and `to` from eth_getTransactionByHash; "
        "built by py/scripts/diag_aave_liquidations.py",
        "spoke": SPOKE,
        "spokeImpl": R.checksum(IMPL),
        "count": len(keep),
        "liquidations": keep,
        "selection": {
            "rule": "plan §5 L3 + amendment 2: 2 lowest apiHF, 5 largest apiDebt, per uncovered collateral id its "
            "largest apiDebt, smallest apiDebt; ties on txHash; no widening, no substitutes",
            "tierA": sel,
            "tierAExcluded": [{"txHash": h, "reason": w} for h, w in TIER_A_EXCLUDED.items()],
            "tierARestored": [{"txHash": h, "history": w} for h, w in TIER_A_RESTORED.items()],
            "tierBRule": "plan §5 L3 Tier B: the 3 largest-apiDebt Tier A cases (after exclusions); mocked prices at HF "
            "~0.95, ~0.85, a crash, and cover binding at half the debt to target",
            "tierBDustRule": "owner item 4 (2026-12-08), pre-registered before running: the debt-dust Tier A case with "
            "the largest apiDebt (0xd9a8d2f5); scenarios mustNotLeaveDust (cover = full debt - 1 unit, real price) "
            "and collDust (common price factor reaching the collateral-dust path, or reported unreachable)",
            "tierBDust": [{"txHash": "0xd9a8d2f58bfb3d6c91b50b60ad4183b01ba6a4a7f97774925baf117c9b39732b"}],
            "tierB": [{"txHash": r["txHash"]} for r in sorted(
                (k for k in keep if k["txHash"] in {c["txHash"] for c in sel} and k["txHash"] not in TIER_A_EXCLUDED),
                key=lambda r: (Decimal(r["apiDebt"]), r["txHash"]), reverse=True)[:3]],
            "d3": d3,
        },
        "excluded": excluded,
    }
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    t(f"kept {len(keep)}  excluded {len(excluded)}  direct-to-spoke {len(direct)}")
    t(f"[wrote {OUT.relative_to(paths.REPO)}]  RPC calls {dict(r.methods)}")
    t.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
