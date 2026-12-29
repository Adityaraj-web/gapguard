"""Links, offline: files, headings and line numbers in this repo (also at a commit). `external` lists what needs a request."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from gapguard.docscheck import sources
from gapguard.docscheck.tokens import without_code

TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|<(?:a|img)\b[^>]*?\b(?:href|src)=\"([^\"]+)\"")
URL = re.compile(r"https?://[^\s)>\]\"`]+")
OWN = re.compile(r"https://github\.com/Adityaraj-web/gapguard/(?:blob|tree)/([^/#]+)/?([^#?]*)(?:#(.*))?$")
NOT_OURS = re.compile(r"https?://gapguard\.vercel\.app(?:[/?#:]|$)")


def anchors(md: str) -> set[str]:
    out: dict[str, int] = {}
    slugs = set()
    for h in re.findall(r"^#{1,6}[ \t]+(.+?)[ \t]*#*$", re.sub(r"^(```+).*?^\1", "", md, flags=re.M | re.S), re.M):
        h = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h)
        s = re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
        n = out.get(s, 0)
        out[s] = n + 1
        slugs.add(f"{s}-{n}" if n else s)
    return slugs


def _anchor_problem(path: str, text: str, anchor: str) -> str | None:
    m = re.fullmatch(r"L(\d+)(?:-L(\d+))?", anchor)
    if m:
        last = int(m[2] or m[1])
        n = len(text.splitlines())
        return None if 1 <= int(m[1]) <= last <= n else f"line {anchor} is past the end ({n} lines)"
    if path.endswith(".md") and anchor not in anchors(text):
        return f"no heading #{anchor}"
    return None


def _ignored(repo: Path, f: Path) -> bool:
    return (repo / ".git").exists() and subprocess.run(["git", "check-ignore", "-q", str(f)], cwd=repo).returncode == 0


def _local(repo: Path, base: Path, target: str) -> str | None:
    path, _, anchor = target.partition("#")
    f = (base.parent / path).resolve() if path else base
    if not f.is_relative_to(repo.resolve()):
        return "points outside the repo"
    if not f.exists():
        return "file does not exist"
    if _ignored(repo, f):
        return "file is gitignored, so it is not on GitHub"
    return _anchor_problem(f.name, f.read_text(), anchor) if anchor and f.is_file() else None


def _own(repo: Path, ref: str, path: str, anchor: str | None) -> str | None:
    if ref == "main":
        return _local(repo, repo / "x", path + (f"#{anchor}" if anchor else ""))
    try:
        return _anchor_problem(path, sources.git_show(repo, ref, path), anchor or "L1") if path else None
    except sources.SourceError as e:
        return str(e)


def targets(md: str) -> list[str]:
    md = without_code(md)
    found = [m[1] or m[2] for m in TARGET.finditer(md)] + [u.rstrip(".,;:") for u in URL.findall(md)]
    return list(dict.fromkeys(found))


def check(repo: Path, files: list[str]) -> list[str]:
    problems = []
    for name in files:
        for t in targets((repo / name).read_text()):
            if NOT_OURS.match(t):
                p = "is not our site (ours is https://gapguard-six.vercel.app)"
            elif m := OWN.match(t):
                p = _own(repo, *m.groups())
            elif re.match(r"[a-z]+:", t):
                p = None
            else:
                p = _local(repo, (repo / name).resolve(), t)
            if p:
                problems.append(f"{name}: link {t}: {p}")
    return problems


def external(repo: Path, files: list[str]) -> list[str]:
    urls = [t for f in files for t in targets((repo / f).read_text()) if t.startswith("http")]
    return list(dict.fromkeys(urls))
