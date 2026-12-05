"""Small shared helpers: UTC formatting, hashing, write-if-changed."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from spike.snapshot import _atomic_write, git_commit  # noqa: F401  (re-exported)

UTC = timezone.utc


def iso_z(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(Path(p).read_bytes())


def write_if_changed(path: Path, text: str) -> bool:
    """Atomic write, only when the bytes differ. Returns True if the file changed."""
    path = Path(path)
    if path.exists() and path.read_text() == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, text)
    return True
