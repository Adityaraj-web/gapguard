"""Repo paths. Loads the repo-root .env (never prints it)."""
from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

PY = Path(__file__).resolve().parents[2]            # gapguard/py
REPO = PY.parent                                     # gapguard
DATA = PY / "data"
RAW = DATA / "raw"
CONFIG = PY / "config"
SCHEDULE = PY / "schedule"
SPIKE = REPO / "research" / "spike"
PARAMS = PY / "params"
RESULTS = PY / "results" / "f03"

load_dotenv(REPO / ".env")
