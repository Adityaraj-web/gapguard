"""JSON-RPC for the F09 runner: guards (E7, D-019, Q11), ABI from the Foundry artifacts, event decoding and the
MockKeystoneForwarder header. The RPC URL is never printed or put in an error (it may carry a key).

Dry run: http://127.0.0.1 only, an anvil client, chain id 31337 or 46630 (an Anvil fork of the testnet).
Testnet: chain id 46630, not localhost, not anvil. Every other chain is refused.
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from eth_abi import decode, encode
from eth_utils import keccak, to_checksum_address

from gapguard import paths

OUT = paths.REPO / "contracts" / "out"
TESTNET = 46630
LOCAL_IDS = (31337, TESTNET)
FORWARDER = "0x0b93082D9b3C7C97fAcd250082899BAcf3af3885"   # MockKeystoneForwarder on 46630 (F09 D2)


class GuardError(RuntimeError):
    pass


def _is_local(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    return u.scheme == "http" and u.hostname == "127.0.0.1"


def guard_dry(url: str, client: str, chain_id: int) -> None:
    if not _is_local(url):
        raise GuardError("dry run: the RPC must be http://127.0.0.1:<port> (Anvil)")
    if not client.lower().startswith("anvil"):
        raise GuardError("dry run: the node is not anvil (web3_clientVersion)")
    if chain_id not in LOCAL_IDS:
        raise GuardError(f"dry run: chain id {chain_id} is not 31337 or 46630 (D-019)")


def guard_testnet(url: str, client: str, chain_id: int) -> None:
    if chain_id != TESTNET:
        raise GuardError(f"testnet: chain id {chain_id} is not 46630; every other chain is refused (D-019)")
    if _is_local(url) or "localhost" in url:
        raise GuardError("testnet: the RPC is local; use --dry-run for Anvil")
    if client.lower().startswith("anvil"):
        raise GuardError("testnet: the node is anvil; use --dry-run")


class RpcError(RuntimeError):
    def __init__(self, err: dict):
        super().__init__(json.dumps(err)[:300])
        self.err = err

    @property
    def data(self) -> str | None:
        d = self.err.get("data")
        if isinstance(d, dict):
            d = d.get("data")
        return d if isinstance(d, str) else None


class Rpc:
    def __init__(self, url: str, timeout: float = 60):
        self._url = url
        self._timeout = timeout
        self._id = 0

    @property
    def is_local(self) -> bool:
        return _is_local(self._url)

    def call(self, method: str, params: list | None = None):
        self._id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or []}).encode()
        req = urllib.request.Request(self._url, body, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:
                res = json.loads(r.read())
        except OSError as e:                      # never echo the URL
            raise RuntimeError(f"rpc {method}: {type(e).__name__}") from None
        if "error" in res:
            raise RpcError(res["error"])
        return res["result"]

    # helpers
    def chain_id(self) -> int:
        return int(self.call("eth_chainId"), 16)

    def client(self) -> str:
        return self.call("web3_clientVersion")

    def block(self, tag="latest") -> dict:
        return self.call("eth_getBlockByNumber", [tag if isinstance(tag, str) else hex(tag), False])

    def now(self) -> int:
        return int(self.block()["timestamp"], 16)

    def block_number(self) -> int:
        return int(self.call("eth_blockNumber"), 16)

    def eth_call(self, to: str, data: str, frm: str | None = None, block="latest") -> str:
        tx = {"to": to, "data": data}
        if frm:
            tx["from"] = frm
        return self.call("eth_call", [tx, block])

    def balance(self, a: str) -> int:
        return int(self.call("eth_getBalance", [a, "latest"]), 16)

    def receipt(self, h: str) -> dict:
        return self.call("eth_getTransactionReceipt", [h])

    def logs(self, address: str | list, from_block: int, to_block: int | str = "latest", topics=None) -> list:
        f = {"address": address, "fromBlock": hex(from_block),
             "toBlock": to_block if isinstance(to_block, str) else hex(to_block)}
        if topics:
            f["topics"] = topics
        return self.call("eth_getLogs", [f])

    def gas_price(self) -> int:
        return int(self.call("eth_gasPrice"), 16)

    def txs_in(self, b0: int, b1: int) -> list[dict]:
        """Every transaction in blocks (b0, b1] with its receipt (gas accounting)."""
        out = []
        for n in range(b0 + 1, b1 + 1):
            blk = self.call("eth_getBlockByNumber", [hex(n), True])
            for tx in blk["transactions"]:
                r = self.receipt(tx["hash"])
                out.append({"hash": tx["hash"], "from": tx["from"].lower(), "to": (tx.get("to") or "").lower(),
                            "created": (r.get("contractAddress") or "").lower(),
                            "gasUsed": int(r["gasUsed"], 16), "status": int(r["status"], 16), "block": n,
                            "logs": r["logs"]})
        return out


# ---------------------------------------------------------------- ABI from contracts/out
def _arg(t: str, a):
    """ret()/decode_log shape bytesN as 0x strings; accept them back as call arguments (exact length only)."""
    m = re.fullmatch(r"bytes(\d+)", t)
    if m and isinstance(a, str):
        n = int(m.group(1))
        if not re.fullmatch(r"0x[0-9a-fA-F]{%d}" % (2 * n), a):
            raise ValueError(f"{t} argument must be 0x + {2 * n} hex digits")
        return bytes.fromhex(a[2:])
    return a


def _canon(t: dict) -> str:
    if t["type"].startswith("tuple"):
        return "(" + ",".join(_canon(c) for c in t["components"]) + ")" + t["type"][5:]
    return t["type"]


def _shape(t: dict, v):
    """Decoded tuple → dict by component names (recursively)."""
    if t["type"] == "tuple":
        return {c["name"]: _shape(c, x) for c, x in zip(t["components"], v)}
    if t["type"].startswith("tuple["):
        e = {**t, "type": "tuple"}
        return [_shape(e, x) for x in v]
    if t["type"] == "address":
        return to_checksum_address(v)
    if t["type"].startswith("address["):
        return [to_checksum_address(x) for x in v]
    if t["type"].startswith("bytes"):
        return "0x" + v.hex() if isinstance(v, bytes) else v
    return v


@dataclass
class Event:
    name: str
    inputs: list
    topic0: str


class Abi:
    _cache: dict[str, "Abi"] = {}

    def __init__(self, abi: list):
        self.fns = {}
        for f in abi:
            if f["type"] == "function":
                self.fns.setdefault(f["name"], f)
        self.events: dict[str, Event] = {}
        self.events_by_name: dict[str, Event] = {}
        for e in abi:
            if e["type"] == "event":
                sig = f"{e['name']}({','.join(_canon(i) for i in e['inputs'])})"
                ev = Event(e["name"], e["inputs"], "0x" + keccak(text=sig).hex())
                self.events[ev.topic0] = ev
                self.events_by_name[e["name"]] = ev
        self.errors = {}
        for e in abi:
            if e["type"] == "error":
                sig = f"{e['name']}({','.join(_canon(i) for i in e['inputs'])})"
                self.errors["0x" + keccak(text=sig)[:4].hex()] = e

    @classmethod
    def load(cls, name: str, file: str | None = None) -> "Abi":
        key = f"{file or name}:{name}"
        if key not in cls._cache:
            p = OUT / f"{file or name}.sol" / f"{name}.json"
            cls._cache[key] = cls(json.loads(p.read_text())["abi"])
        return cls._cache[key]

    def call(self, fn: str, *args) -> str:
        f = self.fns[fn]
        types = [_canon(i) for i in f["inputs"]]
        sel = keccak(text=f"{fn}({','.join(types)})")[:4]
        return "0x" + (sel + encode(types, [_arg(t, a) for t, a in zip(types, args)])).hex()

    def ret(self, fn: str, data: str):
        f = self.fns[fn]
        outs = f["outputs"]
        vals = decode([_canon(o) for o in outs], bytes.fromhex(data[2:]))
        shaped = [_shape(o, v) for o, v in zip(outs, vals)]
        return shaped[0] if len(shaped) == 1 else shaped

    def decode_log(self, log: dict) -> dict | None:
        ev = self.events.get(log["topics"][0]) if log["topics"] else None
        if ev is None:
            return None
        out = {"event": ev.name, "address": log["address"], "block": int(log["blockNumber"], 16),
               "tx": log["transactionHash"], "logIndex": int(log["logIndex"], 16)}
        idx = [i for i in ev.inputs if i["indexed"]]
        for i, t in zip(idx, log["topics"][1:]):
            v = decode([_canon(i)], bytes.fromhex(t[2:]))[0] if not i["type"].startswith(("tuple", "bytes", "string")) \
                or i["type"] in ("bytes32",) else t
            out[i["name"]] = _shape(i, v) if not isinstance(v, str) else v
        non = [i for i in ev.inputs if not i["indexed"]]
        vals = decode([_canon(i) for i in non], bytes.fromhex(log["data"][2:]))
        for i, v in zip(non, vals):
            out[i["name"]] = _shape(i, v)
        if "asset" in out and isinstance(out["asset"], str):
            out["asset"] = out["asset"].lower()
        for k in ("user", "bidder", "liquidator"):
            if isinstance(out.get(k), str):
                out[k] = out[k].lower()
        return out

    def error_of(self, data: str | None) -> tuple[str, list] | None:
        if not data or len(data) < 10:
            return None
        e = self.errors.get(data[:10])
        if e is None:
            return None
        vals = decode([_canon(i) for i in e["inputs"]], bytes.fromhex(data[10:]))
        return e["name"], list(vals)


# ---------------------------------------------------------------- MockKeystoneForwarder (F09 D2)
def raw_report(report: bytes, *, owner: str, name: bytes, execution_id: bytes, timestamp: int,
               workflow_cid: bytes = b"\x00" * 32, report_id: bytes = b"\x00\x01") -> bytes:
    """rawReport = version 1 | execution id 32 | timestamp 4 | don id 4 | don config version 4  (45 bytes)
                 | metadata: workflow cid 32 | workflow name 10 | workflow owner 20 | report id 2  (64 bytes) | report."""
    if len(name) != 10 or len(execution_id) != 32:
        raise ValueError("name must be 10 bytes, execution id 32")
    head = b"\x01" + execution_id + timestamp.to_bytes(4, "big") + b"\x00" * 8
    meta = workflow_cid + name + bytes.fromhex(owner[2:]) + report_id
    return head + meta + report
