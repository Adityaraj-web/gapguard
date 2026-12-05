"""Tee for diagnostics: print and write to py/data/raw/diag/<name>.txt."""
from __future__ import annotations

from gapguard import paths


class Tee:
    def __init__(self, name: str):
        self.path = paths.RAW / "diag" / f"{name}.txt"
        self.lines: list[str] = []

    def __call__(self, *a):
        s = " ".join(str(x) for x in a)
        print(s, flush=True)
        self.lines.append(s)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(self.lines) + "\n")
        print(f"[saved {self.path.relative_to(paths.REPO)}]")
