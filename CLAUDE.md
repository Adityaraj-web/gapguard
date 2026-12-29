# CLAUDE.md — Gapguard

## What this project is
Gapguard is a solo, open-source project by Adityaraj Paul: a weekend-gap risk layer for lending markets that accept tokenized US stocks as collateral (Aave V4 Equities Hub on Base, Morpho on Robinhood Chain). The equity oracles freeze from Friday 20:00 to Sunday 20:00 ET while lending stays open. Gapguard turns 24/7 weekend signals into an honest uncertainty band, a risk policy for new borrowing, and an orderly way to handle the liquidations that all trigger at reopen.

## Current phase: Phase 2: built, launch pending
- F00 to F11 are built (F11: D-029). The owner launches. The demo-video script and X thread are postponed (O-19).
- The roadmap and every open decision are locked in `docs/DECISIONS.md`. Specs F02–F11 are in `docs/specs/`.
- Work left: the open items in `docs/DECISIONS.md` and the weekly routine. New work gets its own branch.
- Build one feature at a time, in order. Only the feature whose branch is checked out is approved for implementation. Do not scaffold folders or code that belong to a later feature.

## Read before any task
1. `docs/CONTEXT.md` — verified, dated facts about the markets, oracles, signals and tooling.
2. `docs/DECISIONS.md` — locked decisions and the locked roadmap.
3. The feature spec `docs/specs/F0X.md`.

## Feature workflow
- The owner creates the branch named in the spec (`f0X-<name>` or `f1X-<name>`) and starts the session.
- Plan mode: read the spec, write the plan to `docs/specs/F0X-plan.md` (or `F1X-plan.md`), then stop for approval.
- Build mode: implement the approved plan tests-first.
- Update this file as part of every feature (Repo map, Commands, Status).
- Commit on the feature branch in small steps with clear messages and the default Co-Authored-By trailer.
- When the owner confirms the build, write the PR description to `/tmp/pr-f0X.md` (or `/tmp/pr-f1X.md`). Do not commit it.
- Never push, merge, rebase or switch to `main`. The owner reviews, merges with `--no-ff` and pushes.

## Engineering rules
- Tests first for pure logic. Network I/O sits behind a thin, cached layer and is never called from unit tests (use fixtures).
- Diagnostics before fixes: when something fails or looks wrong, write a small diagnostic script that prints the ground truth, then change code.
- Real data is ground truth: read on-chain values over RPC and record block number and timestamp. Never hardcode a value that can be read.
- Record every address or external constant with its source (URL or on-chain derivation).
- If a discovered fact contradicts `docs/CONTEXT.md` or a spec, record it under "Deviations" in the feature's report. Do not silently adapt.
- Keep verification lean: unit tests per module, one end-to-end run at the end, reuse caches instead of re-pulling data.
- Run all four suites before every commit: forge (`forge test`), bun (`bun test`), py (`uv run pytest`) and web
  (`npm test`, `npm run build`, `npm run test:out`); spike too when it is touched. Put the counts in the commit message.

## Constraints
- Zero cost: free tiers only. Stop and report before using anything that needs payment. Pyth is trial-only, so it is optional.
- Machine: WSL Ubuntu 26.04, about 7.4 GB RAM available to WSL, no GPU.
- Secrets live only in `.env` (gitignored). Never print, log or commit keys. Never send mainnet transactions.
- Testnet (D-019): run tests, Anvil and dry-run simulations only. Never broadcast to a testnet yourself; list the commands for the owner to run.
- Be polite to free APIs: rate-limit, retry with backoff, cache to disk.

