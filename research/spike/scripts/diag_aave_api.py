"""Diag: Aave V4 GraphQL API. Introspect the schema, then print the shapes we rely on."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config, http  # noqa: E402

_diag.start("diag_aave_api")
INTROSPECTION = """query IntrospectionQuery { __schema { queryType { name } types { kind name
 fields(includeDeprecated: true) { name args { name type { ...TypeRef } } type { ...TypeRef } }
 inputFields { name type { ...TypeRef } } enumValues(includeDeprecated: true) { name } possibleTypes { name } } } }
fragment TypeRef on __Type { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name } } } } }"""

c = http.client()
res = c.post_json(config.AAVE_API, {"query": INTROSPECTION})
out = config.RAW / "aave"
out.mkdir(parents=True, exist_ok=True)
(out / "schema.json").write_text(json.dumps(res))
types = {t["name"]: t for t in res["data"]["__schema"]["types"]}


def tref(t):
    if t is None:
        return "?"
    if t["kind"] == "NON_NULL":
        return tref(t["ofType"]) + "!"
    if t["kind"] == "LIST":
        return "[" + tref(t["ofType"]) + "]"
    return t["name"]


def base(t):
    while t.get("ofType"):
        t = t["ofType"]
    return t["name"]


lines = []
q = types[res["data"]["__schema"]["queryType"]["name"]]
lines.append(f"Query has {len(q['fields'])} fields")
for f in q["fields"]:
    lines.append(f"  {f['name']}({', '.join(a['name'] + ': ' + tref(a['type']) for a in f['args'])}) -> {tref(f['type'])}")


def expand(name, depth=0, seen=None):
    seen = seen or set()
    t = types.get(name)
    if not t or name in seen or depth > 3:
        return
    seen.add(name)
    pad = "    " * (depth + 1)
    if t["kind"] == "INPUT_OBJECT":
        for fld in t["inputFields"]:
            lines.append(f"{pad}{fld['name']}: {tref(fld['type'])}")
            expand(base(fld["type"]), depth + 1, seen)
    elif t["kind"] == "ENUM":
        lines.append(f"{pad}enum: {[e['name'] for e in t['enumValues']]}")
    elif t["kind"] in ("OBJECT", "INTERFACE") and depth < 2:
        for fld in t["fields"]:
            lines.append(f"{pad}{fld['name']}: {tref(fld['type'])}")
    elif t["kind"] == "UNION":
        lines.append(f"{pad}union: {[p['name'] for p in t['possibleTypes']]}")


WANT = ["chains", "hubs", "spokes", "reserves", "reserveHolders", "activities", "userPositions",
        "userSupplies", "userBorrows", "reserve", "hub", "spoke"]
for f in q["fields"]:
    if f["name"] in WANT:
        lines.append(f"\n== {f['name']} -> {tref(f['type'])}")
        for a in f["args"]:
            lines.append(f"  arg {a['name']}: {tref(a['type'])}")
            expand(base(a["type"]), 1)
        rt = base(f["type"])
        lines.append(f"  returns {rt}:")
        expand(rt, 1)
(out / "schema_summary.txt").write_text("\n".join(lines))
print("\n".join(lines))

# ---------- live calls ----------
print("\n\n######## LIVE ########")


def gql(query, variables=None):
    r = c.post_json(config.AAVE_API, {"query": query, "variables": variables or {}}, cache=False)
    if r.get("errors"):
        print("GRAPHQL ERRORS:", json.dumps(r["errors"])[:800])
    return r.get("data")


AMT = "amount { value } exchange { value symbol }"
d = gql("""query($c:[ChainId!]){ spokes(request:{query:{chainIds:$c}}){ id name address
  liquidationConfig { targetHealthFactor healthFactorForMaxBonus liquidationBonusFactor { value } }
  summary { totalBorrowed { value } totalSupplied { value } }
  connectedHubs { hub { id name address } } } }""", {"c": [8453]})
spokes = d["spokes"]
print(f"spokes on 8453: {len(spokes)}")
for s in spokes:
    print(f"  {s['id']} {s['name']!r} {s['address']} hubs={[h['hub']['name'] + ':' + h['hub']['address'] for h in s['connectedHubs']]}"
          f" supplied=${float(s['summary']['totalSupplied']['value']):,.0f} borrowed=${float(s['summary']['totalBorrowed']['value']):,.0f} liq={s['liquidationConfig']}")
(out / "spokes.json").write_text(json.dumps(spokes, indent=1))

RES = """query($s:SpokeInput){ reserves(request:{query:{spoke:$s}, filter: ALL, orderBy:{assetName: ASC}}){
  id onChainId canBorrow canUseAsCollateral
  asset { underlying { address info { symbol decimals } } hub { name address } }
  settings { collateralFactor { value onChainValue decimals } maxLiquidationBonus { value onChainValue decimals }
    liquidationFee { value onChainValue decimals } latestDynamicConfigKey collateral borrowable
    supplyCap { amount { value } } borrowCap { amount { value } } }
  summary { supplied { %s } borrowed { %s } }
  oracle { address kind description price { value } lastUpdatedAt provider { __typename } feeds { address description lastUpdatedAt answer { value } heartbeatSeconds } }
  status { frozen paused active } } }""" % (AMT, AMT)
for s in spokes:
    d = gql(RES, {"s": {"address": s["address"], "chainId": 8453}})
    rs = d["reserves"] if d else []
    (out / f"reserves_{s['address'].lower()}.json").write_text(json.dumps(rs, indent=1))
    print(f"\nreserves of {s['name']} ({len(rs)}):")
    for r in rs:
        st = r["settings"]
        o = r["oracle"] or {}
        print(f"  id={r['id']} onChain={r['onChainId']} {r['asset']['underlying']['info']['symbol']:8s} {r['asset']['underlying']['address']}"
              f" CF={st['collateralFactor']['value']} (raw {st['collateralFactor']['onChainValue']}/{st['collateralFactor']['decimals']})"
              f" maxBonus={st['maxLiquidationBonus']['value']} (raw {st['maxLiquidationBonus']['onChainValue']}) fee={st['liquidationFee']['value']}"
              f" key={st['latestDynamicConfigKey']} sup={r['summary']['supplied']['amount']['value']} bor={r['summary']['borrowed']['amount']['value']}"
              f"\n      oracle={o.get('address')} kind={o.get('kind')} desc={o.get('description')!r} price={o.get('price')} upd={o.get('lastUpdatedAt')} feeds={[(f['address'], f['description'], f['heartbeatSeconds']) for f in o.get('feeds', [])]}")

ALLTYPES = types["ActivityType"]["enumValues"]
ALLTYPES = [e["name"] for e in ALLTYPES]
spoke = spokes[0]
ACT = """query($s:SpokeInput!, $t:[ActivityType!]!, $c:Cursor){ activities(request:{query:{spoke:$s}, types:$t, pageSize: FIFTY, cursor:$c}){
 items { __typename ... on SupplyActivity { user timestamp txHash } ... on BorrowActivity { user timestamp txHash }
   ... on RepayActivity { user timestamp txHash } ... on WithdrawActivity { user timestamp txHash }
   ... on LiquidatedActivity { user timestamp txHash } ... on UsingAsCollateralActivity { user timestamp txHash }
   ... on UpdatedDynamicConfigActivity { user timestamp txHash } ... on UpdatedRiskPremiumActivity { user timestamp txHash } }
 pageInfo { next prev } } }"""
d = gql(ACT, {"s": {"address": spoke["address"], "chainId": 8453}, "t": ALLTYPES})
a = d["activities"]
ts = [i.get("timestamp") for i in a["items"] if i.get("timestamp")]
from collections import Counter
print(f"\nactivities page 1: n={len(a['items'])} types={dict(Counter(i['__typename'] for i in a['items']))}")
print(f"  first ts={ts[0] if ts else None} last ts={ts[-1] if ts else None} (order: {'desc' if ts and ts[0] > ts[-1] else 'asc'})")
print(f"  next cursor: {str(a['pageInfo']['next'])[:60]}... len={len(a['pageInfo']['next'] or '')}")
sample_user = next(i["user"] for i in a["items"] if i.get("user"))

HOLD = """query($r:ReserveRequestQuery!, $f:ReserveHoldersFilter!, $c:Cursor){ reserveHolders(request:{reserve:$r, filter:$f, orderBy:{amount: DESC}, pageSize: FIFTY, cursor:$c}){
 items { address amount { amount { value } exchange { value } } } pageInfo { next prev } } }"""
rs = json.loads((out / f"reserves_{spoke['address'].lower()}.json").read_text())
usdc = next(r for r in rs if r["asset"]["underlying"]["info"]["symbol"] == "USDC")
d = gql(HOLD, {"r": {"reserveId": usdc["id"]}, "f": "BORROWED"})
h = d["reserveHolders"]
print(f"\nreserveHolders USDC BORROWED page 1: n={len(h['items'])} top=${float(h['items'][0]['amount']['exchange']['value']):,.0f} next={'yes' if h['pageInfo']['next'] else 'no'}")

UP = """query($u:EvmAddress!){ userPositions(request:{user:$u, filter:{chainIds:[8453]}, orderBy:{created: ASC}}){
 id spoke { address } healthFactor { current } totalCollateral { current { value } } totalDebt { current { value } } averageCollateralFactor { value } } }"""
print("\nsample user positions:", json.dumps(gql(UP, {"u": sample_user}))[:600])
US = """query($u:EvmAddress!, $s:SpokeId!){ userSupplies(request:{query:{userSpoke:{user:$u, spoke:$s}}, orderBy:{amount: DESC}, includeZeroBalances:false}){
 reserve { onChainId asset { underlying { info { symbol } } } } balance { amount { value } exchange { value } } isCollateral } }"""
print("sample user supplies:", json.dumps(gql(US, {"u": sample_user, "s": spoke["id"]}))[:600])
UB = """query($u:EvmAddress!, $s:SpokeId!){ userBorrows(request:{query:{userSpoke:{user:$u, spoke:$s}}, orderBy:{amount: DESC}, includeZeroBalances:false}){
 reserve { onChainId } debt { amount { value } exchange { value } } } }"""
print("sample user borrows:", json.dumps(gql(UB, {"u": sample_user, "s": spoke["id"]}))[:600])
