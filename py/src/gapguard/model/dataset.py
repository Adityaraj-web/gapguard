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


def split_signals(s: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Per-analysis views of signals.csv: the fit and M2/M3 need g; analyses A and B need g and j. A row with
    valid g but NaN j stays in the fit. Returns (fit view, A/B view, dropped counts)."""
    ok_g = s.g.notna()
    ok_gj = ok_g & s.j.notna()

    def d(mask):
        return {"rows": int((~mask).sum()), "closures": sorted(s.closure_id[~mask].unique().tolist())}
    return (s[ok_g].reset_index(drop=True), s[ok_gj].reset_index(drop=True),
            {"fit": d(ok_g), "analysis_A_B": d(ok_gj)})


@dataclass(frozen=True)
class Dataset:
    signals: pd.DataFrame          # rows with g (fit, M2, M3, vectors)
    signals_gj: pd.DataFrame       # rows with g and j (analyses A, B)
    dropped: dict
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
    sg, sgj, dropped = split_signals(_read(root, "signals.csv", ("t_utc",)))
    return Dataset(signals=sg, signals_gj=sgj, dropped=dropped,
                   closures=_read(root, "closures.csv", ("freeze_utc", "resume_utc", "open_utc")),
                   gaps=_read(root, "gaps.csv"), oracle_reopen=o, dex_weekend=x, manifest_sha256=sha)
