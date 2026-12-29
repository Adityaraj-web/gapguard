"""`gg docs check`: the six launch documents against docs/numbers.json. Every number needs exactly one entry."""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from gapguard.docscheck import launch, links, sources, tokens

MAP = "docs/numbers.json"
SCRIPT, THREAD = "docs/launch/demo-video-script.md", "docs/launch/x-thread.md"
FILES = ["README.md", "docs/ARCHITECTURE.md", "docs/INTEGRATIONS.md", "docs/LIMITATIONS.md", SCRIPT, THREAD]
KEYS = {"file", "context", "number", "nth", "source", "field", "match", "row", "commit", "format", "plain"}


def _shape(e: dict) -> str | None:
    if extra := set(e) - KEYS:
        return f"unknown key {sorted(extra)}"
    if missing := {"file", "context", "number"} - set(e):
        return f"missing key {sorted(missing)}"
    if "plain" in e:
        if not str(e["plain"]).strip():
            return "plain needs a reason"
        return "plain cannot be combined with a source" if "source" in e else None
    if not {"source", "format"} <= set(e) or ("field" in e) == ("match" in e):
        return "needs source, format and either field or match"
    return None


def _spans(md: str, e: dict) -> tuple[list[tokens.Token], str | None]:
    """The tokens an entry stands for."""
    rx = r"\s+".join(re.escape(w) for w in e["context"].split())
    found = list(re.finditer(rx, md))
    if len(found) != 1:
        return [], "context not found" if not found else f"context occurs {len(found)} times (needs 1)"
    a, b = found[0].span()
    inside = [t for t in tokens.scan(md) if a <= t.start and t.end <= b]
    if "plain" in e:
        px = r"\s+".join(re.escape(w) for w in e["number"].split())
        spots = [(a + m.start(), a + m.end()) for m in re.finditer(px, md[a:b])]
        groups = [[t for t in inside if s <= t.start and t.end <= f] for s, f in spots]
    else:
        groups = [[t] for t in inside if t.text == e["number"]]
    groups = [g for g in groups if g]
    if not groups:
        return [], f"{e['number']} is not a number inside its context"
    if len(groups) > 1 and "nth" not in e:
        return [], f"{e['number']} occurs {len(groups)} times in its context: add nth"
    n = e.get("nth", 1)
    return (groups[n - 1], None) if 1 <= n <= len(groups) else ([], f"nth {n} of {len(groups)}")


def _entry(repo: Path, md: str, e: dict, taken: set) -> str | None:
    if p := _shape(e):
        return p
    toks, p = _spans(md, e)
    if p:
        return p
    if any(t in taken for t in toks):
        return "this number is already mapped by another entry"
    taken.update(toks)
    if "plain" in e:
        bad = [t.text for t in toks if tokens.is_amount(t.text)]
        return f"{bad[0]} is an amount and cannot be plain" if bad else None
    try:
        want = sources.fmt(sources.read(repo, e), e["format"])
    except sources.SourceError as err:
        return str(err)
    if want.lower() != e["number"].replace("−", "-").lower():
        return f"the text says {e['number']}, {e['source']} gives {want}"
    return None


def check_numbers(repo: Path, files: list[str], entries: list[dict]) -> list[str]:
    problems = []
    for e in entries:
        if e.get("file") not in files:
            problems.append(f"{MAP}: entry for {e.get('file')!r}, which is not checked")
    for name in files:
        md = (repo / name).read_text()
        taken: set[tokens.Token] = set()
        for e in entries:
            if e.get("file") == name and (p := _entry(repo, md, e, taken)):
                problems.append(f"{name}: \"{e.get('context')}\": {p}")
        for t in tokens.scan(md):
            if t not in taken:
                line = md.count("\n", 0, t.start) + 1
                problems.append(f"{name}:{line}: {t.text} has no map entry")
    return problems


def load(repo: Path) -> tuple[list[dict], list[str]]:
    m = json.loads((repo / MAP).read_text())
    return m["entries"], m.get("pending", [])


def check_all(repo: Path) -> list[str]:
    entries, pending = load(repo)
    problems = [f"{f}: listed as pending but it exists; check it" for f in pending if (repo / f).exists()]
    problems += [f"{f}: missing" for f in FILES if f not in pending and not (repo / f).exists()]
    files = [f for f in FILES if (repo / f).exists()]
    problems += check_numbers(repo, files, entries) + links.check(repo, files)
    if THREAD in files:
        f08 = tuple(e["context"] for e in entries if e["file"] == THREAD and str(e.get("source", "")).startswith("py/results/f08/"))
        problems += [f"{THREAD}: {p}" for p in launch.check_thread((repo / THREAD).read_text(), f08)]
    if SCRIPT in files:
        problems += [f"{SCRIPT}: {p}" for p in launch.check_script((repo / SCRIPT).read_text())]
    return problems


def _status(url: str) -> str:
    req = urllib.request.Request(url.split("#")[0], headers={"User-Agent": "Mozilla/5.0 (docs link check)"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return str(r.status)
    except urllib.error.HTTPError as e:
        return str(e.code)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return f"error: {getattr(e, 'reason', e)}"


def cmd(external: bool) -> int:
    from gapguard import paths
    repo = paths.REPO
    problems = check_all(repo)
    entries, pending = load(repo)
    for f in FILES:
        if (repo / f).exists():
            md = (repo / f).read_text()
            print(f"{f}: {len(tokens.scan(md))} numbers, {len(links.targets(md))} links")
        else:
            print(f"{f}: not written yet" if f in pending else f"{f}: MISSING")
    n_plain = sum("plain" in e for e in entries)
    print(f"map: {len(entries) - n_plain} entries read from a source, {n_plain} plain (dates, names)")
    if external:
        for i, u in enumerate(links.external(repo, [f for f in FILES if (repo / f).exists()])):
            time.sleep(1 if i else 0)
            s = _status(u)
            print(f"  {s}  {u}")
            if s != "200":
                problems.append(f"{u}: {s}")
    for p in problems:
        print(f"FAIL {p}")
    print("OK" if not problems else f"{len(problems)} problems")
    return 1 if problems else 0
