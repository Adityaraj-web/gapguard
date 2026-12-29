"""Finds every number in a Markdown text. Skipped regions are blanked in place, so token positions stay true.

Skipped: URLs and link targets, HTML tags, IDs (F08, D-022, ERC-20, #12), hashes, list markers, and the
launch files' post numbers and time codes. In code only amounts ($ or %) count, so backticks do not hide a result. "one" is not a number here (it reads as an article)."""
from __future__ import annotations

import re
from dataclasses import dataclass

UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORDS = [f"(?:{'|'.join(TENS)})(?:-(?:{'|'.join(UNITS[1:10])}))?", *(u for u in UNITS if u != "one"),
          "hundreds?", "thousands?", "millions?", "billions?", "dozens?", "half", "halved", "twice", "double[ds]?", "triple[ds]?"]
NUMBER = re.compile(
    r"(?<![\w.])[-−]?\$?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[kMB](?![A-Za-z])|%)?"
    r"|(?<![\w-])(?:" + "|".join(_WORDS) + r")(?![\w])", re.I)
FENCE = re.compile(r"^(```+|~~~+).*?^\1[ \t]*$", re.M | re.S)
INLINE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
SKIP = [re.compile(p) for p in (
    r"(?<=\])\([^)\s]*(?:\s+\"[^\"]*\")?\)", r"<!--[\s\S]*?-->", r"<[a-zA-Z/][^>]*>", r"https?://[^\s)>\]\"`]+",
    r"\b0x[0-9a-fA-F…]+", r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b",
    r"\b(?:[A-Z]|ERC|EIP)-?\d+[a-z]?\b", r"(?<!\w)#\d+\b",
    r"(?m)^ *\d{1,2}\. ",
    r"(?m)^## (?:Post \d+|\d+:\d\d–\d+:\d\d)",
)]


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


def is_amount(text: str) -> bool:
    return bool(re.search(r"[$%]|\d[kMB]$", text))


def blank(md: str, a: int, b: int) -> str:
    return md[:a] + re.sub(r"[^\n]", " ", md[a:b]) + md[b:]


def _code(md: str, keep_amounts: bool) -> str:
    for rx in (FENCE, INLINE):
        for m in rx.finditer(md):
            body = md[m.start():m.end()]
            out = list(re.sub(r"[^\n]", " ", body))
            if keep_amounts:
                for n in NUMBER.finditer(body):
                    if "$" in n[0] or "%" in n[0]:
                        out[n.start():n.end()] = n[0]
            md = md[:m.start()] + "".join(out) + md[m.end():]
    return md


def without_code(md: str) -> str:
    return _code(md, keep_amounts=False)


def scan(md: str) -> list[Token]:
    md = _code(md, keep_amounts=True)
    for rx in SKIP:
        for m in rx.finditer(md):
            md = blank(md, m.start(), m.end())
    return [Token(m[0], m.start(), m.end()) for m in NUMBER.finditer(md)]
