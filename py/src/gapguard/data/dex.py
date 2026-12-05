"""P5: DEX weekend prices. The price implied by the chosen c-token/USDC pool at a block, against the frozen oracle."""
from __future__ import annotations

from fractions import Fraction

Q192 = 2 ** 192


def price_from_sqrt(sqrt_price_x96: int, dec0: int, dec1: int, base_is_token0: bool) -> float:
    """Human price of the base token in quote-token units. sqrtPriceX96^2 / 2^192 = raw token1 per raw token0."""
    p = Fraction(sqrt_price_x96 * sqrt_price_x96, Q192) * Fraction(10 ** dec0, 10 ** dec1)   # token1 per token0
    return float(p if base_is_token0 else 1 / p)


def price_from_reserves(r_base: int, r_quote: int, dec_base: int, dec_quote: int) -> float:
    """Spot price of a classic (x*y=k) pool: quote per base."""
    return float(Fraction(r_quote, 10 ** dec_quote) / Fraction(r_base, 10 ** dec_base))


def choose_venue(cands: list[dict]) -> tuple[dict | None, str]:
    """Lowest slippage at $250k; ties go to the higher $100 out. The reason lists every candidate."""
    if not cands:
        return None, "no_direct_pool"
    reason = "slip_250k: " + ", ".join(
        f"{c['venue']}={c['slip_250k']:.4f}" if c.get("slip_250k") is not None else f"{c['venue']}=unquotable" for c in cands)
    ok = [c for c in cands if c.get("slip_250k") is not None]
    if not ok:
        return None, reason
    return min(ok, key=lambda c: (c["slip_250k"], -(c.get("out_100") or 0))), reason


def r_dex(dex_price, oracle_frozen):
    return None if dex_price is None or oracle_frozen is None else dex_price / oracle_frozen - 1


# ---------------- chain I/O ----------------
def slot0_raw(rpc, pool: str, block: int) -> bytes:
    from spike.chain.rpc import calldata
    return bytes.fromhex(rpc.eth_call(pool, calldata("slot0()"), block)[2:])


def decimals(rpc, token: str, block: int) -> int:
    return rpc.call_fn(token, "decimals()", ["uint8"], block=block)[0]


def pool_tokens(rpc, pool: dict, block: int) -> tuple[str, str]:
    if pool["kind"] == "v4":
        return pool["key"][0], pool["key"][1]
    t0 = rpc.call_fn(pool["pool"], "token0()", ["address"], block=block)[0]
    t1 = rpc.call_fn(pool["pool"], "token1()", ["address"], block=block)[0]
    return t0, t1


def pool_price(rpc, A, pool: dict, base: str, block: int) -> dict:
    """Spot price of `base` in the other token of the pool, from on-chain state and decimals."""
    t0, t1 = pool_tokens(rpc, pool, block)
    d0, d1 = decimals(rpc, t0, block), decimals(rpc, t1, block)
    is0 = t0.lower() == base.lower()
    out = dict(token0=t0, token1=t1, dec0=d0, dec1=d1, base_is_token0=is0)
    if pool["kind"] == "classic":
        r0, r1, _ = rpc.call_fn(pool["pool"], "getReserves()", ["uint256", "uint256", "uint256"], block=block)
        out.update(method="getReserves", reserve0=r0, reserve1=r1,
                   price=price_from_reserves(r0, r1, d0, d1) if is0 else price_from_reserves(r1, r0, d1, d0))
        return out
    if pool["kind"] == "v4":
        sp = rpc.call_fn(A["uniswap_v4_stateview"], "getSlot0(bytes32)", ["uint160", "int24", "uint24", "uint24"],
                         ["bytes32"], [bytes.fromhex(pool["pool"][2:])], block=block)[0]
        out.update(method="StateView.getSlot0", slot0_len=None)
    else:
        raw = slot0_raw(rpc, pool["pool"], block)
        sp = int.from_bytes(raw[:32], "big")
        out.update(method="slot0", slot0_len=len(raw))
    out.update(sqrt_price_x96=sp, price=price_from_sqrt(sp, d0, d1, is0))
    return out


def pool_to_json(p: dict) -> str:
    import json
    return json.dumps(p, sort_keys=True)


def pool_from_json(s: str) -> dict:
    import json
    p = json.loads(s)
    if "key" in p:
        p["key"] = tuple(p["key"])
    return p


