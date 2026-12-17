"""F10 step 1 (a)+(c): the Robinhood Chain testnet PUBLIC RPC, as a browser would use it, and the F09 deployment on it.

Read-only: eth_chainId, eth_blockNumber, eth_getBlockByNumber, eth_call, eth_getCode, eth_getLogs and HTTP OPTIONS.
No transaction, no key, no .env read: the URL is the public one.
Source of the URL: docs.robinhood.com/chain/connecting, "Public Endpoints" table, RPC row, testnet column
(read 2026-12-17). The page says the public endpoints "are available but are rate-limited and not recommended for
production use" and gives no numbers.

Checks: chain id; CORS (preflight + headers on a real POST) for a localhost and a vercel.app origin; JSON-RPC batch;
eth_getLogs maximum block range (doubling, then bisection); rate-limit behaviour (gentle ramp, stops at the first 429);
latest vs safe vs finalized lag; historical eth_call depth; block rate; code at the 9 deployed addresses; the window
schedule on BandRegistry and ShadowBandRegistry and the shadow bands; market.borrowers() vs the wallets file; the cost
of locating a window's start block.
Output: py/data/raw/diag/f10_public_rpc.txt (gitignored). Usage: uv run python scripts/diag_f10_public_rpc.py
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

from _diag import Tee
from eth_abi import decode
from gapguard import paths
from spike.chain.rpc import calldata

URL = "https://rpc.testnet.chain.robinhood.com"
ORIGINS = ("http://localhost:3000", "https://gapguard.vercel.app")
UA = "gapguard-diag"
DEP = json.loads((paths.REPO / "deployments" / "robinhood-testnet.json").read_text())
WAL = json.loads((paths.REPO / "deployments" / "wallets.robinhood-testnet.json").read_text())["wallets"]
ADDR = {n: v["address"] for n, v in DEP["contracts"].items()}
DEPLOY_FIRST = 165_829_361
N_REQ = 0


class Http429(RuntimeError):
    pass


def post(body, origin: str | None = None, timeout: int = 30):
    """Raw POST; returns (status, headers, parsed json). Raises Http429 on 429."""
    global N_REQ
    N_REQ += 1
    h = {"Content-Type": "application/json", "User-Agent": UA}
    if origin:
        h["Origin"] = origin
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), json.loads(r.read())
    except urllib.error.HTTPError as e:
        hdr = dict(e.headers or {})
        if e.code == 429:
            raise Http429(json.dumps({k: v for k, v in hdr.items() if "limit" in k.lower() or k.lower() == "retry-after"}))
        return e.code, hdr, {"http_error": e.code, "body": e.read()[:300].decode(errors="replace")}


def rpc(method: str, params: list):
    for attempt in range(5):
        try:
            _, _, j = post({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
            return j
        except Http429:
            time.sleep(2 ** attempt)
    raise RuntimeError(f"{method}: 429 five times")


def result(method: str, params: list):
    j = rpc(method, params)
    if "error" in j or "result" not in j:
        raise RuntimeError(f"{method}: {json.dumps(j)[:300]}")
    return j["result"]


def call(to: str, sig: str, types=None, args=None, block="latest"):
    return bytes.fromhex(result("eth_call", [{"to": to, "data": calldata(sig, types, args)},
                                             block if isinstance(block, str) else hex(block)])[2:])


def block(n="latest") -> dict:
    return result("eth_getBlockByNumber", [n if isinstance(n, str) else hex(n), False])


def main() -> int:
    t = Tee("f10_public_rpc")
    t(f"F10 public RPC diagnostic, {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, URL {URL}")
    fails: list[str] = []

    # chain id
    cid = int(result("eth_chainId", []), 16)
    t(f"\n[chain] eth_chainId = {cid}")
    if cid != 46630:
        fails.append("chain id")

    # CORS
    t("\n[CORS]")
    for o in ORIGINS:
        req = urllib.request.Request(URL, method="OPTIONS", headers={
            "Origin": o, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                st, hd = r.status, dict(r.headers)
        except urllib.error.HTTPError as e:
            st, hd = e.code, dict(e.headers or {})
        acao = {k: v for k, v in hd.items() if k.lower().startswith("access-control")}
        t(f"  preflight Origin {o}: HTTP {st}; {acao}")
        st2, hd2, j = post({"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []}, origin=o)
        acao2 = {k: v for k, v in hd2.items() if k.lower().startswith("access-control")}
        t(f"  POST      Origin {o}: HTTP {st2}; {acao2}; result {'ok' if 'result' in j else j}")
        allow = acao2.get("Access-Control-Allow-Origin") or acao2.get("access-control-allow-origin")
        pre_ok = st in (200, 204) and any(k.lower() == "access-control-allow-origin" for k in acao)
        if not (pre_ok and allow in ("*", o)):
            fails.append(f"CORS {o}")

    # batch
    _, _, jb = post([{"jsonrpc": "2.0", "id": i, "method": "eth_blockNumber", "params": []} for i in range(10)])
    t(f"\n[batch] 10-request JSON-RPC batch → {'list of ' + str(len(jb)) if isinstance(jb, list) else jb}")

    # head, block rate, lag
    head = block()
    hn, hts = int(head["number"], 16), int(head["timestamp"], 16)
    old = block(hn - 100_000)
    rate = 100_000 / (hts - int(old["timestamp"], 16))
    t(f"\n[head] latest {hn:,} ts {hts}; block rate over the last 100,000 blocks {rate:.2f} blocks/s")
    t("[lag] latest − safe / latest − finalized (seconds), 3 samples 3 s apart:")
    for _ in range(3):
        lt = block()
        sf = block("safe")
        fi = block("finalized")
        tl = int(lt["timestamp"], 16)
        t(f"  latest {int(lt['number'], 16):,}: safe −{tl - int(sf['timestamp'], 16)} s, "
          f"finalized −{tl - int(fi['timestamp'], 16)} s ({int(lt['number'], 16) - int(fi['number'], 16):,} blocks)")
        time.sleep(3)

    # historical eth_call depth
    t("\n[history] eth_call BandRegistry.windowCount() at:")
    for label, b in (("head − 1,000", hn - 1_000), ("head − 100,000", hn - 100_000),
                     ("first deploy block", DEPLOY_FIRST), ("deploy block + 300", DEPLOY_FIRST + 300)):
        try:
            raw = call(ADDR["BandRegistry"], "windowCount()", block=b)
            v = decode(["uint256"], raw)[0] if raw else "empty (no code yet)"
            t(f"  {label} ({b:,}): {v}")
        except Exception as e:  # noqa: BLE001
            t(f"  {label} ({b:,}): ERROR {str(e)[:200]}")

    def hist_ok(b: int) -> bool:
        return "result" in rpc("eth_call", [{"to": ADDR["BandRegistry"], "data": calldata("windowCount()")}, hex(b)])

    lo_d, hi_d = 1_000, 100_000
    while hi_d - lo_d > 500:
        mid = (lo_d + hi_d) // 2
        lo_d, hi_d = (mid, hi_d) if hist_ok(hn - mid) else (lo_d, mid)
    t(f"  → state history depth: ok at head − {lo_d:,}, fails at head − {hi_d:,} (≈ {lo_d / rate / 60:.0f} min)")

    # latency
    t("\n[latency] 8 requests each, 1 s apart (seconds, from this machine):")
    import statistics
    for name, m, p in (("eth_blockNumber", "eth_blockNumber", []),
                       ("eth_call", "eth_call", [{"to": ADDR["BandRegistry"], "data": calldata("windowCount()")}, "latest"]),
                       ("eth_getBlockByNumber", "eth_getBlockByNumber", ["latest", False])):
        xs = []
        for _ in range(8):
            s = time.time()
            rpc(m, p)
            xs.append(time.time() - s)
            time.sleep(1)
        t(f"  {name:22} median {statistics.median(xs):.2f}  min {min(xs):.2f}  max {max(xs):.2f}")

    # code
    t("\n[code] eth_getCode at latest:")
    for n, a in ADDR.items():
        c = result("eth_getCode", [a, "latest"])
        n_b = (len(c) - 2) // 2
        t(f"  {n:20} {a}  {n_b:,} bytes")
        if n_b == 0:
            fails.append(f"code {n}")

    # windows
    def windows(reg: str) -> list[tuple]:
        n = decode(["uint256"], call(reg, "windowCount()"))[0]
        return [decode(["(uint64,uint64,uint64,uint64)"],
                       call(reg, "windowAtIndex(uint256)", ["uint256"], [i]))[0] for i in range(n)]

    now = hts
    t(f"\n[windows] BandRegistry (demo); block time now {now}")
    dw = windows(ADDR["BandRegistry"])
    for w in dw:
        t(f"  closureId {w[0]} freeze {w[1]} resume {w[2]} crossEndsAt {w[3]}  {'(ended)' if w[3] <= now else '(current/future)'}")
    if not dw or dw[-1][0] != 90000004:
        fails.append("last demo window is not 90000004")
    cur = decode(["bool", "(uint64,uint64,uint64,uint64)"], call(ADDR["BandRegistry"], "currentWindow()"))
    t(f"  currentWindow() found={cur[0]}; phase()={decode(['uint8'], call(ADDR['BandRegistry'], 'phase()'))[0]}")

    t("\n[windows] ShadowBandRegistry")
    sw = windows(ADDR["ShadowBandRegistry"])
    for w in sw:
        t(f"  closureId {w[0]} freeze {w[1]} resume {w[2]} crossEndsAt {w[3]}  {'(ended)' if w[3] <= now else ''}")
    bands = 0
    for a in DEP["shadowAssets"]:
        isa = decode(["bool"], call(ADDR["ShadowBandRegistry"], "isAsset(address)", ["address"], [a]))[0]
        for w in sw:
            b = decode(["(uint256,uint256,uint256,uint256,uint64,uint8,uint8,bool)"],
                       call(ADDR["ShadowBandRegistry"], "bandFor(address,uint64)", ["address", "uint64"], [a, w[0]]))[0]
            bands += b[4] != 0
        if not isa:
            fails.append(f"shadow isAsset {a}")
    t(f"  shadow bands stored (bandFor.updatedAt != 0) over 7 assets × {len(sw)} windows: {bands}")

    # borrowers vs wallets file
    bor = [x.lower() for x in decode(["address[]"], call(ADDR["GapguardMarket"], "borrowers()"))[0]]
    roles = {v.lower(): k for k, v in WAL.items()}
    t(f"\n[market] borrowers() = {len(bor)}: {[roles.get(b, b) for b in bor]}")
    expect = {WAL[r].lower() for r in ("b1", "b2", "b3", "b4", "b5", "b6")}
    t(f"  b1–b6 ⊆ borrowers: {expect <= set(bor)}; borrowers not in wallets file: {[b for b in bor if b not in roles]}")

    # getLogs max range on BandRegistry (few logs)
    t("\n[getLogs] maximum block range ending at head (address = BandRegistry):")

    def logs_ok(span: int) -> tuple[bool, str]:
        j = rpc("eth_getLogs", [{"address": ADDR["BandRegistry"], "fromBlock": hex(hn - span + 1), "toBlock": hex(hn)}])
        if "result" in j:
            return True, f"{len(j['result'])} logs"
        return False, json.dumps(j.get("error", j))[:200]

    span, last_ok, first_bad = 1_000, 0, None
    while span <= 4_096_000:
        ok, msg = logs_ok(span)
        t(f"  {span:>9,} blocks: {'ok, ' + msg if ok else 'ERROR ' + msg}")
        if ok:
            last_ok = span
            span *= 2
        else:
            first_bad = span
            break
    if first_bad:
        lo, hi = last_ok, first_bad
        while hi - lo > max(1, lo // 200):
            mid = (lo + hi) // 2
            ok, msg = logs_ok(mid)
            lo, hi = (mid, hi) if ok else (lo, mid)
        t(f"  → maximum range ≈ {lo:,} blocks (fails at {hi:,}); last error: {logs_ok(hi)[1]}")
    else:
        t(f"  → no limit found up to {last_ok:,} blocks")
    win_blocks = (dw[-1][3] - dw[-1][1]) * rate if dw else 0
    t(f"  one demo window (freeze → crossEndsAt) ≈ {win_blocks:,.0f} blocks at {rate:.2f} blocks/s")

    # window start block: estimate + probes
    if dw:
        fz = dw[-1][1]
        est = hn - int((hts - fz) * rate)
        probes = 0
        for _ in range(4):
            b = block(est)
            probes += 1
            err = int(b["timestamp"], 16) - fz
            if -60 <= err <= 0:
                break
            est -= int((err + 30) * rate)
        t(f"\n[start block] window {dw[-1][0]} freeze {fz}: block {est:,} (ts {int(b['timestamp'], 16)}, "
          f"{err:+d} s) after {probes} getBlock probe(s)")

    # rate limit (last: it may trip the limit)
    t("\n[rate limit] eth_blockNumber, sequential, 3 s at each rate; stops at the first 429:")
    tripped = None
    for rps in (5, 10, 20):
        n_ok, t0 = 0, time.time()
        while time.time() - t0 < 3:
            s = time.time()
            try:
                post({"jsonrpc": "2.0", "id": 1, "method": "eth_blockNumber", "params": []})
                n_ok += 1
            except Http429 as e:
                tripped = (rps, n_ok, str(e))
                break
            time.sleep(max(0.0, 1 / rps - (time.time() - s)))
        t(f"  target {rps:>2} req/s: {n_ok} ok in {time.time() - t0:.1f} s ({n_ok / (time.time() - t0):.1f} req/s achieved)")
        if tripped:
            t(f"  429 at target {rps} req/s after {n_ok} ok; limit headers {tripped[2]}")
            break
    if not tripped:
        t("  no 429 up to 20 req/s target (sequential; achieved rate is bounded by latency)")

    t(f"\nrequests sent: {N_REQ}")
    t(f"RESULT {'PASS' if not fails else 'FAIL: ' + ', '.join(fails)}")
    t.save()
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
