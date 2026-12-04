"""Diag: yfinance (and Stooq fallback). Confirms split adjustment of Open/Close with auto_adjust=False."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

import yfinance as yf  # noqa: E402

from spike import http  # noqa: E402

_diag.start("diag_prices")
print("yfinance", yf.__version__)
for t in ["NVDA", "AAPL"]:
    df = yf.download(t, start="2024-06-03", end="2024-06-15", auto_adjust=False, actions=False, progress=False, multi_level_index=False)
    print(t, "columns", list(df.columns), "rows", len(df))
    if t == "NVDA":
        print("  NVDA Close 2024-06-07:", float(df.loc["2024-06-07", "Close"]), " Open 2024-06-10:", float(df.loc["2024-06-10", "Open"]))
        g = (df["Open"].shift(-1) / df["Close"] - 1).abs().max()
        print("  max |day-to-day open/close g| over span:", round(float(g), 4))
try:
    txt = http.client().get_text("https://stooq.com/q/d/l/", params={"s": "nvda.us", "i": "d"}, cache=False)
    rows = txt.strip().splitlines()
    print("stooq nvda.us: lines", len(rows), "first", rows[:2], "last", rows[-1:])
except Exception as e:
    print("stooq error:", repr(e)[:300])
