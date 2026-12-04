"""Print fields of named schema types (helper for diag reading)."""
import json, sys
from spike import config
d = json.load(open(config.RAW / "aave" / "schema.json"))
types = {t["name"]: t for t in d["data"]["__schema"]["types"]}
def tref(t):
    if t["kind"] == "NON_NULL": return tref(t["ofType"]) + "!"
    if t["kind"] == "LIST": return "[" + tref(t["ofType"]) + "]"
    return t["name"]
for n in sys.argv[1:]:
    t = types.get(n)
    if not t: print(n, "MISSING"); continue
    if t["kind"] in ("UNION",): print(f"{n} = union {[p['name'] for p in t['possibleTypes']]}"); continue
    if t["kind"] == "ENUM": print(f"{n} = enum {[e['name'] for e in t['enumValues']]}"); continue
    fs = t.get("fields") or t.get("inputFields") or []
    print(f"{n} ({t['kind']}): " + ", ".join(f"{f['name']}:{tref(f['type'])}" for f in fs))