def quote_candidates(rpc, A, tok: str, usdc: str, px: float, dec: int, block: int) -> list[dict]:
    """Every direct tok/USDC pool at `block` with its $100 out and $250k slippage (spike S4 formula)."""
    from spike import depth
    out = []
    for p in depth.discover(rpc, A, tok, usdc, block):
        a100 = int(100 / px * 10 ** dec)
        o100 = depth.quote(rpc, A, p, tok, usdc, a100, block)
        slip = None
        if o100:
            ref = (o100 / 1e6) / (a100 / 10 ** dec)
            amt = int(250_000 / ref * 10 ** dec)
            o = depth.quote(rpc, A, p, tok, usdc, amt, block)
            slip = (1 - ((o / 1e6) / (amt / 10 ** dec)) / ref) if o else 1.0   # revert with a working $100 quote: no depth
        out.append(dict(venue=p["venue"], pool=p, out_100=(o100 / 1e6) if o100 else None, slip_250k=slip))
    return out


class Venues:
    """Venue choice per (closure, token) at the closure's pre_resume block, cached in py/data/raw/venues.json."""

    def __init__(self, path):
        import json
        self.path = path
        self.d = json.loads(path.read_text()) if path.exists() else {}

    def get(self, rpc, A, closure_id: str, sym: str, tok: str, usdc: str, px: float, dec: int, block: int) -> dict:
        k = f"{closure_id}|{sym}"
        if k not in self.d:
            cands = quote_candidates(rpc, A, tok, usdc, px, dec, block)
            best, reason = choose_venue(cands)
            self.d[k] = dict(block=block, reason=reason, pool=pool_to_json(best["pool"]) if best else None,
                             slip_250k=best["slip_250k"] if best else None)
        return self.d[k]

    def save(self):
        import json
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.d, indent=1, sort_keys=True))


def build(ctx) -> dict:
    """data/dex_weekend.csv: per complete closure since launch, token and kept checkpoint, the chosen pool's spot
    price and r_dex against the frozen oracle answer from data/oracle_reopen.csv."""
    import pandas as pd
    from spike import depth
    from spike.timeutil import boundaries

    from gapguard import io, paths
    from gapguard.data.closures import checkpoints
    from gapguard.data.oracle_reopen import iso, split_closures
    done, pend = split_closures(ctx.closures_upto_now, ctx.launch, ctx.now)
    ctx.pending["P5"] = pend
    orc = pd.read_csv(ctx.data / "oracle_reopen.csv").set_index(["closure_id", "token"])
    rpc = io.base_rpc()
    f = io.finder(rpc)
    A = depth.addrs()
    usdc = A["USDC"]
    ven = Venues(paths.RAW / "venues.json")
    rows = []
    for c in done:
        b_pre = f.block_at(int(boundaries(c)["pre_resume"].timestamp()))
        kept = checkpoints(c)[0]
        for sym in sorted(orc.loc[c.id].index):
            o = orc.loc[(c.id, sym)]
            tok = A[sym]
            dec = rpc.call_fn(tok, "decimals()", ["uint8"], block=b_pre)[0]
            v = ven.get(rpc, A, c.id, sym, tok, usdc, float(o.pre_answer), dec, b_pre)
            pool = pool_from_json(v["pool"]) if v["pool"] else None
            for k, t in kept.items():
                blk = f.block_at(int(t.timestamp()))
                r = dict(closure_id=c.id, token=sym, checkpoint=k, t_utc=iso(int(t.timestamp())), block=blk,
                         block_ts=iso(rpc.block_ts(blk)), venue=pool["venue"] if pool else None,
                         pool=pool["pool"] if pool else None, venue_block=v["block"], venue_slip_250k=v["slip_250k"],
                         choice_reason=v["reason"], price_method=None, dex_price=None,
                         oracle_frozen=float(o.pre_answer), oracle_frozen_block=int(o.pre_block), r_dex=None, note="")
                if pool is None:
                    r["note"] = "no_venue"
                else:
                    try:
                        st = pool_price(rpc, A, pool, tok, blk)
                        r.update(price_method=st["method"], dex_price=st["price"], r_dex=r_dex(st["price"], r["oracle_frozen"]))
                    except Exception as e:      # pool not created yet at this block, or empty return
                        r["note"] = f"price_unavailable: {type(e).__name__}"
                rows.append(r)
    ven.save(); f.save(); rpc.save_headers()
    df = pd.DataFrame(rows).sort_values(["closure_id", "token", "t_utc"]).reset_index(drop=True)
    ctx.write_csv("dex_weekend.csv", df)
    return {"closures": len(done), "rows": len(df), "pending": pend, "venues": df.venue.value_counts().to_dict(),
            "notes": df.note[df.note != ""].value_counts().to_dict(),
            "r_dex_abs_max": float(df.r_dex.abs().max()), "cu_live": rpc.cu_live, "live_methods": dict(rpc.live_methods)}
