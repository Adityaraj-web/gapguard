"""Minimal JSON-RPC over the polite client. One call per request; counts Alchemy CU."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from eth_abi import decode, encode
from eth_utils import function_signature_to_4byte_selector, to_checksum_address

from spike import config, http


class RPCError(RuntimeError):
    def __init__(self, err):
        super().__init__(json.dumps(err)[:400])
        self.err = err


def selector(sig: str) -> bytes:
    return function_signature_to_4byte_selector(sig)


def calldata(sig: str, types: list[str] | None = None, args: list | None = None) -> str:
    data = selector(sig)
    if types:
        data += encode(types, args or [])
    return "0x" + data.hex()


def hexblock(b: int | str) -> str:
    return b if isinstance(b, str) else hex(b)


class RPC:
    def __init__(self, url: str, client: http.Client | None = None, name: str | None = None):
        self.url = url
        self.client = client or http.client()
        self.name = name or config.host_of(url)
        self.cu = 0
        self.methods: Counter[str] = Counter()
        self._id = 0
        self._hdr_path = config.RAW / "blocks" / f"headers_{self.name}.json"
        self._headers: dict[int, int] | None = None

    # --- core ---
    def call(self, method: str, params: list, cache: bool = True, raw_error: bool = False):
        self._id += 1
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        self.methods[method] += 1
        if "alchemy" in self.url:
            self.cu += config.CU.get(method, 26)
        res = self.client.post_json(self.url, body, cache=cache)
        if isinstance(res, dict) and "error" in res:
            if raw_error:
                return res
            raise RPCError(res["error"])
        return res["result"]

    # --- helpers ---
    def chain_id(self) -> int:
        return int(self.call("eth_chainId", [], cache=False), 16)

    def block_number(self) -> int:
        return int(self.call("eth_blockNumber", [], cache=False), 16)

    def block(self, n: int | str) -> dict:
        cache = not isinstance(n, str)
        return self.call("eth_getBlockByNumber", [hexblock(n), False], cache=cache)

    def _load_headers(self):
        if self._headers is None:
            self._headers = {}
            if self._hdr_path.exists():
                self._headers = {int(k): v for k, v in json.loads(self._hdr_path.read_text()).items()}

    def save_headers(self):
        if self._headers is not None:
            self._hdr_path.parent.mkdir(parents=True, exist_ok=True)
            self._hdr_path.write_text(json.dumps(self._headers))

    def block_ts(self, n: int) -> int:
        self._load_headers()
        if n not in self._headers:
            b = self.block(n)
            if b is None:
                raise RPCError({"message": f"block {n} not found"})
            self._headers[n] = int(b["timestamp"], 16)
            if len(self._headers) % 50 == 0:
                self.save_headers()
        return self._headers[n]

    def eth_call(self, to: str, data: str, block: int | str = "latest") -> str:
        return self.call("eth_call", [{"to": to, "data": data}, hexblock(block)], cache=not isinstance(block, str))

    def call_fn(self, to: str, sig: str, out_types: list[str], in_types=None, args=None, block="latest"):
        raw = self.eth_call(to, calldata(sig, in_types, args), block)
        b = bytes.fromhex(raw[2:])
        return decode(out_types, b)

    def code(self, addr: str, block: int | str = "latest") -> str:
        return self.call("eth_getCode", [addr, hexblock(block)], cache=not isinstance(block, str))


def checksum(a: str) -> str:
    return to_checksum_address(a)


_base: RPC | None = None


def base() -> RPC:
    global _base
    if _base is None:
        _base = RPC(config.base_rpc(), name="alchemy-base")
    return _base
