"""F03 diagnostic: why the signal band is not narrower than the fallback (ground truth for M3 rule 1).

Prints, per checkpoint, the HIP-3-era spread of g vs the 2015-2026 σ_t, the residual spread after β·r,
and the conformal quantiles, so the width comparison can be read off directly. Output: data/raw/diag/band_width.txt
"""
import numpy as np
import pandas as pd

from gapguard import paths
from gapguard.model import dataset
from gapguard.model import fit as F

ds = dataset.load()
sig = F.sigma(ds.gaps)
lines = [f"manifest {ds.manifest_sha256}", "sigma_t (all closures): " + ", ".join(f"{t} {v:.5f}" for t, v in sig.items())]
era = ds.gaps[ds.gaps.closure_id.isin(ds.signals.closure_id.unique())]
lines.append("HIP-3-era std(g)/sigma_t per ticker: " + ", ".join(f"{t} {d.g.std() / sig[t]:.3f}" for t, d in era.groupby("ticker")))
z_era = era.g / era.ticker.map(sig)
lines.append(f"HIP-3-era z=g/sigma: std {z_era.std():.3f}  q2.5 {np.percentile(z_era, 2.5):.3f}  q97.5 {np.percentile(z_era, 97.5):.3f}")
z_all = ds.gaps.g / ds.gaps.ticker.map(sig)
lines.append(f"All-closure z: std {z_all.std():.3f}  q2.5 {np.percentile(z_all, 2.5):.3f}  q97.5 {np.percentile(z_all, 97.5):.3f}")
for k in F.CHECKPOINTS:
    p = F.pairs(ds.signals, k)
    fp = F.fit_checkpoint(p, sig)
    s = p.ticker.map(sig)
    z0, z1 = p.y / s, (p.y - fp["beta"] * p.r) / s
    lines.append(f"{k:6s} n {len(p)} beta {fp['beta']:.3f} R2(no-int) {1 - (z1 ** 2).sum() / (z0 ** 2).sum():.3f}  "
                 f"std z0 {z0.std():.3f} -> z1 {z1.std():.3f}  q_normal ({fp['normal']['q_lo']:.3f}, {fp['normal']['q_hi']:.3f})  "
                 f"width_z {fp['normal']['q_hi'] - fp['normal']['q_lo']:.3f}")
txt = "\n".join(lines) + "\n"
(paths.RAW / "diag").mkdir(parents=True, exist_ok=True)
(paths.RAW / "diag" / "band_width.txt").write_text(txt)
print(txt)
