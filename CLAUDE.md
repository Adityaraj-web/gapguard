# CLAUDE.md — Gapguard

## What this project is
Gapguard is a solo, open-source project by Adityaraj Paul: a weekend-gap risk layer for lending markets that accept tokenized US stocks as collateral (Aave V4 Equities Hub on Base, Morpho on Robinhood Chain). The equity oracles freeze from Friday 20:00 to Sunday 20:00 ET while lending stays open. Gapguard turns 24/7 weekend signals into an honest uncertainty band, a risk policy for new borrowing, and an orderly way to handle the liquidations that all trigger at reopen.

## Current phase: Phase 0 — Foundation
- F00 (repo setup) is done by hand. F01 (validation spike, `docs/specs/F01.md`) is the only feature approved for implementation.
- Architecture, chains, contracts, model, CRE workflows, frontend, and any repo layout outside `research/spike/` are NOT decided. Do not scaffold them.
- The feature roadmap beyond F01 is a draft; it is locked after the discussion phase. See `docs/DECISIONS.md`.

## Read before any task
1. `docs/CONTEXT.md` — verified, dated facts about the markets, oracles, signals and tooling.
2. `docs/DECISIONS.md` — locked decisions, open questions, draft roadmap.
3. The feature spec `docs/specs/F0X.md`.

## Feature workflow
- The owner creates the branch `f0X-<name>` and starts the session.
- Plan mode: read the spec, write the plan to `docs/specs/F0X-plan.md`, then stop for approval.
- Build mode: implement the approved plan tests-first.
- Update this file as part of every feature (Repo map, Commands, Status).
- Commit on the feature branch in small steps with clear messages and the default Co-Authored-By trailer.
- Never push, merge, rebase or switch to `main`. The owner reviews, merges with `--no-ff` and pushes.

## Engineering rules
- Tests first for pure logic. Network I/O sits behind a thin, cached layer and is never called from unit tests (use fixtures).
- Diagnostics before fixes: when something fails or looks wrong, write a small diagnostic script that prints the ground truth, then change code.
- Real data is ground truth: read on-chain values over RPC and record block number and timestamp. Never hardcode a value that can be read.
- Record every address or external constant with its source (URL or on-chain derivation).
- If a discovered fact contradicts `docs/CONTEXT.md` or a spec, record it under "Deviations" in the feature's report. Do not silently adapt.
- Keep verification lean: unit tests per module, one end-to-end run at the end, reuse caches instead of re-pulling data.

## Constraints
- Zero cost: free tiers only. Stop and report before using anything that needs payment. Pyth is trial-only, so it is optional.
- Machine: WSL Ubuntu 26.04, about 7.4 GB RAM available to WSL, no GPU.
- Secrets live only in `.env` (gitignored). Never print, log or commit keys. Never send mainnet transactions.
- Be polite to free APIs: rate-limit, retry with backoff, cache to disk.

## Repo map (keep updated)
    gapguard/
    ├── CLAUDE.md            this file
    ├── README.md            public-facing; leads with the problem
    ├── .env.example         required env vars (copy to .env)
    ├── docs/
    │   ├── CONTEXT.md       verified facts (dated, sourced)
    │   ├── DECISIONS.md     decision log and draft roadmap
    │   └── specs/           F0X.md specs and F0X-plan.md plans
    └── research/spike/      F01 validation spike (uv project "gapguard-spike")
        ├── REPORT.md        F01 results and the D-003 verdict
        ├── config/          addresses.json (every address with source/status), abi/
        ├── scripts/         diag_*.py ground-truth diagnostics, one per external dependency
        ├── src/spike/       timeutil, gaps, thresholds, decision, hl, aave_api, aave_chain, census,
        │                    chain/{rpc,multicall,blocks}, depth, oracle, rh_testnet, logprobe (only
        │                    eth_getLogs user), infra, snapshot, charts, report, steps, cli
        ├── tests/           unit tests + fixtures (no network)
        ├── data/            derived CSV/JSON (committed); data/raw/ (gitignored cache, per-address data)
        ├── data/snapshots/  S8 position snapshots, HIP-3 candles/books, Aave API views (committed)
        └── charts/          four PNGs

## Commands (keep updated)
All from `research/spike/` (env vars come from the repo-root `.env`):
- `uv sync` — install
- `uv run pytest` — unit tests (offline)
- `uv run spike all` — full F01 run (S1–S8, charts, REPORT.md); `uv run spike all --offline` reproduces S1, S2, S5 + report from cache
- `uv run spike <s1..s8|report>` — one step
- `uv run spike snapshot [--dry-run | --backfill-only | --collect-only] [--out DIR]` — S8 position snapshots; idempotent. Re-run after each closure (ideally within 3 days) and commit `data/snapshots/`
- `uv run python scripts/diag_<name>.py` — diagnostics (output in `data/raw/diag/`)

## Status (keep updated)
- 2026-12-04 — F00: repo created (github.com/Adityaraj-web/gapguard), context files being added. Next: F01 spec.
- 2026-12-04 — F01 built on `f01-validation-spike` (plan `docs/specs/F01-plan.md` + owner amendments). Full run done; REPORT verdict **DISCUSS** (pooled Pearson 0.617, n = 59 closures, 408 pairs; A(i), A(ii) false). 114 S8 snapshots committed. Awaiting owner review and merge. Open: CRE deploy access (requested, pending); re-run `uv run spike snapshot` within 3 days after each closure (next: 2026-12-04 → 12-07).
