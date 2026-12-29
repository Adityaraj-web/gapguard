"""Reads one value from one named field of one committed file and formats it. It never searches for a matching value."""
from __future__ import annotations

import csv
import io
import json
import re
import subprocess
from pathlib import Path

from gapguard.docscheck.tokens import TENS, UNITS

# Rewritten by the weekly routine: a number may cite these only at a named commit.
LIVE = re.compile(r"^(py/(data|params|results/f03|schedule)/|research/spike/data/snapshots/|cre/(.+/)?generated/)")


class SourceError(Exception):
    pass


def git_show(repo: Path, commit: str, path: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise SourceError(f"commit {commit!r} is not a commit hash")
    r = subprocess.run(["git", "show", f"{commit}:{path}"], cwd=repo, capture_output=True, text=True)
    if r.returncode:
        raise SourceError(f"{path} at {commit} is not in this repo's history (a shallow clone needs `git fetch --unshallow`)")
    return r.stdout


def text_of(repo: Path, path: str, commit: str | None) -> str:
    if commit:
        return git_show(repo, commit, path)
    if LIVE.match(path):
        raise SourceError(f"{path} changes weekly: name the commit it is read at")
    if "data/raw/" in path:
        raise SourceError(f"{path} is not committed")
    f = (repo / path).resolve()
    if not f.is_relative_to(repo.resolve()) or not f.is_file():
        raise SourceError(f"{path} does not exist")
    return f.read_text()


def read(repo: Path, e: dict):
    text = text_of(repo, e["source"], e.get("commit"))
    if "match" in e:
        found = list(re.finditer(e["match"], text, re.M))
        if len(found) != 1 or found[0].re.groups != 1:
            raise SourceError(f"pattern matches {len(found)} times in {e['source']} (needs 1, with one group)")
        return found[0][1]
    if e["source"].endswith(".csv"):
        rows = [r for r in csv.DictReader(io.StringIO(text)) if all(r.get(k) == v for k, v in e.get("row", {}).items())]
        if len(rows) != 1:
            raise SourceError(f"{e.get('row')} selects {len(rows)} rows of {e['source']} (needs 1)")
        if e["field"] not in rows[0]:
            raise SourceError(f"no column {e['field']} in {e['source']}")
        return rows[0][e["field"]]
    v = json.loads(text)
    for k in e["field"].split("."):
        try:
            v = v[int(k)] if isinstance(v, list) else v[k]
        except (KeyError, IndexError, ValueError, TypeError):
            raise SourceError(f"no field {e['field']} in {e['source']}") from None
    return v


def word(n: int) -> str:
    if n < 20:
        return UNITS[n]
    if n < 100:
        return TENS[n // 10 - 2] + (f"-{UNITS[n % 10]}" if n % 10 else "")
    raise SourceError(f"{n}: write it in digits")


_SCALED = {  # name: (factor, decimals, prefix, suffix)
    "usd0": (1, 0, "$", ""), "usd_k1": (1e-3, 1, "$", "k"), "usd_m1": (1e-6, 1, "$", "M"),
    "pct0": (1, 0, "", "%"), "pct1": (1, 1, "", "%"), "pct2": (1, 2, "", "%"),
    "frac_pct1": (100, 1, "", "%"), "frac_pct2": (100, 2, "", "%"),
    "dec1": (1, 1, "", ""), "dec2": (1, 2, "", ""),
}


def fmt(v, f: str) -> str:
    try:
        x = float(str(v).replace(",", "").replace("−", "-"))
    except ValueError:
        raise SourceError(f"{v!r} is not a number") from None
    if f in ("int", "word"):
        if x != int(x):
            raise SourceError(f"{v} is not a whole number")
        return f"{int(x):,}" if f == "int" else word(int(x))
    if f not in _SCALED:
        raise SourceError(f"unknown format {f!r}")
    scale, dec, pre, suf = _SCALED[f]
    if x == 0 and pre == "$":
        return "$0"
    body = f"{abs(x * scale):,.{dec}f}"
    if x != 0 and float(body.replace(",", "")) == 0:
        raise SourceError(f"{v} is not zero but {f} would print it as zero")
    return ("-" if x < 0 else "") + pre + body + suf
