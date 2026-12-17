"""F09 demo model (offline): scenarios, the book, 18-decimal pool bids, the predictor, the E3 selection rule."""
from __future__ import annotations

import pytest

from gapguard.demo import bids as DB
from gapguard.demo import book as BK
from gapguard.demo import predict as PR
from gapguard.demo import scenario as SC
from gapguard.demo import select as SL
from gapguard.replay import aavemath as AM
from gapguard.replay import cross as X
from gapguard.replay import depth as DP

ANCHOR = {"TSLA": 41_000_000_000, "AMZN": 25_000_000_000}
# a concave curve in USD notional (F08 shape): 0.2 % slippage at $1k, 1 % at $250k
CURVE = {"sizes_usd": [1_000, 10_000, 100_000, 250_000], "out_usdc": [998.0, 9_970.0, 99_200.0, 247_500.0],
         "ref_price": None}


def scen(g_tsla: float, g_amzn: float, sid: str = "test") -> dict:
    return SC.make(sid=sid, closure_id="2099-01-02_2099-01-05", kind="historical-gap", anchors=ANCHOR,
                   moves={"TSLA": g_tsla, "AMZN": g_amzn}, curves={"TSLA": CURVE, "AMZN": CURVE},
                   sources={"note": "test fixture"})


WALLETS = {r: "0x" + f"{i + 1:02x}" * 20 for i, r in enumerate(BK.ROLES)}


# ---------------------------------------------------------------- scenario
def test_label_everywhere_and_validation():
    s = scen(-0.05, -0.03)
    assert s["label"] == SC.LABEL == "historical replay on testnet time; testnet values are not mainnet evidence"
    SC.validate(s)
    bad = dict(s)
    bad.pop("label")
    with pytest.raises(ValueError):
        SC.validate(bad)


def test_resume_price_is_f08_rounding():
    s = scen(-0.1, 0.0)
    assert s["tickers"]["TSLA"]["resume"] == int(round(ANCHOR["TSLA"] * (1 - 0.1)))
    assert s["tickers"]["AMZN"]["resume"] == ANCHOR["AMZN"]


# ---------------------------------------------------------------- book
def test_book_totals_fit_one_faucet_claim():
    tot = BK.token_totals()
    assert tot == {"TSLA": 35 * 10**17, "AMZN": 30 * 10**17}
    assert all(v <= BK.FAUCET_PER_CLAIM for v in tot.values())
    assert len({p.role for p in BK.POSITIONS}) == 6


def test_seed_debts_hit_their_target_hf():
    mk = PR.market()
    for p in BK.POSITIONS:
        debt = BK.debt_for(p, ANCHOR[p.asset], mk)
        hf = PR.hf_of(p.asset, p.amount, debt, ANCHOR[p.asset], mk)
        assert hf >= p.hf_pct * 10**16                       # never below the target
        assert hf < (p.hf_pct * 10**16) * (1 + 1e-6)         # and within rounding of it
        assert hf == AM.market_account_data([PR.coll(p.asset, p.amount, ANCHOR[p.asset], mk)], debt, 10**8, 6
                                            ).health_factor


# ---------------------------------------------------------------- bids
def test_18_decimal_pool_bids_equal_f08_8_decimal_bids():
    c = SC.curve_of(CURVE)
    p_r = 37_000_000_000
    fl, delta = X.floor_price(38_000_000_000, 10550), X.tick_size(41_000_000_000)
    res = X.reserve_price(fl, p_r, 10550)
    mt = X.min_tick(fl, delta, res)
    q8 = 250_000_000                                         # 2.5 tokens, 8 decimals
    b8, s8 = DP.build_bids(DP.make_pool(c, p_r), fl, delta, mt, q8)
    b18, s18 = DB.demand_bids(c, p_r, fl, delta, mt, q8 * 10**10)
    assert b18 == b8 and s18.n_bids == s8.n_bids


def test_bids_never_above_what_the_pool_pays():
    c = SC.curve_of(CURVE)
    p_r = 36_000_000_000
    fl, delta = X.floor_price(30_000_000_000, 10550), X.tick_size(41_000_000_000)
    supply = 2 * 10**18
    bids, _ = DB.demand_bids(c, p_r, fl, delta, 0, supply)
    pool = DB.pool8(c, p_r)
    assert bids
    for t, b in bids.items():
        p = X.tick_price(fl, delta, t)
        assert p <= p_r                                      # never above the reopened price
        q8_at_p = b * 10**20 // p / DB.SCALE                 # what this budget buys at its own limit (8 dec units)
        assert DP.sup_notional(pool, p) >= pool.notional(q8_at_p) * (1 - 1e-9)


