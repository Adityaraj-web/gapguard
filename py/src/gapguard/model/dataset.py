"""The F02 dataset as F03 reads it: hash-checked against data/manifest.json, parsed once."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from gapguard import paths
from gapguard.data import manifest as M
from gapguard.util import sha256_file


class DatasetError(RuntimeError):
    pass


def verify(root: Path = paths.PY, spec: dict = M.SPEC) -> str:
    """Refuse on any manifest problem; return sha256 of manifest.json (data_manifest_sha256)."""
    probs = M.check_files(root, spec)
    if probs:
        raise DatasetError("dataset does not match data/manifest.json: " + "; ".join(probs))
    return sha256_file(root / "data" / "manifest.json")


@dataclass(frozen=True)
class Dataset:
    signals: pd.DataFrame
    closures: pd.DataFrame
    gaps: pd.DataFrame
    oracle_reopen: pd.DataFrame
    dex_weekend: pd.DataFrame
    manifest_sha256: str


def _read(root: Path, name: str, ts: tuple = ()) -> pd.DataFrame:
    df = pd.read_csv(M._path(root, name, M.SPEC[name]))
    for c in ts:
        df[c] = pd.to_datetime(df[c], utc=True)
    return df


def load(root: Path = paths.PY) -> Dataset:
    sha = verify(root)
    o = _read(root, "oracle_reopen.csv", ("freeze_utc", "resume_utc"))
    o["ticker"] = o.token.str.removesuffix("c")
    x = _read(root, "dex_weekend.csv", ("t_utc",))
    x["ticker"] = x.token.str.removesuffix("c")
    return Dataset(signals=_read(root, "signals.csv", ("t_utc",)),
                   closures=_read(root, "closures.csv", ("freeze_utc", "resume_utc", "open_utc")),
                   gaps=_read(root, "gaps.csv"), oracle_reopen=o, dex_weekend=x, manifest_sha256=sha)