## Repo map (keep updated)
    gapguard/
    ├── CLAUDE.md            this file
    ├── README.md            public-facing: both sides of the F08 result, how it works, run order for a fresh clone
    ├── LICENSE, NOTICE.md   MIT; NOTICE lists the eight files derived from Aave V4 (text in LICENSES/aave-v4-BUSL.txt)
    ├── .env.example         required env vars (copy to .env)
    ├── deployments/         F09: robinhood-testnet.json + wallets.robinhood-testnet.json (owner-written, public only);
    │                        local*/test-*/*.seed.json gitignored
    ├── docs/
    │   ├── ARCHITECTURE.md, INTEGRATIONS.md, LIMITATIONS.md   F11, public-facing
    │   ├── numbers.json     F11: source file and field of every number in README and the three documents above
    │   ├── DEMO.md          F09 demo: scenarios, selection rule, dry-run results, budget, owner testnet runbook
    │   ├── notes/           aave-v4-liquidation.md (F05: formulas with source lines, D1–D3, parity result),
    │   │                    opening-cross.md (F06: mechanism, timeline, Lesson 2, reopen gate, caps)
    │   ├── CONTEXT.md       verified facts (dated, sourced)
    │   ├── DECISIONS.md     decision log and draft roadmap
    │   └── specs/           F0X.md specs and F0X-plan.md plans
    ├── py/                  F02 data pipeline (uv project "gapguard", CLI `gg`; path dependency on research/spike)
    │   ├── README.md        build, tables, path-independence note, Deviations
    │   ├── config/          holidays.json (NYSE, by hand), params.json, addresses.json (derived on-chain)
    │   ├── src/gapguard/    paths, io (layered cache over the spike), util, build (Ctx), cli,
    │   │                    data/{closures, prices, signals, oracle_reopen, dex, depth, positions, manifest},
    │   │                    model/{dataset, conformal, band (compute: the single band implementation), fit,
    │   │                    evaluate (LOCO + M3 rules), analysis (report-only A/A2/B), vectors, report}  (F03),
    │   │                    replay/{aavemath (int LiquidationMath port), cross (ref_cross wrapper, settlement), depth
    │   │                    (curves, pools, pool-arbitrage bids), bands (LOCO params, risk mode), inputs (snapshots as
    │   │                    integers, pins, HF check, D1), engine (both worlds, M1–M6), run (grid, run ids), report,
    │   │                    check, synthetic (test/timing fixtures)}  (F08),
    │   │                    demo/{scenario, book, bids (18-dec F08 pool bids), predict, select, build, summary, params,
    │   │                    chain (guards, RPC, ABI), steps (forge/CRE/sends, hash accounting), wconfig, observe,
    │   │                    compare, invariants, gas, l1 (L1 posting gas), budget, runner, cli}  (F09, `gg demo`)
    │   │                    docscheck/{tokens, sources, links, launch, run}  (F11, `gg docs check`)
    │   ├── demo/            scenarios/{2020-03-13, 2025-04-04, 2026-11-20}.json + selection.csv; runs/anvil/<scenario>/
    │   │                    (prediction, observed, compare, invariants, gas, txs, window, summary.md), runs/anvil/deploy,
    │   │                    budget.json, calldata.json; runs/testnet/ (budget.json from `budget --live`; deploy/, fund/ and <scenario>/ transcripts of the owner's runs)  (F09);
    │   │                    runs/f10/anvil-rehearsal-2025-04-04/ (option-A rehearsal: run files + outside_bid.json, deploy/),
    │   │                    runs/testnet/f10-acceptance-2025-04-04/ (window 90000006: run files, budget.json, cre-config-demo.json)  (F10)
    │   ├── scripts/         diag_*.py (incl. diag_f08_timing.py: grid runtime on synthetic books) and diag_path_independence.sh (+ path_independence/ Foundry helper, local fork only),
    │   │                    ref_cross.py (F06: independent Fraction reference for the opening cross, test-only)
    │   ├── tests/           unit tests + fixtures (no network)
    │   ├── params/          band_params.json, band_vectors.json (F03, committed; F07/F04 consume)
    │   ├── results/f08/     REPORT.md, headline.json, summary.json, runs/<run_id>.csv, check.json, collateral_off.csv, charts/
    │   ├── results/f03/     REPORT.md, runs.jsonl (append-only run history), charts/, metrics.csv, loco_pairs.csv, fallback_all.csv, fit/decisions/analysis.json
    │   ├── data/            closures, gaps (F03 M0), signals, oracle_reopen, dex_weekend, depth, depth_summary CSVs, manifest.json
    │   │                    (committed); data/raw/ (gitignored cache, diag output)
    │   └── schedule/        closures_upcoming.json (2026-12-01 → 2027-12-31)
    ├── contracts/           F04/F05/F06 Foundry project (solc 0.8.39, evm prague, OZ v5.7.0 + forge-std v1.17.0 submodules);
    │                        F09 dry runs write broadcast-dry/ and cache-dry/ (gitignored), testnet runs broadcast/ and cache/
    │   ├── README.md        diagnostics, phases, report encoding, F05 market, F06 cross + gas, coverage, parity,
    │   │                    Deviations (F04, F05, F06)
    │   ├── src/             cre/{IReceiver, ReportReceiver}, BandRegistry, GapguardOracle, ReplayFeed,
    │   │                    market/{LiquidationMath (Aave V4 port), GapguardMarket}, cross/{CrossMath, OpeningCross,
    │   │                    CrossKeeper (CRE kinds 2, 3)}, mocks/MockUSDC,
    │   │                    interfaces/{AggregatorV3Interface, IBandRegistry, IGapguardOracle, IGapguardMarket,
    │   │                    ICrossVenue, IOpeningCross}, lib/Types
    │   ├── test/            *.t.sol (unit + fuzz), cre/F07Fixtures.t.sol, cross/KeeperReportGas.t.sol (F07), market/ (+ utils/{MarketFixture, AaveParams, MockCrossVenue}),
    │   │                    cross/ (CrossMath, OpeningCross, CrossKeeper, e2e, CrossVectors, CrossGas, ReopenGate.diag;
    │   │                    utils/{CrossFixture, HookUSDC}),
    │   │                    invariant/ (MarketHandler, MarketInvariants, CrossHandler, CrossInvariants), fork/ (Base fork: CoinbaseFeed, ForkMechanics,
    │   │                    AaveLiquidationParity, utils/{AaveV4, CaseReplay}), utils/{Reports, Schedule, LiquidationPath},
    │   │                    mocks/, vectors/{liquidation.json (F08), cross.json (F06 → F08)}, fixtures/ (band report, F07 enlist/clear
    │   │                    reports, windows_58.hex, f07_reports.json, aave_liquidations.json,
    │   │                    aave_cases/<tx>.json: replay fixture, no borrower addresses)
    │   └── script/          fork_parity.sh (read-only Base fork runner, chain 8453 only), diag/ForwarderDirectory.md,
    │                        F09: Deploy, Schedule (live → shadow registry only, demo), Seed, Fund, Demo .s.sol,
    │                        DemoBase.sol (shared base; chain guard 31337/46630 only), config/{31337,46630,market}.json (generated by `gg demo params`)
    ├── cre/                 F07 CRE TypeScript workflow (Bun; README.md: runbook, guards, gas, dry-run results, Deviations)
    │   ├── project.yaml     targets demo / shadow / local (RPCs only as ${VAR}); .env.example (names only; cre/.env gitignored)
    │   ├── scripts/         run.sh (owner entry point, --broadcast guards), local-fixture.sh (Anvil 127.0.0.1 only)
    │   └── gapguard-workflow/  main.ts (CRE adapter), handlers/{dispatch, band, keeper, selftest},
    │                        lib/{bandmath (F03 float64 port), report, schedule, chain (Multicall3, budget), config,
    │                        dex, hip3, isotime, abi, chains}, generated/ (sync.ts output, committed),
    │                        config/{demo, shadow}.json, scripts/sync.ts, test/ (bun, offline; fixtures/dex_slot0.json)
    ├── web/                 F10 static Next.js export (npm; next 16.5.3, react 19.3.1, viem 2.58.10, Tailwind 4.3.5,
    │                        vitest 5.1.2, TS 5.9.3, exact pins + package-lock.json); README.md: commands, Lighthouse, Vercel
    │   ├── scripts/         sync.ts (copies ABIs, deployments, headline, M3 CSV, shadow assets, simulator and timeline data →
    │   │                    src/generated; --check), ints.ts (JSON integers read as text, exact above 2^53),
    │   │                    serve.sh (out/ on 127.0.0.1:3000), diag-toolchain.sh, figures.ts (public/architecture.svg),
    │   │                    hex-candidates.ts (32-byte hex in out/, for the A9 allowlist)
    │   ├── src/app/         / (headline, scorecard, M3 chart), simulator/ and timeline/ (F10b: static, no chain), weekend/, market/,
    │   │                    cross/ (+ BidForm), method/; fonts.ts
    │   ├── src/lib/         format, headline(-schema), scorecard, m3, schedule, gapstrip, cross (bigint CrossMath port),
    │   │                    crossview, position, state, reads, chain, poller, wallet (EIP-6963), bid (46630 + A10 guards),
    │   │                    architecture, simulator + simtypes (F10b: runCross, compare, entry rules, state; pure),
    │   │                    timeline (F10b: the 86 transactions of window 90000006 in eleven steps)
    │   ├── src/components/  note/{Masthead, GapStrip, Noted}, BandFigure, Live, M3Chart, Md, Num, PriceLanes, TxLink;
    │   │                    src/hooks/usePoll
    │   ├── src/config/      chain.ts (46630, public RPC + source, explorer, Multicall3; no env), links.ts (chain id,
    │   │                    explorer and repo links without viem, for static pages)
    │   ├── src/generated/   sync.ts output (committed; Vercel reads only web/), MANIFEST.json
    │   ├── src/fonts/       Adobe Source Serif 4 / Sans 3 / Code Pro subsets (woff2, OFL licences, subset command)
    │   ├── public/          architecture.svg (for F11)
    │   └── test/            unit/ (offline; simulator-exact = F10b's exactness gate, boundaries = no chain code on static
    │                        pages), out/ (post-build: headline, /simulator, /timeline, secret scan, hex-allowlist.json),
    │                        anvil/ (opt-in, 127.0.0.1:8545 only), screens/ (design-pass screenshots)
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
From `py/` (env vars come from the repo-root `.env`):
- `uv sync` · `uv run pytest` (offline)
- `uv run gg data build [--offline] [--only P2,P4,P3,P5,P6,P7,P8]` — idempotent; CU only on cache misses
- `uv run gg data check` — schemas, manifest hashes, on-chain block/ts, P2 agreement, P3 F01 regression, addresses
- `uv run gg schedule [--now ISO] [-n 5]` — next closures in UTC and ET
- `uv run gg model fit && uv run gg model eval && uv run gg model vectors && uv run gg model report` — F03, offline,
  deterministic (a rerun changes no byte); each refuses if `data/manifest.json` hashes don't match
- `uv run gg data check` prints closures whose d_next session is still open as "P2 pending" (not a failure)
- `uv run gg replay check` (F08: HF ground truth on all 13 freeze snapshots + D1, real-weekend prices, B7 depth,
  curve checks → `results/f08/check.json`, `collateral_off.csv`) · `uv run gg replay run [--positions all3]
  [--depth median|worst|qty] [--order random] [--m 1,2,4]` (no flags = the full pre-registered grid, ~75 s, offline,
  byte-identical reruns; refuses unless the manifest sha equals the F08 pin) · `uv run gg replay report`
  (REPORT.md, headline.json, charts) · `uv run python scripts/diag_f08_timing.py` (synthetic full-size timing)
- `uv run gg docs check [--external]` (F11, offline): numbers of README, ARCHITECTURE, INTEGRATIONS and LIMITATIONS against
  `docs/numbers.json`, plus their links; rewording a sentence with a number means updating its entry. `--external` also
  requests each outside URL once (by hand only)
- F09 demo (`docs/DEMO.md`): `uv run gg demo params [--check]` · `gg demo select` · `gg demo predict --scenario <id>`
  (offline) · `gg demo summary --dry-run --scenario <id>` (re-render offline) · `gg demo budget` (offline → runs/anvil)
  · Anvil only (needs
  `cre/scripts/local-fixture.sh start`): `gg demo deploy|verify|run --scenario <id>|reset --dry-run` (forge script
  and sends to 127.0.0.1 only; the tip is one read-only `eth_gasPrice` on 46630) · `gg demo budget --live`
  (read-only on 46630 → runs/testnet/budget.json). Every `--chain 46630` command and `gg demo wallets` are the owner's, in the owner's terminal.
- F09 diagnostics (read-only on 46630): `uv run python scripts/diag_f09_{faucet_tokens,forwarder,gas,explorer}.py`,
  `scripts/diag_f09_l1gas.py [--block N]` (L1 gas per dry-run transaction + ArbOS/ArbGasInfo facts)
- F10 diagnostics (read-only, no key, no .env): `uv run python scripts/diag_f10_public_rpc.py` (public RPC
  `rpc.testnet.chain.robinhood.com`: chain id, CORS, batch, getLogs range, state-history depth, latency, rate limit,
  lag, code at the 9 addresses, demo and shadow windows, borrowers) · from the repo root `bash web/scripts/diag-toolchain.sh`
  (node/npm/bun, `.ts` support, npm latest versions, headless Chromium for Lighthouse, ABI errors)
- F10b diagnostic (read-only on 46630, no key; ~1 min): `uv run python scripts/diag_f10b_tx_times.py` → block times, clears
  per asset and constants in `demo/runs/testnet/f10-acceptance-2025-04-04/tx_times.json`; writes nothing on any difference
- `uv run python scripts/diag_cre_forwarder.py` (F04 D1 gate + D3) · `uv run python scripts/diag_rh_evm.py` (F04 D2); both read-only on 46630
- `uv run python scripts/diag_<name>.py` (incl. `diag_pending_closure.py [--now ISO]`), `scripts/diag_path_independence.sh` (Anvil, local fork, chain id 31337 only)

From `contracts/` (after `git submodule update --init contracts/lib/forge-std contracts/lib/openzeppelin-contracts`):
- `forge build` · `forge test` (offline; excludes `test/fork/**`) · `forge coverage --no-match-path "test/fork/**" --report summary`
- Fork test (Base, env var `BASE_RPC_URL` from the repo-root `.env`, never printed):
  `set -a && . ../.env && set +a && script/fork_parity.sh` (F05; read-only, chain 8453 only)
  - Step 1 is the plain fork command, `FOUNDRY_PROFILE=fork forge test -vv`. It still works on its own for F04's fork
    test, but it does not run the per-case Aave replay and parity tests, and says so in one line.
  - Step 2 runs one CLI fork per Aave case: `--network base --fork-url … --fork-block-number N-1`.
  - It exits non-zero unless F04's fork test passed and every selected case, minus `tierAExcluded`, ran and passed.
- Vectors (F05): `GG_WRITE_VECTORS=1 forge test --match-contract LiquidationVectors` rewrites `test/vectors/liquidation.json`;
  plain `forge test` requires byte equality.
- Vectors (F06): `GG_WRITE_VECTORS=1 forge test --match-contract CrossVectors` rewrites `test/vectors/cross.json` (same rule);
  `cd ../py && uv run pytest tests/test_cross_ref.py` recomputes every case with the Fraction reference.
- Gas (F06): `forge test --match-contract CrossGas -vv` · invariant path stats: `forge test --match-contract CrossInvariants -vv`
- Aave diagnostics (F05, read-only on Base): `cd py && uv run python scripts/diag_aave_v4_source.py` (D1),
  `scripts/diag_aave_liquidation.py --block 65944386` (D2), `scripts/diag_aave_liquidations.py` (replay fixture).
- No broadcasts: Claude Code runs tests and dry runs only (D-019).

From `cre/gapguard-workflow/` (Bun ≥ 1.2.21 at `~/.bun/bin`; `cre login` for simulate):
- `bun install` · `bun test` (offline) · `bun run typecheck` · `bun run sync [--check]` (after `forge build`)
From `cre/` (see `cre/README.md`):
- `scripts/run.sh <demo|shadow|local> <cron|clear|now|at <unix>|selftest>` — dry run; `selftest` prints `selftest 85/85 28/28`
- `--broadcast` only by the owner (D-019); run.sh refuses local, selftest, any write chain but 46630, and shadow without a receiver
- `scripts/local-fixture.sh start|deploy|warp|push|deliver|stop` — Anvil fork of 46630 on 127.0.0.1, unlocked dev accounts
- F07 diagnostics (read-only): `cd py && uv run python scripts/diag_rh_cre_reads.py` (G8/G9), `scripts/diag_cre_dex_fixture.py` (T-D1)

From `web/` (Node 22, npm; see `web/README.md`):
- `npm ci` · `npm run typecheck` · `npm test` (unit, offline) · `npm run build` (next build → `out/`) ·
  `npm run test:out` (after build: headline numbers, full statement = REPORT.md line 7, secret scan, hex allowlist)
- After changing contracts, deployments or F08 results: `cd contracts && forge build`, then `cd web && npm run sync -- --check`
  (`npm run sync` rewrites `src/generated/`; commit it)
- `npm run serve` (out/ on http://127.0.0.1:3000) · Lighthouse on `/`: the command in `web/README.md` (headless
  Playwright Chromium via `CHROME_PATH`, explicit `--user-data-dir`)
- Opt-in, Anvil only (after `cre/scripts/local-fixture.sh start` + `deploy`): `npm run test:anvil` · `npm run rehearse:anvil`
  (F10-plan A1)
- F10 diagnostics: see the F10 line under `py/` (`diag_f10_public_rpc.py`, `web/scripts/diag-toolchain.sh`)
- Env-leak check, **owner only** (it reads `.env` and `cre/.env`; `cre/.env` is off limits to Claude Code): after
  `npm run build`, `cd py && uv run python scripts/diag_f10_env_leak.py` (offline; prints PASS/FAIL and counts, never a
  value; allows only root `.env` `DEV_WALLET_ADDRESS` by name, D-027)

From `research/spike/`:
- `uv sync` — install
- `uv run pytest` — unit tests (offline)
- `uv run spike all` — full F01 run (S1–S8, charts, REPORT.md); `uv run spike all --offline` reproduces S1, S2, S5 + report from cache
- `uv run spike <s1..s8|report>` — one step
- `uv run spike snapshot [--dry-run | --backfill-only | --collect-only] [--out DIR]` — S8 position snapshots; idempotent. Re-run after each closure (ideally within 3 days) and commit `data/snapshots/`. Closures come from the committed `py/data/closures.csv` ∪ `py/schedule/closures_upcoming.json` (D-024), not Yahoo
- `uv run python scripts/diag_<name>.py` — diagnostics (output in `data/raw/diag/`)

## Weekly routine (after each closure, ideally within 3 days)
1. `cd research/spike && uv run spike snapshot` → commit `data(spike): …`
2. `cd py && uv run gg data build` → data commit
3. `uv run gg model fit && uv run gg model eval && uv run gg model vectors && uv run gg model report`
   → "chore(f03): refit on data manifest <sha8>"
4. `cd cre/gapguard-workflow && bun run sync --check`. If out of sync: `forge build` in `contracts/`, then
   `bun run sync`, `bun test`, and commit as `chore(cre): …` (B9, F08).
F08's results stay pinned to manifest `1dc48c30…`; a later manifest needs a labelled re-run (F08-plan §1).

## Status (keep updated)
- 2026-12-04 — F00: repo created (github.com/Adityaraj-web/gapguard), context files being added. Next: F01 spec.
- 2026-12-04 — F01 built on `f01-validation-spike` (plan `docs/specs/F01-plan.md` + owner amendments). Full run done; REPORT verdict **DISCUSS** (pooled Pearson 0.617, n = 59 closures, 408 pairs; A(i), A(ii) false). 114 S8 snapshots committed. Awaiting owner review and merge. Open: CRE deploy access (requested, pending); re-run `uv run spike snapshot` within 3 days after each closure (next: 2026-12-04 → 12-07).
- 2026-12-06 — F02 built on `f02-data-pipeline` (plan `docs/specs/F02-plan.md` + amendments A1–A4). P1–P8 done: 651 closures, signals (1,604 rows, F01 regression 408/408), oracle reopen (11 closures; first update 0.30–0.92 min after resume, which supersedes F01 S6's 0–47 min), DEX weekend prices, depth panel (32 points × 7 tokens × 8 sizes), path independence PASS on Anvil. Awaiting owner review. Pending: closure 2026-12-04_07 (first Nasdaq 23/5 weekend). After Mon 2026-12-07 10:30 ET, run `uv run spike snapshot` (spike) and then `uv run gg data build` (py), and record the 23/5 resume time in CONTEXT.
- 2026-12-06 — F03 built on `f03-band-model` (plan `docs/specs/F03-plan.md` + amendments A1–A3). M0 adds `py/data/gaps.csv` (all closures). M3 rules applied as written: rule 4 keeps pooled β; rule 1 fails at every checkpoint (signal band covers ≥ 93% of g but is not ≥ 10% narrower than the fallback), so the **fallback band ships everywhere** with w = 1.052 (mid 1.022); fallback LOCO 95.0% over 651 closures. Analysis A: the g-calibrated band covers 98.7% of j at 2.15× j's 95% range (input to O-11, no recommendation). 85 vectors + 28 selection cases. Awaiting owner review. Pending: after Mon 2026-12-07 10:30 ET, `uv run spike snapshot` + `uv run gg data build` (separate data commits), then rerun the four `gg model` commands and commit "chore(f03): refit on data manifest <sha8>".
- 2026-12-07 — fix on `fix-pending-closure` (README D5): a Monday rebuild before 16:00 ET no longer writes NaN-g rows. P3 marks the closure `awaiting_g` in the manifest, `gg data check` reports it as pending, the model loader drops NaN per analysis (counts in analysis.json/REPORT), and online builds refetch the last 7 days of the Yahoo tail, logging revisions. No data/params/results regenerated on this branch. After merge and after Mon 2026-12-07 16:00 ET: `uv run gg data build` (data commit), then the four `gg model` commands ("chore(f03): refit on data manifest <sha8>").
- 2026-12-07 — F04 built on `f04-band-registry` (plan `docs/specs/F04-plan.md` + owner amendments A1–A4). Docs: D-020 (band target stays g, was O-11), the F04 `fallbackLo` invariant amended, F03 run history in `py/results/f03/runs.jsonl`. D1 GATE PASS: MockKeystoneForwarder and KeystoneForwarder have code on 46630; selector 2032988798112970440; evm prague (osaka also accepted). 87 unit and fuzz tests pass; Base fork at block 65,944,386: GapguardOracle = Coinbase source = AaveOracle = 41403960322 for TSLAc. Awaiting owner review.
- 2026-12-08 — F05 built on `f05-market-risk-mode` (plan `docs/specs/F05-plan.md` §8 Q1–Q8 + amendments; D-021). D1: hub impl verified by local recompile (STRONG PASS). Parity HARD GATE on Base forks, exact 0 wei: Tier A 11 real liquidations 242/242, Tier B 228/228 (+ dust scenario 19/19); MustNotLeaveDust and collateral dust unreachable on the fork, covered by L1 and the vectors. Replay detector counts out-of-gas halts; `0x469c7aa5` restored. GapguardMarket (risk mode, Aave-mirror liquidation, UseOpeningCross, enlist/settle, bad debt), invariants I1–I5, 155 vectors for F08. Awaiting owner review; PR text after confirmation.
- 2026-12-10 — F06 built on `f06-opening-cross` (plan `docs/specs/F06-plan.md` §7–§8, D-022 amends D-016). OpeningCross (uniform-price batch, first-band floor, clearing reserve max(floor, P/maxBonus), reopen gate via feed `updatedAt ≥ resumeAt`, expiry, dust sweep), CrossKeeper (kinds 2, 3), additive `BandRegistry.firstBandFor` (F04; fork_parity still exit 0). Invariants X1–X5 + F05 I1–I5 with the real venue; 47 cross vectors matched exactly by `py/scripts/ref_cross.py`; F05 vectors byte-identical. Awaiting owner review; PR text after confirmation.
- 2026-12-10 — F07 built on `f07-cre-workflow` (plan `docs/specs/F07-plan.md` §8 + amendments; D-023). Gates G0–G10 pass (no key needed for dry runs). Float64 band port: 85/85 + 28/28 in `bun test` and `selftest 85/85 28/28` inside WASM (HARD GATE). Band handler (Multicall3, window = bundle, replay pre-check, fail closed per asset), keeper (ENLIST in batches of 20, CLEAR + settle, C-8), crons :05/:52 + HTTP `at`, shadow logs only (no receiver until F09). 230 bun tests; forge 290 (274 + 16), vectors byte-identical, `src/` comment-only change (C-9). Full local cycle on an Anvil fork: band → enlist → clear delivered. Deviation: all reads at `latest` (finality lag 46630 ≈ 22 min). Awaiting owner review.
- 2026-12-13 — fix on `fix-snapshot-calendar` (D-024, deviation from D-014): `spike snapshot` took its closures from the stale Yahoo cache (ending 2026-12-03), so 2026-12-04_07 and 2026-12-11_14 had no closure points. S8 now reads `py/data/closures.csv` ∪ `py/schedule/closures_upcoming.json`, with agreement, coverage-since-launch and schedule-expiry guards. Spike tests 71 → 84; py 478 unchanged. Dry run 2026-12-12T22:46Z: 11 pending (12-04_07 × 4, 12-11_14 freeze, 6 daily). S6/S3 unchanged (F01 one-shot). Owner runs the real snapshot in Tuesday's routine.
- 2026-12-15 — F08 built on `f08-replay-backtest` (plan `docs/specs/F08-plan.md`, Q1–Q18, B1–B9; checkpoint answers D1–D4; D-025). Integer ports match 155/155 liquidation and 47/47 cross vectors. HF check passes on all 13 freeze snapshots after D1 (62 positions with not-enabled collateral inferred, `collateral_off.csv`). Full grid offline in ~75 s, byte-identical reruns. Labelled historical replay, primary run `c037b1e82e18`: stuck at resume $0 (status quo) vs $101,215 (Gapguard; 19 floor-blocked crosses in 7 closures), unresolved and bad debt $0 in both, borrower cost $8,036 vs $5,278, M5 $448,206 per weekend; Gapguard is not better on M2a. py tests 478 → 830; spike 84 unchanged; no contract or CRE change. Awaiting owner review.
- 2026-12-16 — F09 built on `f09-testnet-deploy` (plan `docs/specs/F09-plan.md`, E1–E11, Q1–Q18, F1–F5; D-026; O-12 opened, handled by option A: D-022 unchanged, no contract change). Diagnostics D1–D4 (faucet tokens plain ERC-20, MockForwarder permissionless and swallows receiver reverts, gas 0.01 gwei, Blockscout explorer). Scripts, `gg demo` and three scenarios (2020-03-13 floor-blocked, 2025-04-04 selected clearing path, 2026-11-20 real reopen). Anvil dry runs EXACT against the F08 predictor (152 / 136 / 80 fields; invariants 14/14, 20/20, 21/21); budget 0.00142 ETH of the deployer's 0.02 at an L1 price of 0. Tests: forge 301, bun 233, py 898, spike 84. Pending: the owner's testnet runs (`docs/DEMO.md` runbook), then the PR text.
- 2026-12-16 — F09 fix (owner-found): every 46630 transaction also pays L1 (Sepolia) posting gas, whose price moves (0 most of the time; spike to 85.69 gwei/byte for ≈ 1.9 h). Budget and preflight now price each transaction as Anvil execution + live L1 gas of its committed calldata (`py/demo/runs/anvil/calldata.json`, NodeInterface 0xC8); `gg demo budget --live` writes `py/demo/runs/testnet/budget.json` (the Anvil one is untouched). Need 0.00142 / 0.0175 / 0.0303 ETH at L1 price 0 / owner's block / peak; deployer holds 0.03. The 32M cap is L2 execution only (CONTEXT). py 898 → 902. Testnet runs still pending.
- 2026-12-16 — F09 fix: gas limits we set ourselves follow (execution + live L1 gas) × 1.3 (over-borrow evidence, was 400,000 fixed); CRE band gasLimit 5M → 10M in demo.json and shadow.json (peak: demo 5.50M, shadow 7.63M). At the L1 peak, ENLIST ≥ 16 users and worst-case CLEAR can exceed CRE's 10M (unchanged, `cre/README.md`). Tests: bun 233 → 234, py 902 → 907.
- 2026-12-16 — F09 fix (owner's testnet deploy crashed before sending): `Exec.accounts` was keyed lowercase while the runner passes checksummed senders → KeyError in `forge_args`. Every address-keyed lookup now goes through one form (`steps.akey`), and a sender without a keystore fails with `MissingAccount` naming its role. Dry runs write forge files to `contracts/broadcast-dry/` and `contracts/cache-dry/` (`FOUNDRY_BROADCAST`, `FOUNDRY_CACHE_PATH`); `--chain 46630` refuses to start while `contracts/{broadcast,cache}/*/46630` holds a non-testnet run. `budget --live` uses each wallet's eth_getBalance. py 907 → 917. Owner moves the old dry-run folders by hand (DEMO.md runbook 7a).
- 2026-12-16 — F09 fix (owner's deploy reverted in simulation: "Guard: network robinhood-testnet needs chain 46630"): testnet forge calls had no --rpc-url (the runner passed a "$RH_TESTNET_RPC_URL" placeholder and relied on ETH_RPC_URL in the env, which forge script 1.8.7 does not read), so forge simulated on its in-memory chain 31337; the over-borrow cast send had the same gap. Every testnet forge and cast argv now carries --rpc-url <RH_TESTNET_RPC_URL> --chain 46630; start refused if the URL is empty or eth_chainId ≠ 46630; forge/cast errors redact the URL. py 917 → 922.
- 2026-12-17 — F09 fix: the testnet run 2020-03-13 wrote band reports with gasLimit 5M although 9ce36af set 10M: `gg demo run` regenerates `cre/gapguard-workflow/config/demo.json` per run from `wconfig.GAS_LIMIT` (band 5M); the workflow reads `gasLimit.band` only from that file. GAS_LIMIT band → 10M; py test builds the exact config the testnet runner writes. bun shadow tests updated for the wired shadow receiver (4d11181). Fund transcript `py/demo/runs/testnet/fund/` from forge's broadcast receipts (`scripts/record_f09_fund.py`). py 924, bun 235.
- 2026-12-17 — F09 fix (owner's testnet run 2026-11-20 stopped at the first CRE band write, "have 199888420000000 want 200000000000000"; window 90000003 abandoned after reset, anchors, seed and schedule, 57 tx, 0.000048 ETH): the node checks gasLimit × maxFeePerGas upfront, and the CRE CLI sets gasLimit = the config's 10M and maxFee = 2 × base fee (go-ethereum bind). Preflight now checks gas limit × live maxFee for every sender (CRE: the written config's gasLimit + the run's remaining writes, also at run start before the reset; cast: its own limit; forge: estimate × 1.3); `budget --live` reports `cre_floor_wei_per_run` and `fund` tops the CRE wallet up to its 3× budget + 10M × maxFee. A rerun waits out a still-current window, then resets and schedules after it. DEMO.md deviation 6. py 924 → 938.
- 2026-12-17 — F09 testnet runs done (owner): deploy blocks 165,829,361–165,829,571 (`gg demo verify` 30/30), fund + top-up, then 2020-03-13 EXACT 152 / 14/14, 2025-04-04 EXACT 136 / 20/20, 2026-11-20 EXACT 80 / 21/21 (window 90000004; 90000003 abandoned, Deviation 6); fees 0.000527 ETH over 318 transactions. Transcript in `docs/DEMO.md` (Testnet runs), addresses and L1/upfront facts in CONTEXT, D-026 outcome, O-13–O-16 opened. Awaiting owner review; PR text in `/tmp/pr-f09.md` (not committed).
- 2026-12-19 — F10 built on `f10-dashboard` (plan `docs/specs/F10-plan.md`, Q1–Q8, A1–A10, §14–§15; design brief
  `docs/specs/F10-design.md`; D-027). `web/`: static Next.js export, five pages (`/` F08 headline and scorecard;
  `/weekend`, `/market`, `/cross` live on 46630 over the public RPC; `/method`), one write path (test bid + mint,
  exact approve, withdraw; 46630 only, A10 refuses the 12 project addresses). Acceptance: window 90000006 EXACT over
  136 fields, invariants 28/28; owner's `cast call` at block 166,470,237 matches all three pages; outside bid #7 placed
  and withdrawn from Rabby in abandoned window 90000005 (CRE API outage, O-17), so the outside-bid EXACT evidence is the
  Anvil rehearsal only. Lighthouse `/` (local, d684aed): desktop 100 × 4; mobile behind gzip performance
  75 / 82 / 91, others 100. Tests: forge 301, bun 235, py 938, spike 84, web 239 unit + 32 test:out.
  Awaiting owner review; PR text in `/tmp/pr-f10.md` (not committed). Owner: Vercel preview + PageSpeed Insights,
  env-leak check on the final build.
- 2026-12-22 — fix on `fix-test-latest-closure`: closure 2026-12-18_21 broke two tests that assumed F08's data is the
  latest: py `test_depth_curves_load` (fixed date) and web `test:out` `/method` (F03's live closure count 654 = F08's
  653). Both now derive the expectation from committed data. `/method` links `band_params.json` and F03's `REPORT.md` at
  F08's data commit `88b9d5f` (`F08_DATA_COMMIT`), not `main`. No data, params or results changed. F08's pin holds:
  `gg replay run|check|report` refuse any manifest but `1dc48c30…` (`replay/inputs.py` `load_dataset`).
- 2026-12-23 — F10b built on `f10b-simulator` (plan `docs/specs/F10b-plan.md`, H1–H21; D-028): `/simulator` clears the
  four crosses of 2020-03-13 and 2025-04-04 with the visitor's bids; `/timeline` walks through testnet window 90000006,
  86 transactions in eleven steps, with a stepper; one link line on `/`. Both pages static, no chain code. Gate: the
  default simulation equals `observed.json` in 90 fields, 48 more over window 90000006, and W1–W8 exact. Chain evidence
  in `tx_times.json`: every clear, constant and the refused borrow equals the committed value. A9 also accepts the
  committed transaction hashes of three runs (D-028). Two older `/cross` layout faults fixed (H14). Tests: forge 301,
  bun 235, py 951, web 315 unit + 57 test:out. Awaiting owner review; PR text in `/tmp/pr-f10b.md` (not committed).
  Owner: Vercel preview + PageSpeed Insights (mobile) on three pages, env-leak check on the final build.
- 2026-12-29 — F11 built on `f11-launch-docs` (plan `docs/specs/F11-plan.md`, K1–K9, L1–L9; D-029): README, ARCHITECTURE,
  INTEGRATIONS, LIMITATIONS, LICENSE, NOTICE, and `gg docs check`. External facts re-checked and dated in CONTEXT; feed
  correction: the c-token sources are Chainlink feeds with a published update rule. A fresh clone needs `forge build`
  before the py and bun tests. Video script and thread postponed (O-19); wrong license headers are O-18. Tests: forge 301,
  bun 235, py 1020, spike 84, web 315 unit + 57 test:out. Awaiting owner review; PR text in `/tmp/pr-f11.md` (not committed).
