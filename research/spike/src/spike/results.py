"""Small JSON result store per step (aggregates only, committed) + deviation log."""
from __future__ import annotations

import json
from datetime import date, datetime

from spike import config


def _default(o):
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, set):
        return sorted(o)
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(type(o))


def save(step: str, obj: dict):
    p = config.DATA / f"results_{step}.json"
    p.write_text(json.dumps(obj, indent=1, default=_default))


def load(step: str) -> dict | None:
    p = config.DATA / f"results_{step}.json"
    return json.loads(p.read_text()) if p.exists() else None


def deviation(step: str, text: str):
    """Append an automatically detected deviation (deduplicated)."""
    p = config.DATA / "deviations_auto.json"
    d = json.loads(p.read_text()) if p.exists() else []
    if not any(x["step"] == step and x["text"] == text for x in d):
        d.append({"step": step, "text": text})
        p.write_text(json.dumps(d, indent=1))
