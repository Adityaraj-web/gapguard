# F02 plan: data pipeline (`py/`, project `gapguard`, CLI `gg`)

Branch `f02-data-pipeline`. Written 2026-12-05 from `CLAUDE.md`, `docs/CONTEXT.md`, `docs/DECISIONS.md`, `docs/specs/F02.md` and the spike modules (`timeutil`, `hl`, `depth`, `oracle`, `snapshot`, `gaps`, `http`, `config`, `chain/{rpc,blocks,multicall}`).
Approved by the owner on 2026-12-05 with amendments A1–A4 (below); the amendments override the plan text where they differ.

## Owner amendments (2026-12-05)
- **A1 — Path independence is measured.** Foundry 1.8.7 is installed. `py/scripts/diag_path_independence.sh` (run in P6): Anvil fork of Base at block 64,048,622; for NVDAc on its chosen venue, quote `out(x1+x2)`, execute an `x1` sell on the fork, then quote `x2` (`x1` = $100k, `x2` = $150k); print `out(x1+x2)`, `out(x1) + out(x2 | after x1)` and the relative difference. Pass if < 0.01 %; otherwise stop and report. Local fork only, no broadcasts. Result recorded in `py/README.md`. (Replaces the "derived, not measured" wording of point 7.)
- **A2 — Holidays are filled once by hand** in this session from nyse.com (URL and date read in the file). `gg data build` never fetches them.
- **A3 — Future boundaries.** Closures with any boundary in the future at build time are skipped by P4–P6 and marked `pending` in the manifest; a later rebuild adds them with no code change. Not a blocker.
- **A4 — 5m vs F01.** The difference between the 5m-based `r_resume` and F01's `r_hl` for the 3 closures with 5m data is recorded under Deviations in `py/README.md`.
- Each diagnostic is run before its builder and its output shown to the owner. Any diagnostic that contradicts `docs/CONTEXT.md` stops the build.

## Context
F01 produced one-off report data. F03 (band), F07 (CRE) and F08 (replay) need stable tables, plus four things F01 never collected: signals at checkpoints inside the freeze, DEX prices during the freeze, oracle reopen times for every closure since launch, and a denser depth panel. F02 builds that dataset and the closure schedule, and nothing else. `research/spike/src` is not changed.

## How the spike is reused (no copies)
`py/pyproject.toml` has `gapguard-spike = { path = "../research/spike", editable = true }` under `[tool.uv.sources]`. What gets imported:

| Spike symbol | Used for |
|---|---|
| `timeutil.et`, `ET`, `UTC`, `Closure`, `closure_type`, `closures_from_days`, `boundaries`, `hl_reference_times`, `expected_freeze`, `parse_iso` | P2 checkpoints and closures, P5/P6 `pre_resume`/`post_open` |
| `gaps.calendar`, `gaps.compute_gaps` | P2 calendar, `g` for P3 |
| `hl.ref_price`, `hl.Ref`, `hl.merge_candles`, `hl.INTERVAL_MS` | P3 reference prices |
| `http.Client`, `http.OfflineMiss` | base class of the layered cache client |
| `chain.rpc.RPC`, `calldata`; `chain.blocks.BlockFinder`; `chain.multicall.Call`, `Multicall` | P4–P6 archive reads |
| `oracle.LRD` | `latestRoundData` output types |
| `depth.addrs`, `depth.discover`, `depth.quote`, `depth.quote_route` | P5 pool choice, P6 depth curves |
| `snapshot.git_commit`, `snapshot._atomic_write` (one private helper, read-only use) | manifest and schedule |
| `config.TICKERS`, `CU`, `CU_STOP`, `HL_API`, `LAUNCH_DATE`, `RAW`, `CACHE`, `SNAPSHOTS`, `CONFIG`, `DATA`, `base_rpc()` | constants and **read-only** spike cache paths |

Not reused, with the reason:
- `depth.run`: it hardcodes 3 sizes and 2 points and writes spike files.
- `oracle.run`: it samples hourly, and the spec forbids that.
- `hl.candles`, `hl.discover_coins` and `gaps.fetch_prices` with `refresh`: they write into `research/spike/data/raw`.

The wrappers described below take their place.

## Spec vs code: disagreements and how I propose to resolve them
These go under "Deviations" in `py/README.md` and in the PR text.

