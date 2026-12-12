# gapguard-spike (F01 validation spike)

Answers the F01 questions (`docs/specs/F01.md`) with real data and prints the pre-registered D-003 verdict in `REPORT.md`.
Plan: `docs/specs/F01-plan.md`.

## Setup
```bash
cd research/spike
uv sync
cp ../../.env.example ../../.env   # then fill BASE_RPC_URL, RH_TESTNET_RPC_URL, DEV_WALLET_ADDRESS
```
Env vars (read from the repo-root `.env`; never printed):
- `BASE_RPC_URL`: Base mainnet, archive-capable (Alchemy free plan)
- `RH_TESTNET_RPC_URL`: Robinhood Chain testnet RPC
- `DEV_WALLET_ADDRESS`: public address of the throwaway dev wallet (no keys anywhere)

## Commands
```bash
uv run pytest                                  # unit tests (never touch the network)
uv run spike all                               # S1, S3, S2, S4, S5, S6, S7, S8, then charts + REPORT.md
uv run spike all --offline                     # cache only: reproduces S1, S2, S5 and the report
uv run spike s3                                # one step (s1..s8, report)
uv run spike snapshot --dry-run                # list snapshot points (exists / NEW)
uv run spike snapshot [--backfill-only | --collect-only] [--out DIR]
uv run python scripts/diag_<name>.py           # ground-truth diagnostics, one per external dependency
```

## Cache behaviour
- Every HTTP response that can be cached (archive reads at fixed blocks, price history, schema) is stored under
  `data/raw/cache/` keyed by request hash. `--offline` serves only from cache; a miss raises `OfflineMiss`.
- Block headers and timestamp→block results: `data/raw/blocks/`. Aave API pages, per-user views and raw
  addresses: `data/raw/aave/` (gitignored; committed files carry only `position_key`).
- Politeness: ≤ 10 req/s on Alchemy, ≤ 2 req/s on the Aave API, ≤ 1 req/s on every public endpoint; backoff on 429/5xx.

## Snapshot command (S8)
`uv run spike snapshot` backfills a position snapshot (archive `eth_call` via Multicall3) for every closure boundary
(freeze, pre_resume, post_resume, post_open) and every day at 21:00 UTC since launch, then captures the
off-chain data that expires: HIP-3 1m/5m candles inside closure windows (the API keeps only the last 5000
candles: ~3.5 days at 1m, ~17 days at 5m), the HIP-3 order book when run inside a closure window, and the Aave
API's own view for the day. It is idempotent: existing points are skipped, so a second run writes nothing.
It prints an Alchemy CU estimate first and stops if a run would exceed 2M CU.

Closures come from the committed py calendar, `py/data/closures.csv` ∪ `py/schedule/closures_upcoming.json`
(D-024), not from the Yahoo cache. This means the current closure's points appear as soon as each boundary has
passed (freeze Fri 20:00 ET, pre_resume Sun 19:55, post_resume Sun 21:00, post_open Mon 10:30). The run prints the
source line (`closures: N from closures.csv ∪ schedule …`). It fails, naming the fix, if a py file is missing, if the
files leave an uncovered weekend since launch, or if the schedule has run out (it ends 2027-12-31: extend
`schedule_end` in `py/config/params.json` and run `uv run gg data build`).

Re-run it after any closure (ideally within 3 days, for 1m candles) and commit the new files under
`data/snapshots/`. Skipping a run loses only candle detail and order books, never positions.

## Layout
    config/addresses.json   every address: {address, chain, source, verified_block, status}
    config/abi/spoke.json   Sourcify-verified SpokeInstance ABI subset
    scripts/diag_*.py       diagnostics
    src/spike/              timeutil, gaps, thresholds, decision, hl, aave_api, aave_chain, census,
                            chain/{rpc,multicall,blocks}, depth, oracle, rh_testnet, logprobe, infra,
                            snapshot, charts, report, steps, cli
    tests/                  unit tests + fixtures
    data/                   derived CSV/JSON (committed); data/raw/ (gitignored)
    data/snapshots/         positions/, hip3/, hip3_book/, api/ (committed)
    charts/                 four PNGs
    REPORT.md
