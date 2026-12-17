"""The demo book (F09 plan §3, E6): wallets and their roles, six single-collateral positions with HFs 1.03–1.60,
the test borrower. Amounts are fixed token amounts (18 decimals) that fit one faucet claim (5 TSLA, 5 AMZN, F01 S7);
debts are computed per scenario from its anchor so each position starts at its target HF."""
from __future__ import annotations

from dataclasses import dataclass

from gapguard.replay import aavemath as AM

E18 = 10**18
FAUCET_PER_CLAIM = 5 * E18          # F01 S7: 5 tokens per claim per token (CONTEXT)
LENDER_SUPPLY = 100_000 * 10**6     # MockUSDC units
ROLES = ("deployer", "lender", "b1", "b2", "b3", "b4", "b5", "b6", "tb", "bid1", "bid2", "cre")
ROLE_TEXT = {
    "deployer": "deploys and owns every contract; ReplayFeed pusher; holds the faucet tokens; funds the other wallets "
                "with ETH and tokens; fee recipient (market fees, cross dust); MockUSDC minter",
    "lender": "supplies 100,000 MockUSDC",
    "b1": "borrower, one position", "b2": "borrower, one position", "b3": "borrower, one position",
    "b4": "borrower, one position", "b5": "borrower, one position", "b6": "borrower, one position",
    "tb": "test borrower: 0.5 TSLA, no debt; the risk-mode over-borrow attempt",
    "bid1": "FROZEN bid placed and withdrawn; TSLA demand bids; claims",
    "bid2": "AMZN demand bids; claims; fallback liquidator after crossEndsAt (Q16)",
    "cre": "CRE writer: raw key only in cre/.env; sends the forwarder transactions (bands, enlist, clear)",
}
BORROWERS = ("b1", "b2", "b3", "b4", "b5", "b6", "tb")
HOLDERS = ("bid1", "bid2")          # may hold bought or seized stock tokens after a scenario


@dataclass(frozen=True)
class Position:
    role: str
    asset: str
    amount: int        # 18 decimals
    hf_pct: int        # target HF × 100 at the scenario anchor


POSITIONS = (
    Position("b1", "TSLA", 15 * 10**17, 103),
    Position("b2", "TSLA", 10 * 10**17, 110),
    Position("b3", "TSLA", 5 * 10**17, 135),
    Position("b4", "AMZN", 15 * 10**17, 105),
    Position("b5", "AMZN", 10 * 10**17, 120),
    Position("b6", "AMZN", 5 * 10**17, 160),
)
TEST_BORROWER = Position("tb", "TSLA", 5 * 10**17, 0)


def token_totals() -> dict[str, int]:
    out = {"TSLA": 0, "AMZN": 0}
    for p in (*POSITIONS, TEST_BORROWER):
        out[p.asset] += p.amount
    return out


def debt_for(p: Position, price: int, mk) -> int:
    """The largest debt (USDC units) whose HF at `price` is >= hf_pct / 100 (exact, by bisection on the F05 port)."""
    from gapguard.demo.predict import coll
    c = [coll(p.asset, p.amount, price, mk)]
    target = p.hf_pct * 10**16
    lo, hi = 0, p.amount * price // 10**20 + 1        # collateral value in USDC units bounds the debt
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if AM.market_account_data(c, mid, 10**8, 6).health_factor >= target:
            lo = mid
        else:
            hi = mid
    return lo


def seed_plan(scenario: dict, wallets: dict[str, str], mk) -> dict:
    """The JSON Seed.s.sol reads (integers as strings)."""
    pos = []
    for p in POSITIONS:
        a = scenario["tickers"][p.asset]["anchor"]
        pos.append({"who": wallets[p.role], "role": p.role, "asset": p.asset, "amount": str(p.amount),
                    "debt": str(debt_for(p, a, mk)), "targetHf": p.hf_pct / 100})
    return {"lender": wallets["lender"], "supply": str(LENDER_SUPPLY), "positions": pos,
            "testBorrower": {"who": wallets["tb"], "asset": TEST_BORROWER.asset, "amount": str(TEST_BORROWER.amount)}}


def keystores() -> dict[str, str]:
    """Foundry keystore per role. The deployer is the existing dev wallet, imported as gapguard-dev (spec §3); the
    CRE wallet has no keystore (its key lives only in cre/.env)."""
    return {r: ("gapguard-dev" if r == "deployer" else f"gapguard-{r}") for r in ROLES if r != "cre"}
