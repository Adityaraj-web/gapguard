"""Model ↔ chain (E4): exact, field by field. Any difference stops the run."""
from __future__ import annotations

MISSING = "<missing>"


def diff(pred, obs, path: str = "") -> list[dict]:
    out: list[dict] = []
    if isinstance(pred, dict):
        if not isinstance(obs, dict):
            return [{"path": path, "predicted": "<object>", "observed": obs}]
        for k, v in pred.items():
            p = f"{path}.{k}" if path else str(k)
            out += diff(v, obs[k], p) if k in obs else [{"path": p, "predicted": v, "observed": MISSING}]
        return out
    if isinstance(pred, list):
        if not isinstance(obs, list) or len(obs) != len(pred):
            return [{"path": path, "predicted": f"<list of {len(pred)}>",
                     "observed": f"<list of {len(obs)}>" if isinstance(obs, list) else obs}]
        for i, (a, b) in enumerate(zip(pred, obs)):
            out += diff(a, b, f"{path}[{i}]")
        return out
    if type(pred) is not type(obs) or pred != obs:
        if isinstance(pred, str) and isinstance(obs, str) and pred.lower() == obs.lower() and pred.startswith("0x"):
            return []
        return [{"path": path, "predicted": pred, "observed": obs}]
    return []
