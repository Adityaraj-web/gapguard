"""Diag: CRE CLI, read-only commands only."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

_diag.start("diag_cre")
for cmd in (["cre", "version"], ["cre", "--help"], ["cre", "whoami"], ["cre", "workflow", "--help"], ["cre", "account", "--help"], ["cre", "account", "access", "--help"]):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    print(f"$ {' '.join(cmd)}  (exit {p.returncode})\n{(p.stdout + p.stderr).strip()[:1500]}\n")
