# gapguard (`py/`)

F02 data pipeline. Build instructions, table descriptions and the path-independence note are completed in P8.

## Path independence (F08 relies on this)
Selling `x1` and then `x2` into the same pool at the same block yields `out(x1 + x2)` in total. Pool code says so:
CL pools accrue fees outside the active liquidity, and Aerodrome classic sends fees to `PoolFees`. So
`gapguard.data.depth.sequential_out` prices step `i` of a sequence as `out(Σ≤i) − out(Σ<i)` on the depth curve.

Measured on a local Anvil fork (`scripts/diag_path_independence.sh`, owner amendment A1, run 2026-12-06):
- Setup: Base block 64,048,622 forked locally as chain id 31337, with nothing broadcast. Token NVDAc on its P5 venue `aero_cl_ts10` (`0xf668e219…c8ec`).
- Sizes, at the $100 reference price $151.5755: x1 = $100k (659.737 NVDAc) and x2 = $150k (989.606 NVDAc).
- Results:

| Quantity | USDC |
|---|---|
| out(x1+x2), quoted | 248,205.343825 |
| out(x1) quoted / executed | 99,823.717923 / 99,823.717923 |
| out(x2 \| after x1), quoted | 148,381.625901 |
| out(x1) + out(x2 \| after x1) | 248,205.343824 |

- Relative difference: −4.0e-12, a single raw USDC unit of rounding. **PASS** (threshold 0.01 %).

## Deviations

### D1 · Oracle reopen timing (P4 diagnostic, 2026-12-06): contradicts F01 S6 / `docs/CONTEXT.md`
- CONTEXT (from F01 S6) said the first price-source update came 0–47 min after the 20:00 ET resume, with reopen jumps of 0.04–2.2 %.
- An archive binary search on `latestRoundData()` (`scripts/diag_oracle_reopen.py`) found, for 2026-10-02_2026-10-05 and 2026-11-27_2026-11-30 and all 7 tokens, a first update 0.3–0.85 min after the resume. Checks per token: round id +1 over the round at `block_at(resume) − 1`, found block timestamp = `updatedAt`, previous block still frozen. Block numbers are in the CONTEXT entry dated 2026-12-06.
- Cause: S6 sampled hourly. By 02:00Z GOOGLc, NVDAc and TSLAc had updated 3, 5 and 3 times, and S6 took the latest as the first (37.85 / 47.27 / 40.55 min). NVDAc's first jump was +1.284 %, not +0.040 %.
- Action: CONTEXT gets a superseding dated entry; `docs/specs/F04.md` §0 points to it. F01's REPORT and S6 data are unchanged.
- Full P4 panel (11 closures, 77 token-closures): first update min 0.30 / median 0.55 / max 0.92 min after the resume, round delta +1 everywhere, no update inside any freeze, |j| 0.011–2.80 %.

### D2 · `r_resume` at 5m vs F01's 1h/4h rule (owner amendment A4)
- `signals.csv` prefers 5m snapshot candles; F01 used 1h → 4h. Three closures have 5m data. Difference (5m rule − F01 `r_hl`) at `resume`, in percentage points, for 2026-11-20_23 / 11-25_27 / 11-27_30:

| Ticker | 11-20_23 | 11-25_27 | 11-27_30 |
|---|---|---|---|
| AAPL | −0.151 | +0.076 | −0.131 |
| AMZN | +0.259 | +0.111 | +0.353 |
| GOOGL | +0.512 | +0.055 | −0.127 |
| META | +0.018 | +0.146 | +0.358 |
| MSFT | −0.245 | +0.114 | +0.061 |
| NVDA | −1.103 | +0.100 | +0.107 |
| TSLA | +0.373 | −0.097 | +0.125 |

- The F01 regression (same inputs, same rule) still matches 408/408 to 1e-12. Full values: `data/raw/diag/signal_coverage.txt`.
