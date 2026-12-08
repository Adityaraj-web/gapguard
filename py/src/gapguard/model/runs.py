"""F03 run history: results/f03/runs.jsonl, append-only (F04 plan, amendment A3).

`gg model eval` appends one line per distinct outcome (manifest sha, use_signal and widen_w per checkpoint, fallback w).
A rerun with the same content on another commit appends nothing, so reruns stay byte-identical.
`gg model report` renders every line as the "Earlier runs" table.
"""
from __future__ import annotations

import json
from pathlib import Path

from gapguard import paths

K = ("freeze", "mid", "late", "resume")
RUNS = paths.RESULTS / "runs.jsonl"


def entry(manifest_sha256: str, git_commit: str, dec: dict) -> dict:
    cp = dec["checkpoints"]
    return {"manifest_sha256": manifest_sha256, "git_commit": git_commit,
            "use_signal": {k: bool(cp[k]["use_signal"]) for k in K},
            "widen_w": {k: float(cp[k]["widen_w"]) for k in K},
            "fallback_w": float(dec["fallback"]["widen_w"])}


def content(e: dict) -> dict:
    """What decides whether a run is new: everything except the commit stamp."""
    return {k: v for k, v in e.items() if k != "git_commit"}


def _line(e: dict) -> str:
    return json.dumps(e, sort_keys=True) + "\n"


def load(p: Path = RUNS) -> list[dict]:
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def append_if_changed(p: Path, e: dict) -> bool:
    rs = load(p)
    if rs and content(rs[-1]) == content(e):
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a") as f:
        f.write(_line(e))
    return True


def table(rs: list[dict], current_sha: str) -> list[str]:
    L = ["| Manifest | Commit | use_signal (freeze/mid/late/resume) | w freeze | w mid | w late | w resume | fallback w | |",
         "|---|---|---|---|---|---|---|---|---|"]
    for i, e in enumerate(rs):
        us = "/".join("yes" if e["use_signal"][k] else "no" for k in K)
        cur = "current" if i == len(rs) - 1 and e["manifest_sha256"] == current_sha else ""
        L.append(f"| `{e['manifest_sha256'][:8]}` | `{e['git_commit']}` | {us} | "
                 + " | ".join(f"{e['widen_w'][k]:.4f}" for k in K) + f" | {e['fallback_w']:.4f} | {cur} |")
    return L