1. **Cache location.** `spike.config` fixes `RAW`/`CACHE` to `research/spike/data/raw`, and `RPC._hdr_path`, `finder_for` and `http.client()` all write there. The spec puts caches in `py/data/raw/`.
   - Fix: `gapguard/io.py` holds:
     - `LayeredClient(http.Client)`: it reads the spike's cache read-only, then its own; it writes only to `py/data/raw/cache`.
     - `base_rpc()`: an `RPC` built on that client, with `_hdr_path` moved to `py/data/raw/blocks` and headers seeded from both caches.
     - `finder()`: a `BlockFinder` seeded with spike headers and `at_ts` results.
     - `CountingRPC`: it counts Alchemy CU only on cache misses. The spike counts hits too.
   - This touches the private attributes `_hdr_path`, `_headers` and `_key`. Logged as "wrap, not change."
2. **P3 resolution rule vs the F01 regression.** The spec prefers 5m → 1h → 4h. F01 S5 used 1h (max error 1 h) → 4h (max error 4 h), and 5m snapshots exist only for 2026-11-20_23, 11-25_27 and 11-27_30.
   - Fix: `select_ref(prefer=...)`. `signals.csv` uses 5m → 1h → 4h. The regression check reruns the F01 rule on the spike's own caches ("same inputs, same rule") and must match all 408 `r_hl` to 1e-12.
   - `signals.r_k` at `resume` will legitimately differ from F01 for those 3 closures. The check reports how much.
3. **Schedule idempotence.** "Closures from today", plus `generated_at` and the git commit, would change the file on every build. That breaks "a second build changes no file."
   - Fix: the schedule starts at a fixed `schedule_start` in `params.json` (2026-12-01). It is then a pure function of `holidays.json` and `params.json`, and consumers filter by `now`.
   - `generated_at` and `git_commit` are rewritten only when the closure content changes.
   - The manifest does the same per file: a file's commit is kept while its sha256 is unchanged.
4. **Which "resume" the oracle uses.** The checkpoint `resume` is 19:59 ET, but the oracle reopen in P4 is measured against 20:00 ET (`timeutil.expected_freeze`, as in F01 S6).
5. **Dependency order differs from step order.** `j` (P4) feeds `signals.csv` (P3), and the frozen oracle price (P4) feeds `r_dex` (P5).
   - I build the code in P1→P8 order. P4 adds the `j` join to the signals builder.
   - `gg data build` runs P2 → P4 → P3 → P5 → P6 → P7 → P8.
6. **Venues did not exist for early closures.**
   - The Aero CLFactory was deployed at block 52,881,649 (about 2026-10-20), so the first ~4 closures have no Aero pools. `discover` already skips factories that aren't deployed yet.
   - The Aero Metaquoter's deploy block is unknown. If the quoter has no code at a block, the spike's `quote` returns `None` and S4 counted that as full slippage. That would wrongly mark a curve as stalled.
   - Fix: P6 checks `eth_getCode` of each quoter per point. A missing quoter gives `out_usdc = NaN` with `note=quoter_unavailable`. Only a revert with the quoter present counts as stalled.
7. **Path independence is derived, not measured.**
   - Sequential exact-in sells equal one combined sell only where fees don't compound into liquidity. That holds for CL pools (fees accrue outside `L`) and for Aerodrome classic (fees go to `PoolFees`), up to integer rounding.
   - The README will say "derived from pool code." I will only measure it if you want an Anvil fork check (optional; Foundry may not be installed yet).
8. **Price calendar ends 2026-12-03.** The cached Yahoo prices stop there. P2 needs data up to the last completed session (and `g` for 12-04_12-07 needs the Monday open).
   - Fix: `gapguard/data/prices.py` loads the spike cache and fetches only the missing tail (`start = last − 5 d`) into `py/data/raw/prices`, merged in memory.
9. **5m candles for 12-04_12-07.** They exist only if you run `uv run spike snapshot` after Mon 12-07 10:30 ET (the 5m horizon is ~17 d). P3 fetches missing 1h/4h, but never 5m. The 12-04 freeze position snapshot also appears only after that run, because the spike's closure list comes from the price calendar.
10. **Depth columns.** I'll add `quoter_ok`, `note`, `amount_in` and `stalled` to the spec's columns. I'll also keep one best venue per point (lowest slippage at $250k), with no split routing, as in F01.

## Steps (build order; tests written first in each step; one commit or more per step)

### P1: Skeleton and I/O layer
- Files:
  - `py/pyproject.toml`: Python ≥ 3.12, script `gg`, path dependency on the spike, plus pandas, numpy, httpx, matplotlib, python-dotenv and tzdata; dev group pytest.
  - `src/gapguard/{__init__,paths,io,cli}.py` and `data/__init__.py`.
  - `py/tests/conftest.py`: blocks the network by monkeypatching `spike.http._transport` to raise.
  - Root `.gitignore`: add `py/data/raw/`.
