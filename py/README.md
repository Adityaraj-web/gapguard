# gapguard (`py/`)

F02 data pipeline. A uv project that reuses `research/spike` through an editable path dependency (no copied
modules). It builds one versioned dataset for F03 and F08, and the upcoming-closure schedule for F07 and F09.

## Build
All commands run from `py/`. Env vars come from the repo-root `.env`: `BASE_RPC_URL` (Alchemy, archive).

- `uv sync`: install.
- `uv run pytest`: unit tests. Run `forge build` in `contracts/` first; four tests read its output. They are offline; the conftest blocks the network.
- `uv run gg data build [--offline] [--only P2,P4,...]`: builds in dependency order P2 → P4 → P3 → P5 → P6 → P7 → P8.
  - Files are written only when their bytes change, so a second build changes nothing.
  - Archive reads go through a layered cache. The spike's `data/raw` is read-only, and the cache is written to `py/data/raw` (gitignored). Only cache misses cost Alchemy CU.
  - A cold run cost about 263k CU (P4 29k, P5 112k, P6 122k). A warm run costs about 30 CU.
- `uv run gg data check`: offline. Checks schemas, manifest hashes, block and timestamp on every on-chain row, the P2 calendar/holiday agreement, the P3 F01 regression (408/408), and that every address used is recorded.
- `uv run gg schedule [--now ISO] [-n 5]`: the next closures, with UTC and ET times.
- `uv run gg docs check [--external]`: offline. Compares every number in the repo's README, ARCHITECTURE, INTEGRATIONS and LIMITATIONS with its source in `docs/numbers.json`, and checks their links. `--external` also requests each outside URL once.
- Diagnostics, one per new external read, written to `data/raw/diag/`:
  - `uv run python scripts/diag_{calendar,signal_coverage,oracle_reopen,pool_slot0,depth_grid}.py`
  - `scripts/diag_path_independence.sh`, which runs on a local Anvil fork only.

Closures with a boundary still in the future (through `post_open`, 10:30 ET on `d_next`) are skipped by P3–P6 and
listed under `pending` in `data/manifest.json` (owner amendment A3). A later rebuild adds them with no code change.

## Tables (`data/`, committed; `data/manifest.json` has rows, columns, sha256, time range, sources and commit for each)
| File | One row per | Key columns |
|---|---|---|
| `closures.csv` | closure 2015-01-02 → last completed session (from the price calendar) | `freeze_utc` (20:00 ET d_prev), `resume_utc` (20:00 ET, oracle), `open_utc` (09:30 ET d_next), kept and dropped `checkpoints` |
| `gaps.csv` | ticker × closure, 2015-01-02 → last completed session (added by F03 M0, written by P3) | `g = open(d_next)/close(d_prev) − 1` (spike `gaps.compute_gaps`), `close_prev`, `open_next`, `type` |
| `signals.csv` | ticker × closure × checkpoint since the HIP-3 listing | `HL_close`, `HL_k`, `r_k = HL_k/HL_close − 1`, `res` (5m > 1h > 4h, completed candles only), `err_min`, `g` (daily gap), `j` (oracle reopen jump, since launch) |
| `oracle_reopen.csv` | closure since launch × c-token | price `source`, last update before freeze (block, ts, round, answer), first update at or after 20:00 ET resume (binary search on block), `min_after_resume`, `j`, `round_delta`, `update_inside_freeze` |
| `dex_weekend.csv` | closure since launch × c-token × checkpoint | venue chosen at `pre_resume` (lowest $250k slippage; `choice_reason` lists all), `dex_price` (slot0 / StateView / reserves, on-chain decimals), `oracle_frozen`, `r_dex = dex/oracle_frozen − 1` |
| `depth.csv` | point × c-token × size (10k … 2M USD) | points: `pre_resume` and `post_open` of each closure since launch, and Wednesdays 12:00 ET. `ref_price` ($100 quote), `amount_in`, `out_usdc`, `slippage`, `stalled` (slippage > bonus − 0.5 %), `quoter_ok`, `note` |
| `depth_summary.csv` | c-token × curve × size | curves `latest_pre_resume`, `median` (per size across points), `worst_250k` |

Also: `schedule/closures_upcoming.json` (2026-12-01 → 2027-12-31, from `config/holidays.json`, which was entered
by hand) and `config/addresses.json` (price sources and pools derived on-chain, with the derivation).
`gapguard.data.positions` loads the spike's S8 snapshots, and `latest("freeze")` gives today's positions. It writes no file.

## Band model (F03, `gapguard.model`)
- `uv run gg model fit && uv run gg model eval && uv run gg model vectors && uv run gg model report`, all offline.
  - Output: `params/band_params.json`, `params/band_vectors.json` and `results/f03/` (REPORT, charts, metrics).
  - Each command checks `data/manifest.json` first. Params, vectors and REPORT record its sha256 (`data_manifest_sha256`).
  - A rerun on the same data changes no byte.
