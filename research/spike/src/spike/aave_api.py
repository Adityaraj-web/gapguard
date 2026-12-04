"""Aave V4 GraphQL client. Operations written against the introspected schema (see diag_aave_api)."""
from __future__ import annotations

import json
from pathlib import Path

from spike import config, http
from spike.pagination import paginate

RAW = config.RAW / "aave"


class GraphQLError(RuntimeError):
    pass


def gql(query: str, variables: dict | None = None, cache: bool = False) -> dict:
    r = http.client().post_json(config.AAVE_API, {"query": query, "variables": variables or {}}, cache=cache)
    if r.get("errors"):
        raise GraphQLError(json.dumps(r["errors"])[:800])
    return r["data"]


AMT = "amount { value } exchange { value }"

SPOKES = """query($c:[ChainId!]){ spokes(request:{query:{chainIds:$c}}){ id name address
  liquidationConfig { targetHealthFactor healthFactorForMaxBonus liquidationBonusFactor { value } }
  summary { totalBorrowed { value } totalSupplied { value } } connectedHubs { hub { id name address } } } }"""

RESERVES = """query($s:SpokeInput){ reserves(request:{query:{spoke:$s}, filter: ALL, orderBy:{assetName: ASC}}){
  id onChainId asset { underlying { address info { symbol decimals } } hub { name address } }
  settings { collateralFactor { value onChainValue } maxLiquidationBonus { value onChainValue } liquidationFee { value onChainValue }
    latestDynamicConfigKey collateral borrowable supplyCap { amount { value } } borrowCap { amount { value } } }
  summary { supplied { %s } borrowed { %s } }
  oracle { address kind description price { value } lastUpdatedAt feeds { address description heartbeatSeconds } } } }""" % (AMT, AMT)

_ACT_COMMON = "id user timestamp txHash"
ACTIVITIES = """query($s:SpokeInput!, $t:[ActivityType!]!, $c:Cursor){ activities(request:{query:{spoke:$s}, types:$t, pageSize: FIFTY, cursor:$c}){
 items { __typename
  ... on SupplyActivity { %(c)s reserve { id } supplied { %(a)s } }
  ... on BorrowActivity { %(c)s reserve { id } borrowed { %(a)s } }
  ... on RepayActivity { %(c)s reserve { id } repaid { %(a)s } }
  ... on WithdrawActivity { %(c)s reserve { id } withdrawn { %(a)s } }
  ... on LiquidatedActivity { %(c)s collateralReserve { id } debtReserve { id } collateral { %(a)s } debt { %(a)s } liquidationFee { %(a)s } liquidationHealthFactor }
  ... on UsingAsCollateralActivity { %(c)s reserve { id } enabledAsCollateral }
  ... on UpdatedDynamicConfigActivity { %(c)s reserve { id }
       collateralFactor { before { value } after { value } } maxLiquidationBonus { before { value } after { value } } liquidationFee { before { value } after { value } } }
  ... on UpdatedRiskPremiumActivity { %(c)s }
  ... on TokenSwapActivity { id timestamp } ... on SupplySwapActivity { id timestamp } ... on BorrowSwapActivity { id timestamp }
  ... on RepayWithSupplyActivity { id timestamp } ... on WithdrawSwapActivity { id timestamp } ... on LeverageActivity { id timestamp }
 } pageInfo { next prev } } }""" % {"c": _ACT_COMMON, "a": AMT}

HOLDERS = """query($r:ReserveRequestQuery!, $f:ReserveHoldersFilter!, $c:Cursor){ reserveHolders(request:{reserve:$r, filter:$f, orderBy:{amount: DESC}, pageSize: FIFTY, cursor:$c}){
 items { address amount { %s } } pageInfo { next prev } } }""" % AMT

USER_POSITIONS = """query($u:EvmAddress!){ userPositions(request:{user:$u, filter:{chainIds:[8453]}, orderBy:{created: ASC}}){
 id spoke { address } healthFactor { current } totalCollateral { current { value } } totalDebt { current { value } }
 averageCollateralFactor { value } } }"""