- `paths.py` gives `REPO`, `PY`, `DATA`, `RAW`, `CONFIG` and `SCHEDULE`, and loads the repo-root `.env`.
- Tests first:
  - `test_paths`: roots resolve, and the spike imports through the path dependency.
  - `test_io`:
    - `LayeredClient` serves a hit from the spike cache dir and writes misses only to its own dir.
    - Offline mode raises `OfflineMiss`.
    - `CountingRPC` adds CU only on misses.
    - The seeded `BlockFinder` uses spike results without any read.

### P2: Closure table and upcoming schedule
- Files:
  - `py/config/holidays.json`: NYSE full-day closures 2026–2027 and early-close days, flagged. Entered by hand from nyse.com "Holidays and trading hours" (read through web-fetch at build time), with the URL and date read.
  - `py/config/params.json`: `cross_window_min: 60`, `schedule_start: 2026-12-01`, `launch: 2026-09-25`, the size grid, `cu_stop: 2_000_000`.
  - `data/closures.py`: `checkpoints(c)` returns `{name: utc}` plus a list of dropped names. `freeze` and `resume` are always kept; `mid`/`late` are kept only if strictly inside the window.
  - Builders: `closures.csv` (2015 → last completed trading day) and `schedule/closures_upcoming.json` (with the holiday-file hash and git commit).
  - `agree()` compares calendar-derived and holiday-derived closures from 2026-01-01 to today; any mismatch fails the build.
  - `data/prices.py` does the tail fetch (point 8).
- Tests first (UTC):
  - Weekend 2026-11-20_23: freeze 11-21 01:00, mid 11-22 01:00, late 11-22 17:00, resume 11-23 00:59.
  - Thanksgiving 2026-11-25_27: freeze 11-26 01:00, late 11-26 17:00, resume 11-27 00:59; `mid` dropped.
  - DST 2026-10-30_11-02: freeze 10-31 00:00, mid 11-01 00:00, late 11-01 17:00, resume 11-02 00:59.
  - Holiday-derived closures: `2026-12-24_2026-12-28` and `2026-12-31_2027-01-04`, both LONG.
  - `cross_ends_utc = resume + 60 min`.
  - `agree()` passes on a matching fixture and fails on a fixture with a missing holiday.
  - The schedule JSON is byte-identical on a second write.

### P3: Signal panel
- `data/signals.py`:
  - Candle sources (read only): spike `raw/hl/candles_*_{1h,4h}.json` and `snapshots/hip3/*_5m.csv.gz`. The coin map comes from the spike's `raw/hl/coins.json`.
  - Missing 1h/4h candles are fetched through `LayeredClient` and merged with `hl.merge_candles` into `py/data/raw/hl/`.
  - `select_ref(candles_by_res, t, prefer, max_err)` returns a `Ref` and records the resolution and the time error in minutes.
  - Rows: (ticker, closure, checkpoint) from each listing onward, with `HL_close`, `HL_k`, `r_k`, resolution, `err_min` and `g` (from `gaps.compute_gaps`).
  - `regression_f01()` (point 2).
- Tests first:
  - Resolution: 5m is preferred, then 1h, then 4h. A 5m candle older than 5 min falls through to 1h. The error is recorded.
  - Only completed candles are used.
  - `r_k` is computed correctly.
  - The F01 rule reproduces three fixture rows from `hl_closures.csv` to 1e-12.
  - A local-file test (skipped if the spike data is absent) runs the full 408-pair regression.

### P4: Oracle reopen panel
- `data/oracle_reopen.py`:
  - `first_block(lo, hi, pred)` is a pure bisection.
  - For each closure since launch, one multicall each at `block_at(freeze)−1`, `block_at(resume_20:00)−1` and `hi = block_at(resume+3h)`, all 7 tokens per call. Each reads `getReserveSource(rid)` on the AaveOracle, then `latestRoundData()` on that source.
  - If `updatedAt(hi) < resume`, extend `hi` to +12 h, then give up with `no_update_within_12h`.
  - Per token, bisect on `updatedAt ≥ resume_ts`.
  - Output: source, last pre-freeze block/ts/`updatedAt`/answer, first post-resume block/ts/`updatedAt`/answer, `min_after_resume`, `j`, and `update_inside_freeze`. That flag is set when `updatedAt` at `resume−1` is greater than `freeze_ts`.
  - Consistency checks: `block_ts == updatedAt` at the found block, and `min_after_resume ≤ F01 S6`'s value for the 3 shared closures.
  - Adds the `j` join to `signals.csv`.
  - Run after Sun 2026-12-06 20:00 ET, and record in CONTEXT whether the Nasdaq 23/5 start moved the resume.