- `gapguard.model.band.compute(params, P=…, ticker=…, checkpoint=…, mode=…, r=…, signal_age_min=…, D=…)` is the single band
  implementation (F08 imports it). `band_vectors.json` carries the float64 operation order (`formula`) for the TypeScript port.
- `scripts/diag_band_width.py` explains the M3 outcome: in the HIP-3 era, std(g/σ_t) is 1.19, against 1.00 over all closures.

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

### D3 · Other spec/code differences (from the approved plan, `docs/specs/F02-plan.md`)
- **Caches**: the spike fixes its cache to `research/spike/data/raw`. `gapguard.io` wraps the spike's HTTP client and RPC so that the spike cache is read-only and new data goes to `py/data/raw`. This relies on the private attributes `_hdr_path`, `_headers` and `_key`: a wrapper, not a change to the spike.
- **Schedule idempotence**: the schedule starts at the fixed `schedule_start` (2026-12-01, in `config/params.json`), not at "today". Its `generated_at` and `git_commit` change only when its content changes. Consumers filter by time.
- **Two resume times**: the oracle resume (P4, `resume_utc`) is 20:00 ET. The signal checkpoint `resume` is 19:59 ET, as F01's `HL_resume`.
- **Build order**: P4 feeds `j` into P3 and the frozen price into P5, so the build runs P2 → P4 → P3 → P5 → P6 → P7 → P8.
- **Missing quoters**: a quoter with no code at a block gives `out_usdc = NaN` with `note = quoter_unavailable`, not stalled. F01 counted a revert as full slippage. In this build no point needed this, because the venues chosen before the Metaquoter existed are Slipstream pools.
- **Depth columns and venues**: `depth.csv` adds `oracle_price`, `amount_in`, `quoter_ok`, `note`, `b` and `stalled`. Each point uses one venue per (closure, token): P5's choice at `pre_resume` is reused for `post_open`, and Wednesdays choose at their own block. There is no split routing, as in F01.
- **Price tail**: the spike's Yahoo cache ends 2026-12-03. The missing tail is fetched once into `py/data/raw/prices`; overlapping values from the spike cache win.
- **5m candles for 2026-12-04_07**: they exist only if `uv run spike snapshot` runs after Mon 2026-12-07 10:30 ET. P3 fetches missing 1h/4h candles but never 5m.
- **Nasdaq 23/5 (spec P4)**: the first 23/5 weekend, 2026-12-04_07, is still pending. Whether its resume time changed is to be recorded after a rebuild following Mon 2026-12-07 10:30 ET.

### D4 · `gaps.csv` added in F03 (M0, owner decision 2026-12-06)
- F03 needs g for every closure (σ_t and the fallback band). Before this, only the gitignored price caches had it.
- P3 already computed it with `spike.gaps.compute_gaps`, and now also writes it to `data/gaps.csv` (4,557 rows, 651 closures), which is in `manifest.SPEC`.
- `signals.csv` is byte-identical (sha `a361fe30…`); the manifest sha changed.

### D5 · Pending closures: "boundaries passed" vs "session completed" (fix-pending-closure, 2026-12-07)
- **Bug.** A Monday rebuild before the 16:00 ET close added closure `2026-12-04_2026-12-07` (the first Nasdaq 23/5 weekend) to `signals.csv` with g = NaN (28 rows). P3–P6 select closures whose boundaries have passed (the resume has passed, at Sunday 20:00 ET). The price calendar (P2, `gaps.csv`) knows a closure only once its d_next session has completed. `gg data check` then failed P2 `agree()`, and `gg model eval` crashed serialising a NaN corr in analysis B. Ground truth: `scripts/diag_pending_closure.py`.
- **P3.** A closure whose resume has passed but which has no g in `gaps.csv` yet is reported as `awaiting_g` (in the step result and in `manifest.json` `pending`), and no row is written for it. A row never has a NaN g, and the build asserts this. P4–P6 rows for such a closure stay, because they don't need g. A ticker with no g for a closure that other tickers have now gets no row; on the current data `signals.csv` is unchanged.
- **Check.** `agree()` runs up to the last completed session (`closures.last_completed_session`, the 16:00 ET close). Holiday closures whose d_next session is still open are printed as pending. A mismatch on a past, completed session still fails.
- **Model.** `dataset.load` splits signals per analysis. The fit, M2/M3 and vectors use rows with g; analyses A and B use rows with g and j. A row with g but no j stays in the fit. The dropped counts go to `analysis.json` (`dropped_nan`) and REPORT (analysis B). Correlations are null (never NaN) below 3 finite pairs, and `allow_nan=False` is kept. On current data the A/B drop is 1,303 rows, all from before launch (no oracle, so no j), and the A/A2/B numbers are unchanged.
- **Yahoo tail.** The tail is not fetched through `LayeredClient`: it uses yfinance with one file per ticker. Before this fix, a stored date was never refetched, so a bar fetched just after the close and later revised by Yahoo stayed stale. Online builds now refetch the last 7 days before the last completed session and overwrite changed values, printing `prices: revised Yahoo bar <T> <date> <field> <old> -> <new>`. `--offline` uses the files as they are.
