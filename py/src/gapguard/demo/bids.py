"""F08 pool-arbitrage demand (replay.depth.build_bids, m = 1) for the testnet's 18-decimal faucet tokens (E2).

F08's Pool works in 8-decimal raw units (c = P_resume / 1e16; depth.sup_notional prices a unit at p / 1e16). Bid
prices (8-decimal USD per token) and budgets (USDC units) do not depend on the token's decimals; the supply enters
build_bids only as the notional cap of the demand curve. So the 18-decimal supply is passed in 8-decimal units
(supply / 1e10, exact as a ratio) to F08's unchanged code. A bid's limit is never above what the pool pays for that
quantity at that price.
"""
from __future__ import annotations

from gapguard.replay import depth as DP
from gapguard.replay.depth import Curve

SCALE = 10**10   # 18 → 8 decimals


def pool8(curve: Curve, p_resume: int) -> DP.Pool:
    return DP.make_pool(curve, p_resume, "usd")


def demand_bids(curve: Curve, p_resume: int, floor_: int, delta: int, min_tick: int, supply18: int):
    return DP.build_bids(pool8(curve, p_resume), floor_, delta, min_tick, supply18 / SCALE, 1.0)