- Tests first, on a fake chain (a list of `(block, ts, roundId, answer, updatedAt)`):
  - The bisection returns the first block whose `updatedAt` passes resume, including when `lo` already satisfies the condition.
  - `None` when `hi` doesn't satisfy it.
  - The number of probes is at most ⌈log2(hi−lo)⌉+1.
  - Inside-freeze flag, `j` and the minutes are computed correctly.

### P5: DEX weekend prices
- `data/dex.py`:
  - `choose_venue(token, block)` calls `depth.discover`, then quotes $100 and $250k on each direct c-token/USDC candidate. It picks the lowest $250k slippage (ties go to the higher $100 out) and records `choice_reason` (every candidate's $250k slippage).
  - The choice is made at the closure's `pre_resume` block and cached in `py/data/raw/venues.json`. It is shared with P6.
  - Price: `sqrtPriceX96 → price` with on-chain `token0/token1/decimals` for CL/v3 `slot0`, `StateView.getSlot0(poolId)` for v4, and `getReserves` for classic (noted in the row).
  - `r_dex_k = DEX_k / oracle_frozen − 1`, where `oracle_frozen` is P4's pre-freeze answer.
- Tests first:
  - `sqrtPriceX96 → price` with 8 vs 6 decimals, in both token orders. Known answer: $250 per token gives `sqrtP = sqrt(250·10^6/10^8)·2^96`.
  - Venue choice rule, with ties.
  - No direct pool gives NaN plus a reason.
  - `r_dex` is computed correctly.

### P6: Depth panel
- `data/depth.py`:
  - Points:
    - `pre_resume` and `post_open` of every closure since launch (`timeutil.boundaries`)
    - every Wednesday 12:00 ET since launch
  - For each point and token: choose the venue (P5 helper), then quote the grid 10k, 25k, 50k, 100k, 250k, 500k, 1M and 2M with `depth.quote_route`. `amount = X / ref` and `slippage = 1 − (out/amount)/ref`, as in the spike. Missing quoters follow point 6.
  - `depth_summary.csv`, per token: the latest `pre_resume` curve, the median across points per size, and the worst curve (lowest out at $250k).
  - `sequential_out(curve, [x1, x2, …])` gives per-step increments from cumulative interpolation on the grid.
  - `estimate_cu(plan)` prints request counts and CU before any call, and stops above 2M.
- Tests first:
  - Grid amounts and slippage match the spike's formula.
  - Path independence: `out(x1) + [out(x1+x2) − out(x1)] = out(x1+x2)`, and the increments sum to `out(total)`.
  - Summary picks the right latest, median and worst curves (fixture).
  - A missing quoter gives NaN, not stalled.
  - The CU estimate is computed correctly, and the run refuses above 2M.

### P7: Position panel loader
- `data/positions.py` loads the spike's `snapshots/positions/*.csv`, but only files that have a JSON sidecar.
- Columns: `kind`, `closure_id`, `block`, `block_ts`, `target_time`, `px_<SYM>` (from the sidecar's `oracle_prices`, SPCX included), and per-token `coll_*_raw/_usd`, `coll_other_usd`, `debt_usdc`, `debt_usd`, `hf`.
- `latest(kind="freeze")` returns the snapshot with the latest `target_time`. No files are written.
- Tests first, on a 3-snapshot fixture:
  - frame shape and dtypes
  - `latest()` picks the newest snapshot of the kind
  - a CSV with no sidecar is ignored

### P8: Manifest and CLI
- `data/manifest.py`, per file:
  - rows, columns, sha256, the time range (the column per file is declared), sources and commit
  - the commit is kept while the sha256 is unchanged
- CLI commands:
  - `gg data build [--offline] [--only P2,…]`: dependency order, atomic writes, and a file is rewritten only if its bytes change.
  - `gg data check`:
    - schemas and manifest hashes
    - P2 `agree()` and the P3 F01 regression
    - every on-chain row has a block and timestamp
    - every address used is in the spike's `addresses.json` or `py/config/addresses.json` (new entries, such as price sources and pools, with source and status)
  - `gg schedule`: the next 5 closures in UTC and ET.
- Tests first:
  - Manifest hashing on a fixture.
  - Idempotent second build (fake builders in `tmp_path`): same bytes and mtimes.
  - `check` catches a tampered file.
  - `schedule` output with a fixed `now`.
- Finish:
  - `py/README.md`: build, the meaning of each table, the path-independence note, Deviations.
  - `CLAUDE.md`: repo map, commands, status.
  - `docs/CONTEXT.md`: new verified facts with block numbers.

## Diagnostic scripts (`py/scripts/diag_*.py`; print to stdout and to `py/data/raw/diag/`; each written and run before its builder)

| Script | Step | Prints |
|---|---|---|
| `diag_calendar.py` | P2 | Last cached Yahoo date and the fetched tail rows. Calendar-derived vs holiday-derived 2026 closures side by side, with mismatches. Checkpoints for the 3 test closures in UTC and ET. |
| `diag_signal_coverage.py` | P3 | Per ticker and resolution: first and last candle, closures lacking 5m/1h/4h at each checkpoint, and what would be fetched (offline). |
| `diag_oracle_reopen.py` | P4 | For 2026-11-27_30 (in S6) and 2026-10-02_05 (early): `getReserveSource` per token, `latestRoundData` at freeze−1, resume−1 and +3 h; every bisection probe (block, ts, `updatedAt`) for AAPLc; the result vs S6's `first_update_after_resume_min` and `reopen_jump`; CU used. |
| `diag_pool_slot0.py` | P5 | NVDAc and AAPLc at block 64,048,622 and at an early block (before the CLFactory): discovered pools, `token0/1`, on-chain decimals, raw `slot0` length (checks that the partial ABI decode works), `sqrtPriceX96`, derived price vs oracle price vs the $100-quote price. |
| `diag_path_independence.sh` | P6 | A1: Anvil fork at 64,048,622, NVDAc chosen venue: `out(x1+x2)`, `out(x1) + out(x2 \| after x1)`, relative difference; pass < 0.01 %. |
| `diag_depth_grid.py` | P6 | `eth_getCode` of every quoter at the earliest point and at launch. The 8-size grid for one token at block 64,048,622, compared with F01 `exit_depth_best.csv` at 50k/250k/1M (the same calls, so it should match exactly). Requests and CU. |

## Alchemy CU estimate for P4–P6 (cold caches)
- Basis:
  - CU per call (spike `config.CU`): `eth_call` 26, `eth_getBlockByNumber` 16.
  - 12 closures since launch (9-25 … 12-04_12-07) and 10 Wednesdays (9-30 … 12-02).
  - Measured anchor: F01 S4 used 22,604 CU for 14 (point, token) pairs, about 1,615 CU each.

| Step | Work | eth_calls | CU |
|---|---|---|---|
| P4 | 12 closures × (3 multicalls + 7 tokens × ~16 bisection probes) + block finding for ~36 timestamps | ~1,400 + ~700 headers | ~50k |
| P5 | slot0 multicall per (closure, checkpoint), ≤ 48, plus decimals/token0/1 for about 10 pools plus ~36 new timestamps. Venue choice is counted in P6. | ~80 + ~600 headers | ~15k |
| P6 | 34 points (12 `pre_resume` + 12 `post_open` + 10 Wednesdays) × 7 tokens = 238. Each: discover ~40 + choice ~8 + grid 7 ≈ 56 calls ≈ 1,650 CU. Wednesday block finding is ~3k. | ~13,300 | ~400k |
| **Total** | | **~15k requests** | **~465k CU** (0.5% of 100M/month; under the 2M per-run stop) |

- Wall time at the spike's 10 req/s: about 25 min cold.
- Warm reruns cost about 0 CU. Points already covered by the spike's cache are free: the S4 point 64,048,622, and the `pre_resume`/`post_open` blocks already in `at_ts`.
- The estimate is printed before every run and refuses above 2M.

## Verification (end to end, once)
1. `cd py && uv run pytest` passes offline (the conftest blocks the network).
2. `cd py && uv run gg data build`, then `uv run gg data check` passes, and a second build changes no file (`git status` stays clean).
3. The check reports the P3 regression: 408/408 pairs within 1e-12.
4. `cd research/spike && uv run pytest` passes, and `git diff main -- research/spike/src` is empty.
5. A grep finds no `eth_getLogs` in `py/` and no key in tracked files.
6. Then: `/tmp/pr-f02.md` once you confirm the build (not committed).
