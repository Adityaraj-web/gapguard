"""S7 wide log-range probe. The ONLY module in F01 that calls eth_getLogs.

Never loops a small window over history: it probes range sizes, then reports how many requests a full
deployment -> head scan would need.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from spike import config as _config

_config.CU.setdefault("eth_getLogs", 75)   # Alchemy CU for the only getLogs caller

LADDER = (10, 100, 1_000, 10_000, 100_000, 1_000_000)


@dataclass
class Attempt:
    ok: bool
    err: str
    latency_ms: float
    n_logs: int
    logs: list | None = None


def requests_needed(n_blocks: int, cap: int) -> int:
    return -(-n_blocks // cap)


def probe_ranges(provider: Callable[[int, int], Attempt], start: int, head: int, mode: str,
                 sleep: Callable[[float], None] = time.sleep, delay: float = 1.0, search_cap: bool = True,
                 max_search_calls: int = 20, log: list | None = None) -> dict:
    """Try the ladder; a size that fails twice in a row stops the ladder. Then bisect for the exact cap."""
    log = log if log is not None else []

    def attempt(n):
        frm, to = (start, start + n - 1) if mode == "from_deploy" else (head - n + 1, head)
        a = provider(frm, to)
        log.append(dict(mode=mode, size=n, ok=a.ok, err=a.err[:300], latency_ms=round(a.latency_ms, 1), n_logs=a.n_logs))
        sleep(delay)
        return a

    largest, smallest_fail, last_err = 0, None, ""
    for n in LADDER:
        a = attempt(n)
        if not a.ok:
            a = attempt(n)            # second try at the same size
        if a.ok:
            largest = n
        else:
            smallest_fail, last_err = n, a.err
            break
    exact = False
    if search_cap and smallest_fail and largest:
        lo, hi, k = largest, smallest_fail, 0
        while hi - lo > 1 and k < max_search_calls:
            mid = (lo + hi) // 2
            if attempt(mid).ok:
                lo = mid
            else:
                hi = mid
            k += 1
        largest, exact = lo, hi - lo == 1
    return {"mode": mode, "largest_ok": largest, "smallest_fail": smallest_fail, "exact_cap": exact,
            "error": last_err, "attempts": log}


def rpc_provider(rpc, address: str) -> Callable[[int, int], Attempt]:
    from spike.chain.rpc import RPCError
    from spike.http import HTTPFailure

    def p(frm, to):
        t = time.time()
        try:
            res = rpc.call("eth_getLogs", [{"address": address, "fromBlock": hex(frm), "toBlock": hex(to)}], cache=False)
            return Attempt(True, "", (time.time() - t) * 1000, len(res), res)
        except (RPCError, HTTPFailure) as e:
            return Attempt(False, str(e), (time.time() - t) * 1000, 0)
        except Exception as e:  # timeouts etc.
            return Attempt(False, repr(e), (time.time() - t) * 1000, 0)
    return p


def logs_key(logs: list) -> set:
    return {(int(l["blockNumber"], 16), l["transactionHash"].lower(), int(l["logIndex"], 16), tuple(l["topics"]), l["data"]) for l in logs}
