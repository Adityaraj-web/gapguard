"""F10 Q7: offline check that no value from the env files reached the static site (web/out).

Reads the repo-root .env and cre/.env (if present), takes every value of 8 or more characters, and looks for it in
every file under web/out: as written, lowercased, and (for 0x hex) without its 0x prefix.

Prints, and never anything more about a value:
  - the KEY names checked per env file, and the KEY names skipped as shorter than 8 characters (names only);
  - per match: env file (root .env / cre/.env), KEY name, out/ file path, the value's length, its class
    (url / 0x+40 hex / 0x+64 hex / 64 hex / numeric / other), which form matched (as written / lowercase /
    hex without 0x) and the number of occurrences in that file;
  - matches of an ALLOWED_KEYS key as ALLOWED, with the written reason; they do not fail the check;
  - PASS or FAIL with counts.
Never prints a value or any part of it, never writes a file, makes no network call.

    cd py && uv run python scripts/diag_f10_env_leak.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENV_FILES = [(REPO / ".env", "root .env"), (REPO / "cre" / ".env", "cre/.env")]
OUT = REPO / "web" / "out"
MIN_LEN = 8

# Keys whose value is public by design and may appear in web/out. By KEY name, each with its reason (owner, F10,
# D-027). Only these names, only in the root .env; any other match still fails.
ALLOWED_KEYS = {
    ("root .env", "DEV_WALLET_ADDRESS"): (
        "the deployer's public address; it is in deployments/wallets.robinhood-testnet.json, which the site bundles "
        "for the A10 bid guard and the role labels (owner's run 2026-12-18: 0x+40 hex, one JS chunk)"
    ),
}


def entries(path: Path) -> list[tuple[str, str]]:
    """(KEY, value) pairs in file order; 'export KEY=v' and quoted values are handled."""
    out: list[tuple[str, str]] = []
    if not path.is_file():
        return out
    for line in path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if k.startswith("export "):
            k = k[len("export ") :].strip()
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        out.append((k, v))
    return out


def classify(v: str) -> str:
    if re.match(r"^(https?|wss?)://", v, re.I):
        return "url"
    if re.fullmatch(r"0x[0-9a-fA-F]{40}", v):
        return "0x+40 hex"
    if re.fullmatch(r"0x[0-9a-fA-F]{64}", v):
        return "0x+64 hex"
    if re.fullmatch(r"[0-9a-fA-F]{64}", v):
        return "64 hex"
    if re.fullmatch(r"[0-9]+(\.[0-9]+)?", v):
        return "numeric"
    return "other"


def forms(v: str) -> list[tuple[str, str]]:
    """(form name, needle); matched against the file text and its lowercase."""
    f = [("as written", v)]
    if v.lower() != v:
        f.append(("lowercase", v.lower()))
    if v.lower().startswith("0x") and len(v) > MIN_LEN + 2:
        f.append(("hex without 0x", v[2:].lower()))
    return f


def main() -> int:
    if not OUT.is_dir():
        print("FAIL: web/out not found (run npm run build in web/ first)")
        return 2
    files = sorted(p for p in OUT.rglob("*") if p.is_file())

    checked: list[tuple[str, str, str]] = []  # (env label, KEY, value)
    env_found = 0
    for path, label in ENV_FILES:
        if not path.is_file():
            print(f"{label}: not present")
            continue
        env_found += 1
        es = entries(path)
        long_ = [(k, v) for k, v in es if len(v) >= MIN_LEN]
        short = [k for k, v in es if len(v) < MIN_LEN]
        print(f"{label}: keys checked ({len(long_)}): {', '.join(k for k, _ in long_) or '-'}")
        print(f"{label}: keys skipped, value under {MIN_LEN} chars ({len(short)}): {', '.join(short) or '-'}")
        checked += [(label, k, v) for k, v in long_]

    hits = 0
    allowed = 0
    for p in files:
        text = p.read_bytes().decode("utf-8", errors="replace")
        low = text.lower()
        rel = p.relative_to(OUT).as_posix()
        for label, k, v in checked:
            for form, n in forms(v):
                count = text.count(n) if form == "as written" else low.count(n)
                if count:
                    line = (
                        f"env={label} key={k} file=out/{rel} len={len(v)} class={classify(v)} "
                        f"form={form} occurrences={count}"
                    )
                    reason = ALLOWED_KEYS.get((label, k))
                    if reason:
                        allowed += 1
                        print(f"ALLOWED {line} reason: {reason}")
                    else:
                        hits += 1
                        print(f"MATCH {line}")
                    break  # one line per (key, file): the first form that matches

    status = "PASS" if hits == 0 else "FAIL"
    print(f"{status}: env files read {env_found}, values checked {len(checked)}, files scanned {len(files)}, matches {hits}, allowed {allowed}")
    return 0 if hits == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
