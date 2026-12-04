"""Multicall3 aggregate3 encode/decode and adaptive chunking."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from eth_abi import decode, encode
from eth_utils import function_signature_to_4byte_selector

MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
AGG3 = "aggregate3((address,bool,bytes)[])"


class ChunkTooLarge(RuntimeError):
    pass


@dataclass
class Call:
    target: str
    sig: str
    in_types: list = field(default_factory=list)
    args: list = field(default_factory=list)
    out_types: list = field(default_factory=list)

    def data(self) -> bytes:
        d = function_signature_to_4byte_selector(self.sig)
        if self.in_types:
            d += encode(self.in_types, self.args)
        return d


def encode_aggregate3(calls: list[Call]) -> str:
    body = encode(["(address,bool,bytes)[]"], [[(c.target, True, c.data()) for c in calls]])
    return "0x" + (function_signature_to_4byte_selector(AGG3) + body).hex()


def decode_aggregate3(raw: str, calls: list[Call]) -> list:
    (res,) = decode(["(bool,bytes)[]"], bytes.fromhex(raw[2:] if raw.startswith("0x") else raw))
    out = []
    for (ok, data), c in zip(res, calls):
        if not ok or (c.out_types and len(data) == 0):
            out.append(None)
            continue
        try:
            out.append(decode(c.out_types, data))
        except Exception:
            out.append(None)
    return out


def run_chunked(items: list, runner: Callable[[list], list], size: int = 50) -> tuple[list, int]:
    """Run `runner` over chunks of items; halve the chunk size on ChunkTooLarge. Returns (results, final size)."""
    out, i = [], 0
    while i < len(items):
        chunk = items[i:i + size]
        try:
            out.extend(runner(chunk))
            i += len(chunk)
        except ChunkTooLarge:
            if size == 1:
                raise
            size = max(1, size // 2)
    return out, size


class Multicall:
    def __init__(self, rpc, max_calls: int = 400):
        self.rpc = rpc
        self.max_calls = max_calls

    def _run(self, calls: list[Call], block) -> list:
        from spike.chain.rpc import RPCError
        try:
            raw = self.rpc.eth_call(MULTICALL3, encode_aggregate3(calls), block)
        except RPCError as e:
            msg = str(e).lower()
            if any(s in msg for s in ("gas", "too large", "size", "limit", "timeout", "exceed")):
                raise ChunkTooLarge(msg)
            raise
        return decode_aggregate3(raw, calls)

    def call(self, calls: list[Call], block) -> list:
        out, self.max_calls = run_chunked(calls, lambda ch: self._run(ch, block), size=self.max_calls)
        return out
