"""S7: archive RPC, Anvil fork smoke test, CRE (read-only), RH testnet tokens, log sources."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from datetime import datetime, timezone

import pandas as pd

from spike import config, http, logprobe, results, rh_testnet
from spike.chain import rpc as R


def archive_check(rpc) -> dict:
    head = rpc.block_number()
    hts = rpc.block_ts(head)
    from spike.chain import blocks
    f = blocks.finder_for(rpc)
    b = f.block_at(hts - 31 * 86400 - 3600)
    (bn,) = rpc.call_fn(config.MULTICALL3, "getBlockNumber()", ["uint256"], block=b)
    return dict(block=b, block_ts=datetime.fromtimestamp(rpc.block_ts(b), timezone.utc).isoformat(), ok=bn == b, age_days=(hts - rpc.block_ts(b)) / 86400)


def fork_smoke(block: int, source: str) -> dict:
    anvil = shutil.which("anvil") or os.path.expanduser("~/.foundry/bin/anvil")
    if not os.path.exists(anvil):
        return dict(ok=False, error="anvil not found")
    direct = R.base().call_fn(source, "latestRoundData()", ["uint80", "int256", "uint256", "uint256", "uint80"], block=block)
    port = 8547
    env = dict(os.environ)
    p = subprocess.Popen([anvil, "--fork-url", config.base_rpc(), "--fork-block-number", str(block), "--port", str(port), "--silent"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
    try:
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.5)
        local = R.RPC(f"http://127.0.0.1:{port}", client=http.Client(cache_dir=config.RAW / "cache_anvil"), name="anvil")
        bn = local.block_number()
        forked = local.call_fn(source, "latestRoundData()", ["uint80", "int256", "uint256", "uint256", "uint80"], block="latest")
        return dict(ok=forked[1] == direct[1] and forked[3] == direct[3], fork_block=bn, answer_direct=direct[1], answer_fork=forked[1],
                    updated_direct=direct[3], updated_fork=forked[3])
    except Exception as e:
        return dict(ok=False, error=str(e)[:300])
    finally:
        p.terminate()
        try:
            p.wait(10)
        except Exception:
            p.kill()


def cre() -> dict:
    exe = shutil.which("cre") or os.path.expanduser("~/.cre/bin/cre")
    out = {}

    def run(args):
        r = subprocess.run([exe] + args, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    code, txt = run(["version"])
    out["version"] = txt.strip().splitlines()[0] if txt.strip() else f"exit {code}"
    code, txt = run(["whoami"])
    out["whoami_exit"] = code
    out["logged_in"] = code == 0 and "Organization" in txt
    for line in txt.splitlines():
        if "Deploy Access" in line:
            out["whoami_deploy_access"] = line.split(":", 1)[1].strip(" │|")
    code, txt = run(["workflow", "supported-chains", "--output", "json"])
    out["supported_chains_exit"] = code
    raw = txt.strip()
    try:
        start = raw.index("[") if "[" in raw else raw.index("{")
        data = json.loads(raw[start:raw.rindex("]" if raw.startswith("[", start) else "}") + 1])
        (config.DATA / "cre_supported_chains.json").write_text(json.dumps(data, indent=1))
        flat = json.dumps(data).lower()
    except Exception:
        out["supported_chains_raw"] = raw[:1500]
        (config.DATA / "cre_supported_chains.json").write_text(json.dumps({"exit": code, "output": raw[:4000]}, indent=1))
        flat = raw.lower()
    # exact chain-selector names (github.com/smartcontractkit/chain-selectors)
    want = {"robinhood_testnet_46630": "robinhood-testnet", "base_sepolia": "ethereum-testnet-sepolia-base-1",
            "arbitrum_sepolia": "ethereum-testnet-sepolia-arbitrum-1", "ethereum_sepolia": "ethereum-testnet-sepolia"}
    try:
        names = {x["chainName"] for x in data}
    except Exception:
        names = set()
    out["n_chains"] = len(names)
    out["chains_present"] = {k: (v in names) if names else (f'"{v}"' in flat) for k, v in want.items()}
    out["deploy_access"] = "requested, pending (owner, 2026-12-04)"
    out["account_access_note"] = "`cre account access` checks *or requests* access, so it was not run (amendment 4)."
    return out


def log_sources(spoke: str, ref_tx: str | None) -> dict:
    alch = R.base()
    head = alch.block_number()
    # deployment block by bisection on eth_getCode (archive)
    lo, hi = 0, head
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if len(alch.code(spoke, mid)) > 2:
            hi = mid
        else:
            lo = mid
    deploy = hi
    deploy_ts = datetime.fromtimestamp(alch.block_ts(deploy), timezone.utc).isoformat()
    # reference window holding a spoke log (from an activity tx)
    ref_block = None
    if ref_tx:
        rc = alch.call("eth_getTransactionReceipt", [ref_tx])
        ref_block = int(rc["blockNumber"], 16)
    sources = [("alchemy", config.base_rpc())] + [(config.host_of(u), u) for u in config.PUBLIC_BASE_RPCS]
    rows, summary = [], []
    ref_logs = None
    for name, url in sources:
        client = http.Client(max_tries=1)
        rpc = R.RPC(url, client=client, name=name)
        prov = logprobe.rpc_provider(rpc, spoke)
        delay = 0.1 if name == "alchemy" else 1.0
        correct = None
        if ref_block:
            a = prov(ref_block - 5, ref_block + 4)
            if a.ok:
                k = logprobe.logs_key(a.logs)
                if name == "alchemy":
                    ref_logs = k
                    correct = True
                else:
                    correct = ref_logs is not None and k == ref_logs
            time.sleep(delay)
        best = {}
        for mode in ("from_deploy", "to_head"):
            log = []
            r = logprobe.probe_ranges(prov, start=deploy, head=head - 20, mode=mode, delay=delay, log=log)
            for x in log:
                rows.append(dict(source=name, **x, correct=correct))
            best[mode] = r
        cap = min(best["from_deploy"]["largest_ok"], best["to_head"]["largest_ok"])
        summary.append(dict(source=name, cap_from_deploy=best["from_deploy"]["largest_ok"], cap_to_head=best["to_head"]["largest_ok"],
                            exact=best["from_deploy"]["exact_cap"], error=best["to_head"]["error"][:200] or best["from_deploy"]["error"][:200],
                            correct_10_block=correct,
                            requests_full_scan=logprobe.requests_needed(head - deploy, cap) if cap else None))
    # Blockscout Base logs API
    bs = {}
    try:
        j = http.Client(max_tries=1).get_json(f"{config.BLOCKSCOUT_BASE}/addresses/{spoke}/logs", cache=False)
        bs = dict(ok=True, items_per_page=len(j.get("items", [])))
    except Exception as e:
        bs = dict(ok=False, error=str(e)[:200])
    # alchemy_getAssetTransfers from deployment for one c-token
    A = json.loads((config.CONFIG / "addresses.json").read_text())
    tok = A["NVDAc"]["address"]
    pages, n, first_block, last_block, key = 0, 0, None, None, None
    while pages < 200:
        p = {"fromBlock": hex(deploy), "toBlock": hex(head), "contractAddresses": [tok], "category": ["erc20"],
             "maxCount": "0x3e8", "order": "asc", "withMetadata": False}
        if key:
            p["pageKey"] = key
        res = alch.call("alchemy_getAssetTransfers", [p], cache=False)
        pages += 1
        n += len(res["transfers"])
        if res["transfers"]:
            if first_block is None:
                first_block = int(res["transfers"][0]["blockNum"], 16)
            last_block = int(res["transfers"][-1]["blockNum"], 16)
        key = res.get("pageKey")
        if not key:
            break
    frac = (last_block - deploy) / (head - deploy) if last_block and head > deploy else None
    at = dict(token="NVDAc", pages=pages, transfers=n, complete=key is None, first_block=first_block, last_block=last_block,
              coverage=frac, est_pages_full=(round(pages / frac) if frac and key else pages), page_cap=200)
    pd.DataFrame(rows).to_csv(config.DATA / "log_sources.csv", index=False)
    pd.DataFrame(summary).to_csv(config.DATA / "log_sources_summary.csv", index=False)
    return dict(spoke=spoke, deploy_block=deploy, deploy_ts=deploy_ts, head=head, blocks=head - deploy,
                ref_block=ref_block, summary=summary, blockscout=bs, asset_transfers=at,
                subgraph="No Aave V4 subgraph in aave/protocol-subgraphs as of 2026-12-04 (Base lists V3 only). No Graph account created.",
                cu=alch.cu)


def run() -> dict:
    rpc = R.base()
    out = {"archive": archive_check(rpc)}
    s6 = results.load("s6") or {}
    res = pd.read_csv(config.DATA / "aave_reserves.csv")
    src = res[res.symbol == "NVDAc"].price_source.iloc[0]
    fb = s6.get("fork_block") or out["archive"]["block"]
    out["fork"] = fork_smoke(int(fb), src)
    out["fork"]["source"] = src
    out["cre"] = cre()
    try:
        out["rh_testnet"] = rh_testnet.run()
    except Exception as e:
        out["rh_testnet"] = {"error": str(e)[:300]}
    s3 = results.load("s3") or {}
    acts = json.loads((config.RAW / "aave" / f"activities_{s3['spoke'].lower()}.json").read_text())
    ref_tx = next((a["txHash"] for a in acts if a.get("txHash") and a["__typename"] == "SupplyActivity"), None)
    out["logs"] = log_sources(s3["spoke"], ref_tx)
    out["pyth"] = "skipped (D-005)"
    results.save("s7", out)
    rpc.save_headers()
    return out
