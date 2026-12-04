"""S7: Robinhood Chain testnet stock tokens (read-only)."""
from __future__ import annotations

import json

from spike import config, http
from spike.chain import rpc as R

CANDIDATES = {"TSLA": "0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E", "AMZN": "0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02",
              "AMD": "0x71178BAc73cBeb415514eB542a8995b82669778d", "PLTR": "0x1FBE1a0e43594b3455993B5dE5Fd0A7A266298d0",
              "NFLX": "0x3b8262A63d25f0477c4DDE23F83cfe22Cb768C93"}
SRC = "F01 spec §S7 candidate list (testnet Blockscout search, 2026-12-04)"


def classify(has_code: bool, in_faucet: bool, deployer: str | None, faucet_deployers: set) -> str:
    if not has_code:
        return "rejected"
    if in_faucet:
        return "verified-faucet"
    if deployer and deployer.lower() in faucet_deployers:
        return "verified-deployer"
    return "candidate"


def _bs(path, params=None):
    return http.client().get_json(f"{config.BLOCKSCOUT_RH}{path}", params=params, cache=False)


def run() -> dict:
    r = R.RPC(config.env("RH_TESTNET_RPC_URL"), name="rh-testnet")
    cid = r.chain_id()
    head = r.block_number()
    dev = config.env("DEV_WALLET_ADDRESS")
    # faucet transfers to the dev wallet (ground truth)
    items, params = [], None
    for _ in range(20):
        j = _bs(f"/addresses/{dev}/token-transfers", params)
        items += j.get("items", [])
        params = j.get("next_page_params")
        if not params:
            break
    inbound = [i for i in items if i["to"]["hash"].lower() == dev.lower()]
    faucet_tokens = {}
    for i in inbound:
        a = i["token"].get("address_hash") or i["token"].get("address")
        faucet_tokens[a.lower()] = {"symbol": i["token"].get("symbol"), "sender": i["from"]["hash"]}
    toks = dict(CANDIDATES)
    for a, v in faucet_tokens.items():
        if a not in {x.lower() for x in toks.values()}:
            toks[v["symbol"] or a[:10]] = R.checksum(a)
    rows, deployers = [], {}
    for t, a in toks.items():
        code = r.code(a, head)
        row = dict(ticker=t, address=a, chain=cid, block=head, code_bytes=(len(code) - 2) // 2)
        if row["code_bytes"]:
            row["name"] = r.call_fn(a, "name()", ["string"], block=head)[0]
            row["symbol"] = r.call_fn(a, "symbol()", ["string"], block=head)[0]
            row["decimals"] = r.call_fn(a, "decimals()", ["uint8"], block=head)[0]
            row["total_supply"] = r.call_fn(a, "totalSupply()", ["uint256"], block=head)[0] / 10 ** row["decimals"]
            row["dev_balance"] = r.call_fn(a, "balanceOf(address)", ["uint256"], ["address"], [dev], block=head)[0] / 10 ** row["decimals"]
        try:
            info = _bs(f"/addresses/{a}")
            row["deployer"] = info.get("creator_address_hash")
            row["creation_tx"] = info.get("creation_transaction_hash") or info.get("creation_tx_hash")
        except Exception as e:
            row["deployer"] = None
            row["blockscout_error"] = str(e)[:120]
        row["in_faucet_transfers"] = a.lower() in faucet_tokens
        rows.append(row)
    fdep = {x["deployer"].lower() for x in rows if x["in_faucet_transfers"] and x.get("deployer")}
    for x in rows:
        x["status"] = classify(x["code_bytes"] > 0, x["in_faucet_transfers"], x.get("deployer"), fdep)
    eth = int(r.call("eth_getBalance", [dev, hex(head)]), 16) / 1e18
    # other lending deployments (names/addresses only, unverified)
    others = []
    for q in ("Aave", "Edel", "Morpho", "Stock"):
        try:
            j = _bs("/search", {"q": q})
            for it in j.get("items", [])[:15]:
                others.append(dict(query=q, name=it.get("name"), symbol=it.get("symbol"), type=it.get("type"),
                                   address=it.get("address_hash") or it.get("address")))
        except Exception as e:
            others.append(dict(query=q, error=str(e)[:120]))
    # addresses.json
    A = json.loads((config.CONFIG / "addresses.json").read_text())
    for x in rows:
        A[f"rh_testnet_{x['ticker']}"] = {"address": x["address"], "chain": cid, "source": SRC + "; faucet transfers to the dev wallet via "
                                          "explorer.testnet.chain.robinhood.com/api/v2/addresses/<dev>/token-transfers",
                                          "verified_block": head, "status": x["status"]}
    (config.CONFIG / "addresses.json").write_text(json.dumps(A, indent=1))
    out = dict(chain_id=cid, head=head, dev_wallet_eth=eth, n_faucet_transfers=len(inbound),
               faucet_sender_is_mint=all(v["sender"] == "0x" + "0" * 40 for v in faucet_tokens.values()),
               tokens=rows, other_deployments=others,
               f00_rejected_note="F00 rejected addresses exist only in truncated form in CONTEXT.md (0x12f190a9…bF54, 0x322F0929…3b2d); not recorded.")
    return out
