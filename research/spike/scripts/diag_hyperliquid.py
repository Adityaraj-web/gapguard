"""Diag: Hyperliquid HIP-3. Dex list, coin names, candle shapes and coverage, l2Book."""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config, http  # noqa: E402

_diag.start("diag_hyperliquid")
c = http.client()
iso = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()
dexs = c.post_json(config.HL_API, {"type": "perpDexs"}, cache=False)
names = [d["name"] for d in dexs if d]
print("perpDexs:", names)
found = {}
for dex in names:
    meta = c.post_json(config.HL_API, {"type": "meta", "dex": dex}, cache=False)
    coins = [u["name"] for u in meta["universe"]]
    hits = {t: n for t in config.TICKERS for n in coins if n.split(":")[-1] == t}
    if hits:
        print(f"  dex {dex}: {len(coins)} coins; ticker hits {hits}")
        for t, n in hits.items():
            found.setdefault(t, []).append(n)
print("ticker -> coins:", found)
coin = found.get("NVDA", ["xyz:NVDA"])[0]
now = int(time.time() * 1000)
for iv, start in [("1h", now - 210 * 86400_000), ("4h", 0), ("1m", now - 5 * 86400_000), ("5m", now - 20 * 86400_000)]:
    cs = c.post_json(config.HL_API, {"type": "candleSnapshot", "req": {"coin": coin, "interval": iv, "startTime": start, "endTime": now}}, cache=False)
    if not cs:
        print(f"{coin} {iv}: empty"); continue
    print(f"{coin} {iv}: n={len(cs)} first t={iso(cs[0]['t'])} last t={iso(cs[-1]['t'])} keys={list(cs[0])} T-t={cs[0]['T'] - cs[0]['t']} ms; sample={cs[-2]}")
b = c.post_json(config.HL_API, {"type": "l2Book", "coin": coin}, cache=False)
print(f"l2Book {coin}: levels bids={len(b['levels'][0])} asks={len(b['levels'][1])} time={b.get('time')}")