USER_SUPPLIES = """query($u:EvmAddress!, $s:SpokeId!){ userSupplies(request:{query:{userSpoke:{user:$u, spoke:$s}}, orderBy:{amount: DESC}, includeZeroBalances:false}){
 reserve { onChainId } balance { %s } isCollateral } }""" % AMT
USER_BORROWS = """query($u:EvmAddress!, $s:SpokeId!){ userBorrows(request:{query:{userSpoke:{user:$u, spoke:$s}}, orderBy:{amount: DESC}, includeZeroBalances:false}){
 reserve { onChainId } debt { %s } } }""" % AMT


def activity_types() -> list[str]:
    schema = json.loads((RAW / "schema.json").read_text())
    t = next(x for x in schema["data"]["__schema"]["types"] if x["name"] == "ActivityType")
    return [e["name"] for e in t["enumValues"]]


def spokes(chain_id: int = 8453) -> list[dict]:
    p = RAW / "spokes.json"
    if http.client().offline:
        return json.loads(p.read_text())
    s = gql(SPOKES, {"c": [chain_id]})["spokes"]
    RAW.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s, indent=1))
    return s


def reserves(spoke_addr: str, chain_id: int = 8453) -> list[dict]:
    p = RAW / f"reserves_{spoke_addr.lower()}.json"
    if http.client().offline:
        return json.loads(p.read_text())
    r = gql(RESERVES, {"s": {"address": spoke_addr, "chainId": chain_id}})["reserves"]
    p.write_text(json.dumps(r, indent=1))
    return r


def activities(spoke_addr: str, chain_id: int = 8453, refresh: bool = True) -> list[dict]:
    """All activities of a spoke (newest first from the API). Stored in one file; a refresh pages from the
    newest until it reaches an already-stored id. Raw pages saved under activities/<spoke>/."""
    store = RAW / f"activities_{spoke_addr.lower()}.json"
    pages_dir = RAW / "activities" / spoke_addr.lower()
    pages_dir.mkdir(parents=True, exist_ok=True)
    have = json.loads(store.read_text()) if store.exists() else []
    if http.client().offline or (have and not refresh):
        return have
    known = {a["id"] for a in have}
    types = activity_types()
    new: list[dict] = []
    page_no = [len(list(pages_dir.glob("page_*.json")))]

    def fetch(cursor):
        d = gql(ACTIVITIES, {"s": {"address": spoke_addr, "chainId": chain_id}, "t": types, "c": cursor})["activities"]
        (pages_dir / f"page_{page_no[0]:05d}.json").write_text(json.dumps(d))
        page_no[0] += 1
        items = d["items"]
        fresh = [i for i in items if i.get("id") not in known]
        if known and len(fresh) < len(items):
            return fresh, None          # reached stored history
        return fresh, d["pageInfo"]["next"]

    for it in paginate(fetch):
        new.append(it)
    allv = new + have
    store.write_text(json.dumps(allv))
    return allv


def holders(reserve_id: str, filt: str) -> list[dict]:
    key = f"{reserve_id[-12:]}_{filt}"
    p = RAW / "holders" / f"{key}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if http.client().offline:
        return json.loads(p.read_text())

    def fetch(cursor):
        d = gql(HOLDERS, {"r": {"reserveId": reserve_id}, "f": filt, "c": cursor})["reserveHolders"]
        return d["items"], d["pageInfo"]["next"]
    items = list(paginate(fetch))
    p.write_text(json.dumps(items))
    return items


def user_view(user: str, spoke_id: str, spoke_addr: str, cache_dir: Path) -> dict:
    """userPositions (filtered to spoke) + userSupplies + userBorrows; cached per user (raw, gitignored)."""
    from spike.census import position_key
    p = cache_dir / f"{position_key(spoke_addr, user)}.json"
    if p.exists():
        return json.loads(p.read_text())
    pos = [x for x in gql(USER_POSITIONS, {"u": user})["userPositions"] if x["spoke"]["address"].lower() == spoke_addr.lower()]
    sup = gql(USER_SUPPLIES, {"u": user, "s": spoke_id})["userSupplies"]
    bor = gql(USER_BORROWS, {"u": user, "s": spoke_id})["userBorrows"]
    v = {"user": user, "positions": pos, "supplies": sup, "borrows": bor}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(v))
    return v
