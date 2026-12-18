"""F10 Q7: offline check that no secret value from the env files reached the static site (web/out).

Reads the repo-root .env and cre/.env (if present), takes every value of 8 or more characters, and looks for it in
every file under web/out: as written, lowercased, and (for hex) without its 0x prefix. Prints only PASS or FAIL and
counts. Never prints a value or a key name, never writes a file, makes no network call.

    cd py && uv run python scripts/diag_f10_env_leak.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENV_FILES = [REPO / ".env", REPO / "cre" / ".env"]
OUT = REPO / "web" / "out"
MIN_LEN = 8


def values(path: Path) -> list[str]:
    out = []
    if not path.is_file():
        return out
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        v = line.split("=", 1)[1].strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if len(v) >= MIN_LEN:
            out.append(v)
    return out


def needles(v: str) -> set[str]:
    n = {v, v.lower()}
    if v.lower().startswith("0x") and len(v) > MIN_LEN + 2:
        n.add(v[2:].lower())
    return n


def main() -> int:
    if not OUT.is_dir():
        print("FAIL: web/out not found (run npm run build in web/ first)")
        return 2
    files = [p for p in OUT.rglob("*") if p.is_file()]
    vals = [v for f in ENV_FILES for v in values(f)]
    env_found = sum(1 for f in ENV_FILES if f.is_file())
    hits = 0
    for p in files:
        text = p.read_bytes().decode("utf-8", errors="replace")
        low = text.lower()
        for v in vals:
            if any(n in text or n in low for n in needles(v)):
                hits += 1
    status = "PASS" if hits == 0 else "FAIL"
    print(f"{status}: env files read {env_found}, values checked {len(vals)}, files scanned {len(files)}, matches {hits}")
    return 0 if hits == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