# ---------------------------------------------------------------- predictor
def test_clearing_scenario_matches_f08_pieces():
    s = scen(-0.08, -0.06)
    pr = PR.predict(s, WALLETS)
    cx = pr["crosses"]["TSLA"]
    assert cx["mode"] in X.FILLING and cx["sold"] == cx["supply"] > 0
    mk = PR.market()
    p_r = s["tickers"]["TSLA"]["resume"]
    # lots are the Aave-mirror liquidation at P_r, in the keeper's address order
    whos = [lot["who"] for lot in cx["lots"]]
    assert whos == sorted(whos, key=str.lower)
    seed = {x["who"]: x for x in pr["seed"]}
    for lot in cx["lots"]:
        a, _ = AM.market_liquidation([PR.coll("TSLA", seed[lot["who"]]["amount"], p_r, mk)], 0, seed[lot["who"]]["debt"],
                                     10**8, 6, AM.UINT_MAX, mk.cfg)
        assert (lot["repay"], lot["seized"], lot["protocolFee"]) == (a.repay, a.seized, a.protocol_fee)
    # conservation
    assert sum(lot["proceeds"] for lot in cx["lots"]) == cx["raised"]
    assert sum(lot["sold"] for lot in cx["lots"]) == cx["sold"]
    assert sum(b["spent"] for b in cx["bids"]) - cx["raised"] == cx["usdcDust"] >= 0
    assert all(lot["surplus"] == lot["proceeds"] - lot["paid"] for lot in cx["lots"])
    assert pr["summary"]["surplus_total"] > 0
    assert pr["badDebt"] == 0


def test_floor_blocked_scenario():
    s = scen(-0.14, -0.10)
    pr = PR.predict(s, WALLETS)
    for t in ("TSLA", "AMZN"):
        cx = pr["crosses"][t]
        assert cx["supply"] > 0 and cx["floorBlocked"]
        assert cx["mode"] == X.NO_DEMAND and cx["sold"] == 0 and not cx["bids"]
        assert all(lot["returned"] == lot["seized"] for lot in cx["lots"])
        assert cx["floorMarginBps"] < 0
    assert pr["fallback"], "positions still under HF 1 go to the normal path after crossEndsAt"
    assert pr["badDebt"] == 0
    assert all(f["hfAfter"] >= 10**18 for f in pr["final"].values() if f["debt"])


def test_nothing_liquidatable():
    pr = PR.predict(scen(0.02, 0.01), WALLETS)
    assert all(not cx["lots"] for cx in pr["crosses"].values())
    assert not pr["fallback"]


def test_risk_mode_over_borrow_is_blocked_but_allowed_at_frozen_price():
    pr = PR.predict(scen(-0.05, -0.03), WALLETS)
    rm = pr["riskMode"]
    assert rm["capacityAtBand"] < rm["borrow"] <= rm["capacityAtAnchor"]
    assert rm["riskHf"] < 10**18 <= rm["hfAtAnchor"]
    assert rm["borrowPrice"] == pr["bands"]["TSLA"]["freeze"]["lo"]


def test_frozen_bid_sits_on_the_floor_tick():
    pr = PR.predict(scen(-0.05, -0.03), WALLETS)
    fb = pr["frozenBid"]
    assert fb["price"] == pr["crosses"]["TSLA"]["floor"] and fb["budget"] == 10 * 10**6


