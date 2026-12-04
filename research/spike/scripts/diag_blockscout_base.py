"""Diag: Blockscout Base logs endpoint for the spoke (one page)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config, http  # noqa: E402

_diag.start("diag_blockscout_base")
SPOKE = json.loads((config.RAW / "aave" / "spokes.json").read_text())[0]["address"]
j = http.client().get_json(f"{config.BLOCKSCOUT_BASE}/addresses/{SPOKE}/logs", cache=False)
items = j.get("items", [])
bl = [i["block_number"] for i in items]
print(f"items={len(items)} next_page_params={j.get('next_page_params')} newest={max(bl) if bl else None} oldest={min(bl) if bl else None}")
