"""Limits of the launch texts: post length, replay label, spoken pace."""
from __future__ import annotations

import re

from gapguard.docscheck.tokens import NUMBER

LABEL = "historical replay"
MAX_POST, POSTS, MAX_WPM, VIDEO_S = 280, range(6, 9), 150, 120
URL = re.compile(r"https?://\S+")


def x_length(post: str) -> int:
    """X counts a URL as 23 and characters outside its light ranges as two."""
    light = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))
    t = URL.sub("u" * 23, post)
    return sum(1 if any(a <= ord(c) <= b for a, b in light) else 2 for c in t)


def posts(md: str) -> list[str]:
    parts = re.split(r"^## Post \d+[^\n]*$", md, flags=re.M)[1:]
    return [re.split(r"^## ", p, flags=re.M)[0].strip() for p in parts]


def check_thread(md: str, f08_contexts: tuple[str, ...] = ()) -> list[str]:
    ps, out = posts(md), []
    if len(ps) not in POSTS:
        out.append(f"thread has {len(ps)} posts (needs 6 to 8)")
    for i, p in enumerate(ps, 1):
        n = max(len(p), x_length(p))
        if n > MAX_POST:
            out.append(f"post {i} has {n} characters (limit {MAX_POST})")
        flat = " ".join(p.split())
        if ("$" in p or any(" ".join(c.split()) in flat for c in f08_contexts)) and LABEL not in flat.lower():
            out.append(f"post {i} gives an F08 number without saying \"{LABEL}\"")
    return out


def _int_words(n: int) -> int:
    if n >= 1000:
        return _int_words(n // 1000) + 1 + (_int_words(n % 1000) if n % 1000 else 0)
    if n >= 100:
        return 2 + (_int_words(n % 100) if n % 100 else 0)
    return 1 if n <= 20 or n % 10 == 0 else 2


def _number_words(tok: str) -> int:
    body = re.sub(r"[^\d.]", "", tok)
    whole, _, dec = body.partition(".")
    return _int_words(int(whole or 0)) + (1 + len(dec) if dec else 0) + (1 if tok[-1] in "kMB%" else 0) + (tok[0] in "-−")


def spoken_words(text: str) -> int:
    digits = [m for m in NUMBER.finditer(text) if any(c.isdigit() for c in m[0])]
    rest = text
    for m in digits:
        rest = rest[:m.start()] + " " * len(m[0]) + rest[m.end():]
    return len(re.findall(r"\w[\w'’.-]*", rest)) + sum(_number_words(m[0]) for m in digits)


def check_script(md: str) -> list[str]:
    parts = re.split(r"^## (\d+):(\d\d)–(\d+):(\d\d)[^\n]*$", md, flags=re.M)
    out, at = [], 0
    for i in range(1, len(parts), 5):
        a, b = int(parts[i]) * 60 + int(parts[i + 1]), int(parts[i + 2]) * 60 + int(parts[i + 3])
        if a != at or b <= a:
            out.append(f"section at {a} s does not follow the one before (ends {at} s)")
        at = b
        said = " ".join(re.findall(r"^> ?(.*)$", parts[i + 4], re.M))
        wpm = spoken_words(said) * 60 / max(b - a, 1)
        if wpm > MAX_WPM:
            out.append(f"section at {a} s runs at {wpm:.0f} words a minute (limit {MAX_WPM})")
    if at != VIDEO_S:
        out.append(f"script ends at {at} s (needs {VIDEO_S})")
    return out
