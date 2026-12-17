"""F09 transcript: record the owner's `gg demo fund --chain 46630` transactions (offline, read-only).

Source: forge's testnet broadcast file contracts/broadcast/Fund.s.sol/46630/run-latest.json (the transactions and
the receipts forge fetched from 46630 when it broadcast them). Checks: chain 46630, every sender is the deployer of
deployments/wallets.robinhood-testnet.json, every recipient a demo wallet, every receipt status 1. Writes
py/demo/runs/testnet/fund/{txs.json, gas.json} in the format of py/demo/runs/testnet/deploy/.
Run: uv run python scripts/record_f09_fund.py
"""
from __future__ import annotations

import json
import sys

from gapguard import paths
from gapguard.demo import gas as GS
from gapguard.demo import runner as RN

SRC = paths.REPO / "contracts" / "broadcast" / "Fund.s.sol" / "46630" / "run-latest.json"
OUT = RN.RUNS / "testnet" / "fund"


def main() -> int:
    wallets, _ = RN.testnet_wallets()
    role = {a.lower(): r for r, a in wallets.items()}
    j = json.loads(SRC.read_text())
    if int(j.get("chain", 0)) != 46630:
        raise SystemExit(f"{SRC.name}: chain {j.get('chain')}, not 46630")
    rec = {r["transactionHash"].lower(): r for r in j.get("receipts", [])}
    txs = []
    for t in j["transactions"]:
        h, tx = t["hash"].lower(), t["transaction"]
        r = rec.get(h)
        if r is None:
            raise SystemExit(f"{h}: no receipt in {SRC.name}")
        frm, to = tx["from"].lower(), tx["to"].lower()
        if role.get(frm) != "deployer" or to not in role or role[to] == "deployer":
            raise SystemExit(f"{h}: from {role.get(frm, frm)} to {role.get(to, to)} is not deployer → demo wallet")
        if int(r["status"], 16) != 1:
            raise SystemExit(f"{h}: status {r['status']}")
        gu, gp = int(r["gasUsed"], 16), int(r["effectiveGasPrice"], 16)
        txs.append({"step": "fund", "hash": h, "from": frm, "to": to, "toRole": role[to], "value": int(tx["value"], 16),
                    "created": "", "gasUsed": gu, "effectiveGasPrice": gp, "feeWei": gu * gp,
                    "status": 1, "block": int(r["blockNumber"], 16)})
    steps = [{"step": "fund", "txs": txs}]
    gas = {"fee": {"source": "receipts recorded by forge in contracts/broadcast/Fund.s.sol/46630/run-latest.json"},
           "steps": GS.per_step(steps), "wallets": {"deployer": sum(t["gasUsed"] for t in txs)},
           "sent_wei": sum(t["value"] for t in txs), "fees_wei": sum(t["feeWei"] for t in txs)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "txs.json").write_text(json.dumps(txs, indent=1) + "\n")
    (OUT / "gas.json").write_text(json.dumps(gas, indent=1) + "\n")
    print(f"{len(txs)} fund transactions, blocks {txs[0]['block']}–{txs[-1]['block']}, sent {gas['sent_wei']} wei, "
          f"fees {gas['fees_wei']} wei → {OUT.relative_to(paths.PY)}")
    for t in txs:
        print(f"  {t['toRole']:8s} {t['value']:>18,} wei  {t['hash']}  block {t['block']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
