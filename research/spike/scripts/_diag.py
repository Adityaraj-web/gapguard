"""Shared helper: tee prints to data/raw/diag/<name>.txt."""
import sys
from pathlib import Path

from spike import config


class Tee:
    def __init__(self, name):
        p = config.RAW / "diag"
        p.mkdir(parents=True, exist_ok=True)
        self.f = open(p / f"{name}.txt", "w")
        self.out = sys.stdout

    def write(self, s):
        self.out.write(s)
        self.f.write(s)

    def flush(self):
        self.out.flush()
        self.f.flush()


def start(name):
    sys.stdout = Tee(name)