# ---------------------------------------------------------------- selection (E3)
def test_selection_rule():
    gaps = {
        "2001-01-05_2001-01-08": {"TSLA": -0.08, "AMZN": -0.06},   # both clear
        "2002-01-04_2002-01-07": {"TSLA": -0.08, "AMZN": 0.01},    # one asset clears
        "2003-01-03_2003-01-06": {"TSLA": -0.20, "AMZN": -0.20},   # floor-blocked: disqualified
        "2004-01-02_2004-01-05": {"TSLA": 0.01, "AMZN": 0.0},      # nothing: disqualified
        "2005-01-07_2005-01-10": {"TSLA": -0.08, "AMZN": -0.06},   # same as 2001, later date wins the tie
        "2020-03-13_2020-03-16": {"TSLA": -0.08, "AMZN": -0.06},   # excluded by name
    }
    rows, best = SL.rank(gaps, ANCHOR, {"TSLA": CURVE, "AMZN": CURVE}, WALLETS)
    assert best == "2005-01-07_2005-01-10"
    by = {r["closure_id"]: r for r in rows}
    assert "2020-03-13_2020-03-16" not in by
    assert not by["2003-01-03_2003-01-06"]["qualifies"] and not by["2004-01-02_2004-01-05"]["qualifies"]
    assert by["2002-01-04_2002-01-07"]["qualifies"] and by["2002-01-04_2002-01-07"]["assets_filled"] == 1
    assert [r["closure_id"] for r in rows if r["qualifies"]][:2] == ["2005-01-07_2005-01-10", "2001-01-05_2001-01-08"]


# ---------------------------------------------------------------- committed files (E5, F1, F5)
def test_committed_scenarios_are_labelled_and_sourced():
    ids = SC.ids()
    assert "2020-03-13" in ids and "2026-11-20" in ids and len(ids) == 3
    for sid in ids:
        s = SC.load(sid)
        assert s["sources"]["manifest_sha256"].startswith("1dc48c30")
    sel = [SC.load(i) for i in ids if "selection" in SC.load(i)]
    assert len(sel) == 1 and any("not as evidence" in n for n in sel[0]["notes"])
    assert SC.load("2026-11-20")["kind"] == "real-reopen"


SECRET_PATTERNS = (r"(?i)private[_-]?key\s*[:=]", r"(?i)mnemonic", r"(?i)password\s*[:=]", r"(?i)api[_-]?key\s*[:=]",
                   r"https?://[^\s\"']*\?[^\s\"']*key=", r"(?i)BEGIN [A-Z ]*PRIVATE KEY")
HEX32 = r"(?<![0-9a-fA-Fx])0x[0-9a-fA-F]{64}(?![0-9a-fA-F])"
# 32-byte hex is allowed only as a value of these keys (code hashes, tx hashes, event topics), never bare
HASH_KEYS = r'"(?:codehash|initCodeHash|txHash|transactionHash|blockHash|hash|topic\d?|workflowId|commit)"\s*:\s*"$'


def committable_files() -> list:
    """Every file git could commit under the F09 roots: tracked plus untracked-not-ignored (F5)."""
    import subprocess
    from gapguard import paths
    roots = ["py/demo", "contracts/script", "deployments", "cre/gapguard-workflow/config"]
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", *roots],
                         cwd=paths.REPO, capture_output=True, text=True, check=True).stdout.split()
    return [paths.REPO / f for f in out if (paths.REPO / f).is_file()]


def scan_secrets(text: str) -> list[str]:
    import re
    hits = [pat for pat in SECRET_PATTERNS if re.search(pat, text)]
    for m in re.finditer(HEX32, text):
        before = text[max(0, m.start() - 40):m.start()].replace("\n", " ")
        if text[max(0, m.start() - 4):m.start()] == "/tx/":       # an explorer link to a transaction hash
            continue
        if not re.search(HASH_KEYS, before):
            hits.append(f"bare 32-byte hex at {m.start()}")
    return hits


def test_secret_scan_catches_keys():
    k = "0x" + "ab" * 32
    assert scan_secrets(f'PRIVATE_KEY={k}') and scan_secrets(f'{{"x": "{k}"}}') and scan_secrets("ETH_PASSWORD=hunter2")
    assert not scan_secrets(f'{{"codehash": "{k}"}}')
    assert not scan_secrets(f"[0xabab…](https://explorer.testnet.chain.robinhood.com/tx/{k})")
    assert scan_secrets(f"https://explorer.testnet.chain.robinhood.com/address/{k}")    # only /tx/ is exempt


def test_no_secrets_in_committed_demo_files():
    files = committable_files()
    assert files
    for f in files:
        assert not (hits := scan_secrets(f.read_text(errors="ignore"))), f"{f}: {hits}"
    from gapguard import paths
    demo_md = paths.REPO / "docs" / "DEMO.md"      # tx hashes are legitimate there: keyword patterns only
    if demo_md.exists():
        import re
        assert not [p for p in SECRET_PATTERNS if re.search(p, demo_md.read_text())]
