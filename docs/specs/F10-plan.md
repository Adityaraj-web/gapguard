# F10 — Dashboard: build plan

Spec `docs/specs/F10.md`. Decisions D-006, D-009, D-014, D-017, D-019, D-022, D-025, D-026, O-12. Written 2026-12-17 in
plan mode; **approved 2026-12-17 with the owner's answers Q1–Q8 and amendments A1–A10 (§13; A3–A8 labelled there on 2026-12-19)**, which override the body
where they differ. Branch `f10-dashboard`.

## 0. Context
F08 gave the headline (a labelled historical replay, D-025) and F09 put the contracts on Robinhood testnet, with three
EXACT runs (D-026). Nothing shows either result to a visitor yet. F10 adds `web/`, a static Next.js export on Vercel's
free tier with these pages:
- `/`: the honest F08 headline.
- `/weekend`, `/market`, `/cross`: live testnet state.
- `/method`: how it works.

The site has one write path, a test bid on 46630 (D-017). It has no backend, no secrets and no env vars. Most visitors
will arrive while the testnet is idle, so the idle state (no window, form disabled, the last window's results) must
read well.

### Facts that shaped this plan (read today, offline)
- `headline.json` (sha256 `dad6ed56…`) has every field the page needs: A–K, M1, `floor_blocked`, `not_better_on`,
  `equal_on`, `real_weekends` (run `92117fb492c9`), `run_ids`, `git_commit` 2cb96cb, `data_manifest_sha256`
  `1dc48c30…` and `positions_block` 69234122.
  - The REPORT sentence comes from `py/src/gapguard/replay/report.py::headline_sentence`. Its rounding comes from
    `money()` (`$X`, `$X.Xk`, `$X.XXM`).
  - **The site ports both functions.** A test checks that the rendered sentence equals REPORT.md line 7 with the `**`
    removed.
- The runs CSV `c037b1e82e18.csv` is 355 KB with 1,306 rows (sha256 `783ae357…`). REPORT chart 1 uses `m3_usd` for the
  **244 closures with eligible positions**, sorted by status-quo cost.
- **The position set comes from `GapguardMarket.borrowers()`**, a view, so no logs and no wallets file are needed. The
  wallets file only names the roles (b1…b6, tb, lender). Diagnostic (c) confirms the two sets agree.
- **The cross page needs no logs.**
  - The book comes from `crossOf`, `bitmapOf(crossId)` (only the ticks with bids) and `tickBudget`/`tickBidCount`.
  - Lots come from `lotCount`, `lotAt` and `previewLot`.
  - Bids come from `nextBidId` and `bidOf(i)` over the last ≤ 512 ids, plus `previewClaim`.
  - Only `/weekend`'s band history uses `eth_getLogs` (`BandUpdated`, `closureId` is an indexed topic).
- **How a bid works on chain.**
  - `bid()` opens the cross on first use. It reverts with `NoBand` until the window's first band exists, and with
    `BiddingClosed` from `clearAt`.
  - `withdraw()` works only before `resumeAt`.
  - The tick has to be exact. A price below the floor reverts with `BelowFloor`, and a price at or above the top tick
    is clamped.
- **The F09 runner sees only its own transactions.**
  - `runner.py:373` builds `observe()` from the receipts of its own transactions only. `_claims` claims every *active*
    bid, using the bidder as the sender.
  - This decides acceptance option A (§7).
- **Toolchain on this machine.** Node v22.23.4, npm 10.9.9 and Bun 1.4.5 are installed. There is no system Chrome,
  but Playwright's `~/.cache/ms-playwright/chromium-1248` is there and could run Lighthouse headless. Diagnostic (b)
  confirms this.
- **`lesson2` is vector 1 of the 47 in `cross.json`.** It holds the Lesson 2 rounding example: refund 81,999.999999
  and bob's lot 154,000.000001.

## 1. Build sequence (acceptance-critical first)
| Step | When | What | Stop? |
|---|---|---|---|
| 1 | Fri 18 am | Diagnostics (a)(b)(c), §4 | **Checkpoint: I report and stop** |
| 2 | Fri 18 | Scaffold `web/`, `sync.ts` and generated files, the pure libraries tests-first (format, headline, schedule, cross, position, state) | |
| 3 | Fri 18 | `lib/chain.ts` (multicall pinned to one block, polling hook), `/cross` and the bid form, `/weekend`, `/market` | |
| 4 | Sat 19 am | Anvil bid integration test (§6). **Option A rehearsal on Anvil (A1)**: id/count audit first (checkpoint), then the full 2025-04-04 dry run with an extra bid placed and withdrawn. I ask before every Anvil, forge or cast step. Local serve script. A dry rehearsal of the idle state on the real testnet (reads only) | **Checkpoint if the audit finds an id dependency or the rehearsal fails** |
| 5 | Sat 19 | `/` (headline, chart), `/method`, the out/ scans, README | |
| 6 | Sun 20 | **Your acceptance window (§7).** Lighthouse, then the PR evidence | |
| 7 | Mon 21 | D-027 final, CLAUDE.md, `/tmp/pr-f10.md` | you merge |

Small commits, each with the Co-Authored-By trailer. No push, merge or broadcast.

## 2. Layout
```
web/
  package.json        exact pins; scripts: dev, build (= next build only), typecheck, test, test:out, test:anvil, sync, serve
  next.config.ts      output "export", images.unoptimized, trailingSlash true, no env, no analytics
  postcss.config.mjs, src/app/globals.css (Tailwind v4, design tokens), tsconfig.json, vitest.config.ts
  scripts/sync.ts     copies inputs into src/generated/ (§3); --check
  scripts/serve.sh    python3 -m http.server --bind 127.0.0.1 -d out 3000
  scripts/diag-toolchain.sh
  src/config/chain.ts 46630, public RPC + source, explorer, Multicall3 (committed; no env)
  src/generated/      abi.ts, deployment.ts, headline.ts, m3_per_closure.ts, shadow_assets.ts, MANIFEST.json
  src/lib/            format, headline, schedule, cross, position, state, chain, wallet, bid
  src/app/            page.tsx (/), weekend/, market/, cross/, method/, layout.tsx
  src/components/     Provenance, OnChainCard (block + time), Value (exact in title), Countdown, TickLadder,
                      BidForm, M3Chart (build-time SVG + table), ArchitectureFigure (Q6)
  test/               unit (*.test.ts), out/ (post-build), anvil/ (opt-in), fixtures/
  README.md
```
Stack (D-014):
- Next.js App Router, with the stable version current at scaffold. I check it with Context7 and pin the exact version.
- TypeScript 5.9.3 and Tailwind v4.
- viem 2.58.10, the same pin as `cre/`.
- vitest.

All of it is run with npm, because Vercel runs `npm ci` and `next build`. Fonts use the system UI stack (one family,
no network at build), with weights 400 and 600.

## 3. Generated files (`web/scripts/sync.ts`, copied from cre's sync pattern)
- **What it copies** into `web/src/generated/*.ts`. Each file starts with a header that gives its source path and
  sha256.
  - ABIs: the `abi` field only, from `contracts/out` (`internalType` stripped). The contracts are BandRegistry (also
    used for the shadow registry), GapguardOracle, GapguardMarket, OpeningCross, MockUSDC and ReplayFeed.
  - The ABIs keep functions, events and errors, so viem can decode reverts such as `BudgetTooSmall` and `NoBand`.
    Diagnostic (b) checks whether `BelowFloor` and `OffTick` from CrossMath appear in OpeningCross's ABI. If they
    don't, sync adds them from `CrossMath.json`.
  - `deployments/robinhood-testnet.json` and `wallets.robinhood-testnet.json`, unchanged (public data only).
  - `headline.json`. Sync checks every field the site uses and **fails if one is missing**. `lib/headline.ts` parses
    it again with a strict parser, so `next build` also fails on a missing field.
  - `m3_per_closure.ts`: `closure_id` and the status-quo and Gapguard `m3_usd`, only for the 244 closures with
    `n_eligible > 0`. It records the source CSV path and sha `783ae357…` and the run id. About 15 KB.
  - `shadow_assets.ts`: ticker → address, from `cre/gapguard-workflow/config/shadow.json`. Sync asserts that the set
    equals `deployments/…shadowAssets`.
  - `MANIFEST.json`: every output with its sources and their sha256.
- **`npm run sync -- --check`** exits 1 when any output differs from what its sources give. It needs
  `cd contracts && forge build` first, because `contracts/out` is gitignored. It runs with `node scripts/sync.ts`
  (Node ≥ 22.18 strips types), or with `tsx` if diagnostic (b) says otherwise.
- **Vercel** runs only `next build`, which reads only committed files under `web/`. A unit test fails if anything in
  `web/src` imports from outside `web/`.
- **Weekly routine: no web step.** F08 is pinned to manifest `1dc48c30…`, and the deployment and ABIs change only when
  a feature changes them. CLAUDE.md gets one Commands line instead: "after changing contracts, deployments or F08
  results: `forge build` then `cd web && npm run sync -- --check`".

## 4. Step 1: diagnostics (read-only, no transactions), then the checkpoint
**(a) Public RPC.** `py/scripts/diag_f10_public_rpc.py` reuses the spike's rpc helpers and writes to
`py/data/raw/diag/f10_public_rpc.json`. First I confirm the URL `https://rpc.testnet.chain.robinhood.com` on
docs.robinhood.com/chain/connecting and record the date read. Then it checks:
- `eth_chainId` = 0xb626.
- CORS: an `OPTIONS` preflight with `Origin: http://localhost:3000` and with `https://<project>.vercel.app`, then the
  `Access-Control-Allow-Origin` and `-Headers` on a real POST.
- Whether JSON-RPC batches are supported (viem's http batch).
- The `eth_getLogs` maximum range, found by doubling from 1k blocks and then bisecting, in at most about 20 calls.
- Rate limits: a gentle ramp of `eth_blockNumber` to about 10 req/s for a few seconds. It stops at the first 429 and
  records Retry-After and the limit headers.
- The latest vs finalized (and safe) timestamp lag, 3 samples.
- Historical `eth_call` depth (head − 1k, − 100k, the deploy block), so `cast call --block N` works for the PR.
- The block rate, used to estimate the block at a window's start.

**If CORS fails, I stop and ask.** The live pages need a browser-reachable free RPC.

**(b) Toolchain.** `web/scripts/diag-toolchain.sh` records:
- node, npm and bun versions, and whether `node` runs `.ts` files.
- The Next.js version on npm.
- Whether Playwright's chromium launches headless, so Lighthouse can run in WSL with `CHROME_PATH=…`. If it can't, you
  run Lighthouse from Windows Chrome against `http://localhost:3000`. WSL2 forwards localhost.

**(c) Deployment.** These are part of (a)'s script, over the public RPC:
- `eth_getCode` is non-empty for all 9 addresses.
- BandRegistry `windowCount` and the last window: expect closureId 90000004 (90000003 is the abandoned one).
- ShadowBandRegistry: its windows (8 live closures) and `bandFor` = 0 for all 7 × 8 pairs ("no bands yet").
- `market.borrowers()` vs the wallets file.
- The cost of finding the window's start block: estimate it from the block rate, then do 2–3 `getBlock` probes.

The event history always starts at the start block of the window being shown, never at the deploy block. A window that
has ended is bounded at both ends.

**Checkpoint:** I report the results. The facts go into `docs/CONTEXT.md` (Robinhood testnet, "public RPC" bullet,
dated and sourced) in their own commit. Then I wait for your go.

## 5. Pages and data (every pure module tests-first)
**General rules for every page:**
- Every on-chain read for one refresh goes through a single Multicall3 `aggregate3` (allowFailure) pinned to one
  `blockNumber`. Each card shows "read at block N · hh:mm:ss UTC (latest, not final)".
- `lib/state.ts` gives each value one of three states, `ok`, `absent` (with a reason such as "no band in this window")
  or `failed` (with the error), and each renders differently. "RPC read failed" never looks like data, and nothing
  shows a placeholder number.
- Polling every 15 s on `/weekend` and `/cross` only, paused while `document.hidden`. If the RPC returns 429, the
  interval backs off.
- Units on every value:
  - Prices: USD with 8 decimals (replayed scenario prices).
  - MockUSDC: "gtUSDC (test token)", never "$".
  - Tokens: "TSLA (faucet test token)".
  - Health factors: 4 decimals, rounded down (A2). The "liquidatable" status comes from the raw value (`hf < 1e18`),
    never from the formatted string.
  - Percentages: 1 decimal.
- The testnet pages carry the F09 label "historical replay on testnet time; testnet values are not mainnet evidence".

**`/` (static, built at build time).** This amends the spec's "M2, M3, M4, M5" (deviation 2).
- **Table:** M1 (for context), M2a, M2b, M3 and M4, each with status quo and Gapguard side by side and a one-line
  definition. M5 shows mean, min–max and P5–P95 per weekend.
- **Row tags** come only from `not_better_on` and `equal_on`, as given: M2a "Gapguard not better", M2b and M4
  "equal". M3 has no tag, because the JSON has no `better_on`.
- **Headline sentence:** built by the port of `headline_sentence`. It includes the "48 of 51 real liquidations were on
  weekdays" clause and the full `not_better_on` list.
- **Floor-blocked line:** from `floor_blocked` (19 crosses in 7 closures, +$101.2k M2a), linked to O-12 and D-026.
- **Real-weekends line:** from `real_weekends`, run `92117fb492c9`.
- **Provenance block:** "Labelled historical replay · a model", `py/results/f08/headline.json`, run c037b1e82e18,
  git 2cb96cb, manifest `1dc48c30…`, positions Base block 69,234,122, with links to REPORT.md on GitHub.
- **Exact values:** each number is a `<data value=…>` element whose title holds the exact value. An "Exact values"
  table sits in a `<details>`.
- **Chart:** M3 per closure, status quo vs Gapguard, drawn as an SVG at build time with no chart library. I read the
  dataviz skill before writing it.
  - It has a title, a USD axis and its source (CSV path, sha and run id).
  - The two series differ by fill *and* pattern and are labelled directly.
  - It scrolls sideways at 375 px, and a table of the 10 largest closures sits next to it.
- **Links:** repo, REPORT files, demo video placeholder.

**`/weekend`.**
- **Phase:** `phase()`. The countdown goes to the next boundary (`freezeStart`, `resumeAt`, `clearAt`,
  `crossEndsAt`), worked out by `lib/schedule.ts` from the window and the block time. It is text-only, with no
  animation.
- **Idle:** "No demo window scheduled. Last window 9000000X ended <UTC/ET>", followed by that window's bands, labelled
  as the last window.
- **Per asset** (TSLA, AMZN), from `bandOf` or `bandFor` and `oracle.quote`:
  - Anchor and band [lo, hi].
  - Mode (NORMAL or STRESS) and checkpoint name.
  - Whether the signal was used or the fallback.
  - Band age, staleness, risk level, and borrow and liquidation prices.
- **Band history:** `BandUpdated` logs for the window, bounded as in §4, in ≤ max-range chunks.
- **Shadow registry:** the 7 Base tickers and the shadow windows (current and next), with "no band reported for this
  window" per asset. That state is visibly different from "read failed".

**`/market`.**
- **Totals:** `totalSupplied`, `totalWithdrawn`, `totalDebt`, `totalPending`, `badDebt`, `availableLiquidity` and
  `totalSurplus`.
- **Per borrower** (from `borrowers()`, address shortened and linked to the explorer, role from the wallets file):
  - Collateral per asset and debt.
  - Pending debt and surplus.
  - `healthFactor` (at `liquidationPrice`).
  - Borrow capacity at `borrowPrice`. `lib/position.ts` computes it in bigint with the market's own rounding, and the
    Anvil test cross-checks it against `riskHealthFactor`.
- **Per asset:** risk level, CF and max bonus.

**`/cross`** (current window, else the last window).
- **Per asset** (`crossOf`):
  - Opened or not, floor, tick size, clearAt and crossEndsAt.
  - A tick ladder of the non-empty ticks from `bitmapOf`. Each tick is a horizontal bar of its aggregate budget, with
    the price and budget written as text and the bid count.
  - Supply from the lots, and each lot (user, repay, seized).
  - Once cleared: mode name, clearing price, sold and raised, reserve, and the oracle price used.
  - Per lot: sold, proceeds and returned (`previewLot`). Per bid: fill and refund (`previewClaim`). Surplus per
    borrower.
- **Preview:** "if it cleared now" from `lib/cross.ts`, a bigint port of CrossMath with the walk, fill, lotShare,
  floor, reserve and tick functions.
  - The reserve uses `oracle.liquidationPrice` only if `reopened()`. Otherwise the page shows "reserve unknown until
    the feed reopens" and the preview uses the floor, labelled as such.
- **Bid form (D-017):**
  - **Wallet (Q4):** discovered through EIP-6963 first; `window.ethereum` only if nothing is announced. With several
    wallets the visitor chooses; none is picked silently. viem only (`custom(provider)`), with a "Switch to
    Robinhood testnet" button (`wallet_switchEthereumChain` / `wallet_addEthereumChain` with the public RPC).
  - **Chain check:** `eth_chainId` must equal 46630 when connecting *and* right before every send, and viem's
    `chain` assertion is on. Any other chain is refused with "This site writes only to Robinhood Chain testnet
    (46630). Your wallet is on chain X; nothing was sent."
  - **Inputs:** asset; budget in gtUSDC (at least `minBidBudget`); a limit chosen as a tick index and shown as a USD
    price (floor + i·Δ), so `OffTick` can't happen.
  - **Approval:** for the exact amount, never unlimited.
  - **Withdraw:** for the connected wallet's own active bids, until `resumeAt`, with a countdown to the withdraw
    deadline.
  - **Disabled with a plain reason** when nothing on chain is accepting bids:
    - no demo window scheduled;
    - window not yet frozen;
    - no band yet for this window;
    - bidding closed at clearAt (time);
    - asset not listed;
    - wallet not on 46630.

    On an idle testnet this is the normal state.
  - **Mint:** Q3.
  - **After a send:** the transaction hash is shown as an explorer link. Revert reasons are decoded and shown in plain
    words.

## 6. Tests
- **Unit (`npm test`, vitest, offline).**
  - `format`: `money` equals the Python output for every headline value and the REPORT strings ($101.2k, $8.0k,
    $448.2k, $403.9k–$456.9k, $693, $34), plus prices, gtUSDC, HF and percentages.
  - `headline`: the sentence equals REPORT.md line 7 with the `**` removed. Every mapped field equals the JSON value.
    A missing field throws. The tags come only from the two arrays.
  - `m3 extract`: Σ status quo = G and Σ Gapguard = H (to 1e-6, and equal after formatting). The row count is 244.
  - `schedule`: phase and boundary semantics equal `BandRegistry.windowAt` and `phaseAt`. Also clearAt, the
    bid/withdraw/enlist-open predicates, and the three F09 windows.
  - `cross`: **all 47 vectors** (floor, tickSize, k, reserve, minTick, mode, price, aAbove/qAbove/qTick/rTick/bTick,
    sold, raised, every bid's collateral/spent/refund, every lot's sold/proceeds/returned, both dusts), including the
    expired, not-reopened and stale-band cases. The Lesson 2 prose numbers are asserted explicitly.
  - `position`: borrow capacity against hand-worked cases.
  - `state`: the ok, absent and failed mapping.
  - `bid` with a mock EIP-1193 provider: chain 1 and 31337 are refused and nothing is sent; the disabled-reason
    matrix; a chain change between connect and send is refused.
  - Source scans of `web/src`:
    - no `process.env` except `NODE_ENV`;
    - no `.env` reads;
    - no `NEXT_PUBLIC_`;
    - no import from outside `web/`;
    - the only RPC URL is the committed public one.
- **After the build (`npm run test:out`, on `web/out/`).**
  - Every element `[data-src^="headline."]` on `/` shows `money(json value)`, and its exact value matches.
  - **Secret scan.** It looks for:
    - the hosts `alchemy.com` and `alchemyapi`;
    - the names `RH_TESTNET_RPC_URL`, `BASE_RPC_URL`, `CRE_ETH_PRIVATE_KEY`, `ETH_PASSWORD` and `NEXT_PUBLIC_`;
    - F09's `SECRET_PATTERNS` (private key, mnemonic, password, api key, `?key=` URLs, PEM);
    - any bare 64-hex string that is not on `test/out/hex-allowlist.json`.
  - **The hex allowlist** comes from the first clean build. Each entry names its source (a generated codehash, or a
    library constant such as the secp256k1 order), and I ask you to review it at the checkpoint before it is
    committed.
  - Optional and offline: `py/scripts/diag_f10_env_leak.py` checks that no value from `.env` or `cre/.env` appears in
    `web/out`. It prints only PASS or FAIL with counts, never a value.
- **Anvil (`npm run test:anvil`, opt-in, refuses any RPC but `http://127.0.0.1:8545`).**
  - Setup, after your approval for each step: `cre/scripts/local-fixture.sh start` and `deploy`, `warp` into the
    freeze, and `deliver` a band report from the F07 local cycle (`run.sh local now`).
  - The test generates a key at run time (`generatePrivateKey`, never committed) and funds it with
    `anvil_setBalance`.
  - It drives the site's own `lib/bid.ts` through a viem wallet client: mint (if Q3), approve, bid at the floor tick,
    check `tickBudget` and `bidOf`, then withdraw.
  - Negative paths: `BiddingClosed` after warping to clearAt, and `WithdrawClosed` after resumeAt.
  - It also checks `position.ts` against `riskHealthFactor` on the seeded book.
- **Baselines unchanged:** forge 301, bun 235, py 938, spike 84. The new web count goes in CLAUDE.md and the PR.

## 7. Acceptance window on testnet (you run it, D-019, Sun 20 Dec)
**Scenario:** 2025-04-04, as you suggested. It is the only scenario with PRO_RATA clearing, fills and surplus.

**EXACT stays valid: recommend option A.** The test bid is placed during the freeze and withdrawn before `resumeAt`.

Why A works and B doesn't (from the runner code):
- `observe()` reads only the runner's own receipts, so a withdrawn browser bid is invisible to the compare.
- X1 and X5 already count withdrawn bids correctly.
- `_claims` skips any bid that is not active.

Under B, a bid left active would break the run itself:
- It changes the clearing, so the compare stops the run.
- `_claims` would try to sign for your browser address and fail with `MissingAccount`. That happens before the
  surplus withdrawals and the fallback liquidation.

**Two constraints for option A:**
- Bid **TSLA only**, **after** the site shows the TSLA cross as opened (bid1's floor bid at freeze +5 opens it).
- If your bid were first, the `CrossOpened` event would sit in your receipt and not the runner's. `observe()` would then
  miss the cross, and AMZN would hit the same problem, because the runner opens that cross only at ENLIST.

**If the withdraw is missed:** the run stops. We relabel the run as an acceptance run and explain the effect.

**Runbook (your terminal, repo root):**
1. `set -a && . ./.env && set +a; export ETH_PASSWORD="$HOME/.gapguard/pw"`. CRE CLI stays at 1.42.0 (O-16). Check
   `~/.cre/bin/cre version` and `cre whoami`.
2. `cd py && uv run gg demo budget --live`. **Go only if `ok: true` and `l1_gas_total == 0`** (L1 price per byte 0).
   Otherwise wait and rerun.
3. Fund the throwaway browser wallet (Q4) with about 0.0005 test ETH from the faucet or from
   `cast send --account gapguard-dev <addr> --value 0.0005ether --rpc-url "$RH_TESTNET_RPC_URL" --chain 46630`.
4. `cd web && npm run build && npm run serve`. Open `http://localhost:3000/cross/` in Windows Chrome with the wallet.
   Connect it and check that "chain 46630" shows. Mint (Q3) and approve **exactly 10 gtUSDC** **before** starting the run.
5. Keep the F09 run directory safe: `mv py/demo/runs/testnet/2025-04-04 py/demo/runs/testnet/2025-04-04.f09` (the
   run writes to the scenario's folder).
6. `cd py && uv run gg demo run --chain 46630 --scenario 2025-04-04`. Note T (the schedule time) and the closureId it
   prints (expected 90000005). The runner refuses to schedule before window 90000004's `crossEndsAt` (1797517842,
   already past).
7. In the browser, minute by minute:

| T + | Chain (runner) | You, in the browser |
|---|---|---|
| 0–5 | schedule window | `/weekend`: countdown to freeze; bid form disabled ("window not yet frozen") |
| 5 (freeze) | CRE band, bid1 floor bid + withdraw, tb over-borrow | wait until the `/cross` TSLA bid table shows **bid1 · withdrawn** (not merely "cross opened") |
| ~5–6 | (bid1's withdraw has landed) | **at once: bid TSLA at floor + 1 tick, 10 gtUSDC**; note the hash; confirm it on the `/cross` ladder; **then withdraw immediately**, before the mid-checkpoint band at T+10; note the hash |
| 10–20 | bands at mid +10, late +15, resume-cp +20 | nothing to do; resumeAt (T+25) is only the hard backstop for the withdraw, not the target |
| 25 (resume) | resume prices pushed | `/weekend`: phase RESUMING; feed reopened |
| 26 (enlist) | CRE ENLIST | `/cross`: lots appear; `/market`: pending debt, HFs |
| 27 | demand bids | `/cross`: ladder, preview |
| 35–36 (clearAt) | CRE CLEAR + settle, claims, surplus | `/cross`: PRO_RATA, price, fills, surplus; form disabled ("bidding closed") |
| 45 (crossEndsAt) | phase OPEN; fallback at +46 | `/weekend`: OPEN, "no demo window scheduled" |
| also | | switch the wallet to another chain: the form must refuse (screenshot) |

   Why wait for "bid1 · withdrawn": `Demo.s.sol:42-47` takes bid1's id from `nextBidId()` in forge's simulation, so a
   bid landing before bid1's `bid` tx would make its `withdraw(id)` hit the wrong bid and stop the run (A1 audit,
   2026-12-17).

   This is the pattern the Anvil rehearsal tested (`py/demo/runs/f10/anvil-rehearsal-2025-04-04/`): bid after bid1's
   withdraw, withdrawn one block later, EXACT over 136 fields.

8. **After the run:**
   - **Pass** = EXACT and every invariant line ok. The invariant *count* will differ from F09's 20/20: the invariants
     check every window on the registry, and the chain now holds windows 90000001–90000005. The new window's per-cross
     lines (X3–X5 for TSLA and AMZN) must match the prediction.
   - `mv py/demo/runs/testnet/2025-04-04 py/demo/runs/testnet/f10-acceptance-2025-04-04 && mv py/demo/runs/testnet/2025-04-04.f09 py/demo/runs/testnet/2025-04-04`
   - Commit that directory and `config/demo.json` as `data(f10): acceptance window …`. I record the transcript in
     DEMO.md.
9. **One `cast call` per page, at the block the page showed.** All are read-only, on the public RPC.
   **Run each `cast call --block N` within about 20 min of the read:** the public RPC keeps state only
   ≈ 5,250–6,000 blocks back (≈ 23 min, CONTEXT 2026-12-17).
   - `/weekend`: `cast call 0x84055902dEF24aA5F02E1752a1C86429e78af3B6 "bandFor(address,uint64)((uint256,uint256,uint256,uint256,uint64,uint8,uint8,bool))" 0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E <cid> --block <N> --rpc-url https://rpc.testnet.chain.robinhood.com` (compare lo and hi)
   - `/market`: `cast call 0xf282C890136dc91350ca4184953345Ef8e9f56d7 "healthFactor(address)(uint256)" 0xba94C4e610f9Cb2CE334f8FFDE4Cc6Db801B086E --block <N> --rpc-url …` (b1)
   - `/cross`: `ID=$(cast call 0xDD4aae0ad3B885DcfCf71CC133948B94Bb868120 "crossIdOf(uint64,address)(bytes32)" <cid> 0xC9f9…Bd4E --rpc-url …)`, then `cast call 0xDD4a…8120 "tickBudget(bytes32,uint256)(uint256)" $ID <tick> --block <N> --rpc-url …`. After the clear, also `"previewLot(address,uint64,uint256)(uint256,uint256,uint256)" 0xC9f9…Bd4E <cid> 0`.
10. **Idle-state comparison after the window** (after crossEndsAt + the fallback step, when values no longer change):
    the same three reads at `latest`, without `--block`, against the values the pages show. Both sets go into the PR.

## 8. Vercel (zero cost)
- No env vars, no analytics, no Speed Insights, no image optimization, no functions: static files only.
- `web/README.md` gives the setup steps:
  1. Import the GitHub repo.
  2. Set **Root Directory `web`**, **Framework Next.js**, build command `next build` (the default), Node 22.x
     (`engines`).
  3. Deploy.
- It also flags what could cost money or break the rules:
  - Hobby is for non-commercial use only.
  - Never enable Analytics, Observability Plus, Speed Insights or a paid add-on.
  - Going over Hobby's bandwidth pauses the site; it does not bill.
  - Preview deployments are free.

## 9. `/method`
The page explains the three parts in plain words (band, risk mode, opening cross) and links every spec and REPORT on
GitHub. The repo has no architecture figure yet, because F11 writes `docs/ARCHITECTURE.md`.

**Recommendation:** a small inline SVG in `web/src/components/ArchitectureFigure.tsx`, also saved as
`web/public/architecture.svg` so F11 can embed or copy it.
- It shows CRE → BandRegistry → GapguardOracle → GapguardMarket ↔ OpeningCross ← bidders, with feeds and the
  schedule.
- It has `<title>` and `<desc>`, text labels, no meaning carried by colour alone, and works in dark mode.

The alternative is a link placeholder. You decide (Q6).

## 10. Docs
- **First commit:** this plan as `docs/specs/F10-plan.md`, and the roadmap table fixed:
  - F04 merged (PR #5), F05 (PR #6), F06 (PR #7), F07 (PR #8; fix-snapshot-calendar PR #9), F08 (PR #10), F09
    (PR #11).
  - F10 "in build", F11 "spec".
- **After the checkpoint:** CONTEXT gets the public-RPC facts (§4).
- **At the end:**
  - D-027 records your answers to Q1–Q8, the deviations below, the acceptance outcome and the web test count.
  - CLAUDE.md gets the repo map (`web/`), the commands (web scripts, sync `--check`, serve, `test:anvil`, Lighthouse)
    and a status line.
  - DEMO.md gets the acceptance-window transcript.

**Deviations from the spec, recorded in D-027:**
1. `scripts/prebuild.ts` becomes `scripts/sync.ts`. It is not run by the build, because Vercel can't run forge or read
   outside `web/`. The generated files are committed and checked with `--check`.
2. `/` shows M1, M2a, M2b, M3, M4 and M5, not "M2, M3, M4, M5".
3. `cross.test.ts` covers all 47 vectors (a superset of the worked example).
4. The form makes supporting writes (approve, withdraw, and mint if Q3) beside the one bid, all on 46630 only. This
   clarifies D-017.
5. The position set comes from `borrowers()`, not events, if diagnostic (c) agrees.
6. No `tailwind.config` file: Tailwind v4 is configured in CSS.

## 11. Verification (end to end)
- `cd contracts && forge build && cd ../web && npm run sync -- --check` → in sync.
- `npm ci && npm run typecheck && npm test && npm run build && npm run test:out` → all pass, no type errors.
- `npm run test:anvil` (after your approval) → bid, withdraw and the negative paths pass.
- Baselines rerun: forge 301, bun 235, py 938, spike 84.
- Visual check with Playwright MCP against the local serve: all 5 pages at 375 px and 1280 px, light and dark, keyboard
  focus visible, reduced motion.
- Lighthouse on `/`: performance ≥ 90, accessibility ≥ 95. It runs headless in WSL if (b) passes, else you run it
  from Windows Chrome. Results go in the PR.
- Acceptance window (§7): EXACT and invariants, three `cast call` matches, the bid and withdraw hashes, and the
  wrong-chain refusal. All of it goes into `/tmp/pr-f10.md` (not committed).

## 12. Questions (asked in plan mode; answered in §13)
1. Branch name. 2. Acceptance option A or B. 3. A mint button. 4. Which browser wallet. 5. Scenario. 6. `/method`
figure. 7. Offline leak check. 8. Fallback RPC.

## 13. Owner answers and amendments (2026-12-17)
These override the body above where they differ.

**Answers**
- **Q1** Branch renamed to `f10-dashboard` by the owner.
- **Q2** Option A.
- **Q3** Add a "Mint 100 <symbol> (test token)" button: 100 per click, testnet only, labelled as a test token.
  Approve only the exact bid amount, never unlimited. D-027 records approve, withdraw and mint as supporting writes
  (deviation 4).
- **Q4** The owner uses a new testnet-only account created in Rabby, never an imported keystore.
  - Rabby injects `window.ethereum` and announces itself through EIP-6963.
  - Discover wallets through EIP-6963 first. Fall back to `window.ethereum` only if nothing is announced.
  - Never pick a wallet silently when several are injected; the visitor chooses.
  - Test `wallet_addEthereumChain` and `wallet_switchEthereumChain` for 46630 the way Rabby handles them: Rabby may
    add the chain as a custom network and show its own confirmation screen.
  - The chain check right before each send calls `eth_chainId` live, never a cached chain id.
- **Q5** Keep 2025-04-04.
- **Q6** A small SVG: `ArchitectureFigure.tsx` plus `web/public/architecture.svg` for F11. Keep it minimal.
- **Q7** Add `py/scripts/diag_f10_env_leak.py`. It is offline and prints only PASS/FAIL and counts, never a value or
  the value behind a key name. It writes nothing that contains `.env` content.
- **Q8** Stop at the checkpoint. No other RPC without asking the owner.

**A1. Rehearse option A on Anvil before the testnet window** (step 4; the owner approves each Anvil step).
1. **Audit first.** Check whether predict, compare or the invariants (X1–X5) refer to bids by id or by count. The extra
   bid shifts every later bid id by one. If anything depends on that, report it at a checkpoint instead of adapting the
   code.
2. **Then the rehearsal.**
   - Run the full 2025-04-04 scenario with `gg demo run --dry-run`.
   - During the freeze, after bid1's floor bid shows as withdrawn on chain (not merely after the TSLA cross opens;
     see §7 step 7), place a bid 1–2 ticks above the floor. It
     comes from a third, run-time key through `lib/bid.ts`.
   - Withdraw that bid before `resumeAt`.
   - The run must still print EXACT and every invariant.
3. If option A fails the rehearsal, stop and ask. F09 code is not changed to make it pass.
4. **How it was run (2026-12-18, all on 127.0.0.1:8545, each step approved).** From the repo root:
   1. `set -a && . ./.env && set +a && cre/scripts/local-fixture.sh start` (repo-root `.env`, fork URL only).
   2. `cre/scripts/local-fixture.sh deploy`, then `cd web && npm run test:anvil` (bid integration test, 11/11;
      it reverts to the post-deploy snapshot in `web/test/anvil/.snapshot.json`, so a rerun needs no new fixture).
   3. `cre/scripts/local-fixture.sh stop`, then `start` again (clean fork for the rehearsal).
   4. `cd py && uv run gg demo deploy --dry-run`. **Note:** besides the gitignored `deployments/local-fork.json`, this
      overwrites the committed F09 files `py/demo/runs/anvil/deploy/gas.json` and `txs.json`. Copy them aside if
      wanted, then restore F09's with `git checkout -- py/demo/runs/anvil/deploy/`.
   5. `cd web && npm run rehearse:anvil` (background; it waits for the runner), then
      `cd py && uv run gg demo run --dry-run --scenario 2025-04-04`. The run writes the committed
      `py/demo/runs/anvil/2025-04-04/{prediction,observed,compare,invariants,gas,txs,window}.json` and `summary.md`
      (plus `compare.<what>.json` on a mismatch); its workflow config is the gitignored `demo.local.json`. Move the
      output to its own folder and restore F09's with `git checkout -- py/demo/runs/anvil/2025-04-04/`.
   6. `cre/scripts/local-fixture.sh stop`; `pgrep -a anvil` and `pgrep -af vitest` print nothing.

   Result: EXACT over 136 fields, invariants 18/18 (fresh fork, one window), outside bid id 2 placed at block
   166,322,639 and withdrawn one block later (`py/demo/runs/f10/anvil-rehearsal-2025-04-04/outside_bid.json`).

**A2. Health factors.**
- Round down, never to nearest. Show 4 decimals.
- The "liquidatable" status comes from the raw value (`hf < 1e18`), never from the formatted string.
- Test: 0.99999 → "0.9999" plus "liquidatable".

**A3–A8** (owner's plan approval, 2026-12-17; this file did not record their labels until 2026-12-19). Where each
was applied, and any gap, as found on 2026-12-19:
- **A3. Token labels read on chain** (MockUSDC symbol and name, faucet TSLA/AMZN); nothing hardcoded.
  - Applied: MockUSDC `symbol()` and `decimals()` in the pinned multicall (`web/src/lib/reads.ts`), used on `/market`,
    `/cross` and the mint button.
  - **Gaps:**
    - MockUSDC `name()` is not read.
    - The pages fall back to the literal "gtUSDC" when the symbol read fails.
    - TSLA/AMZN come from the `stocks` keys of `deployments/robinhood-testnet.json` (via `src/generated/`), not from
      the faucet tokens' `symbol()`.
  - Not changed in F10.
- **A4. Run folders handled with git:** a clean tree before, outputs moved, F09's files restored, `git status` before
  and after.
  - Applied: §7 steps 5 and 8 (`mv` of the F09 run folder and back), and A1 step 4 (`git checkout --` restores
    `py/demo/runs/anvil/deploy/` and `2025-04-04/`).
  - The rehearsal output that first landed under `py/demo/runs/anvil/` was moved to `py/demo/runs/f10/` (commit
    `d5a800d`).
  - **Gap:** neither runbook writes `git status` before and after as an explicit step.
- **A5. Recovery runbook for a missed withdraw or a stopped run.**
  - Applied: §7 has one line for a missed withdraw ("the run stops; relabel as an acceptance run"). The stopped-run
    recovery actually used for window 90000005 (fund again, `budget --live`, a fresh window) is recorded after the
    fact in `docs/DEMO.md`, "Fund and budget before the rerun".
  - **Gap:** no step-by-step recovery runbook was written in advance.
  - The runner's inability to resume is O-17.
- **A6. The idle state reads well for later visitors:** the last window's bands, clearing, fills and surplus, labelled
  "last window, ended …".
  - Applied:
    - `lib/schedule.ts` (disabled reason "the last window … ended …");
    - `/weekend` ("Showing the last window N, which ended …" plus the "last window N" strip, `lib/gapstrip.ts`);
    - `/cross` (the last window's crosses, the chain's clearing result and each claimed bid's amounts, `ae44f2a`);
    - the bid form ("last window N").
- **A7. Funding the browser wallet:** the faucet first; `cast send` from `gapguard-dev` only as an alternative.
  - Applied: §7 step 3.
- **A8. Diagnostic (a):** a gentle rate-limit ramp that stops at the first 429, and no RPC URL but the public one in
  any committed file or log.
  - Applied: `py/scripts/diag_f10_public_rpc.py` (sequential `eth_blockNumber` for 3 s per rate, stopping at the
    first 429; no `.env` read; output in gitignored `py/data/raw/diag/`).
  - `web/test/unit/source-scan.test.ts` allows only `https://rpc.testnet.chain.robinhood.com` and rejects
    provider hosts. `test:out` scans `out/` for Alchemy hosts and the RPC env-var names.

**Checkpoint 1 instructions (2026-12-17, after step 1).**
- **Pins:** TypeScript 5.9.3 and viem 2.58.10 (the same as `cre/`). Next 16.5.3, React 19.3.1, Tailwind 4.3.5 and
  vitest 5.1.2, all exact pins. `package-lock.json` is committed.
- **Runbook:** each `cast call --block N` runs within about 20 min of the read (§7 step 9). Add the idle-state
  comparison after the window (§7 step 10). CLAUDE.md gets a line for the F10 diagnostic scripts.
- **Polling:**
  - Refreshes never overlap. A tick that comes due while a refresh is still in flight is skipped.
  - A failed or slow refresh leaves the last good values on screen, still labelled with their own "read at block N ·
    time", plus a visible "refresh failed at <time>" note.
  - An old read is never presented as current.
  - Both rules get unit tests.
- **A9:** the out/ hex allowlist (§6) is shown to the owner before it is committed.
- **A10:** the bid form refuses to send any write (mint, approve, bid, withdraw) from an address in
  `deployments/wallets.robinhood-testnet.json`, the 12 project addresses, compared case-insensitively. The message
  names the role. Unit test with the deployer address. The acceptance wallet is a new address on a new seed in Rabby,
  not one of the 12.
- **Next stop:** after step 3 (pages and bid form working against the idle testnet), or earlier if anything
  contradicts the plan.

## 14. Owner's real-wallet checks at the step-3 stop (2026-12-17; for D-027 and the PR)
Rabby, account gg-testbid (`0x50478AF244c066d9A1774c81A6EC30998B03b555`, not one of the 12 project addresses), local
serve of `/cross/` against the idle testnet:
1. Discovered through EIP-6963, connected, chain 46630 and balances with their block shown; Bid disabled with the
   "no demo window scheduled … last window 90000004 ended …" reason. PASS
2. Wallet switched to Ethereum: chain 1 shown, every write refused; the site's "Switch to Robinhood testnet" button
   switched back through Rabby. PASS
3. Account switched to the deployer: A10 refusal naming the deployer role. PASS
4. One real mint from gg-testbid: tx `0x63ac63a970276798c374510c0854330efe153ad50dfee2413ae265035ce3fba8`, block
   166,139,756 (2026-12-17 21:04:19 UTC), status success, Transfer 0 → gg-testbid 100,000,000 (100.00 gtUSDC),
   gas 51,279, fee 0.00000051279 ETH (L1 gas 0); nothing approved. PASS (read over the public RPC; the owner's
   estimate was ≈ 0.000001 ETH.)

Owner's fixes requested at this stop: links underlined site-wide with visible hover and focus, AA in both themes; tx
hashes with the full hash in the title and a copy button; asset, price and budget inputs disabled while no cross
accepts bids (mint and approve stay); prices carry unit and source ("replayed price, USD"). Step-5 notes for `/`:
body text ≤ 70ch, a short plain summary and the M1–M5 table first, the REPORT sentence below as "the full statement",
the "Labelled historical replay · a model" label near the top, "Gapguard not better" on the M2a row, h1/h2 hierarchy.

## 15. Step-5 measurements and review (2026-12-18; for the PR)
- Lighthouse 12.8.2 on `/`, headless Playwright Chromium 1248, as measured (all for the PR description):
  - desktop preset: performance 99 · accessibility 100 · best practices 100 · SEO 100;
  - mobile, `npm run serve` (uncompressed): performance 83 / 87 / 84 (three runs), the other three 100;
  - mobile, behind a gzip static server (as Vercel serves): performance 86 / 93 / 93, the other three 100.
  The owner adds a run on the Vercel preview after the PR opens.
- A9 hex allowlist approved by the owner as listed (38 entries); the bare-64-hex scan covers every text file in `out/`,
  `.js` included.
- M3 chart: the 20 drawn closures are the largest by max(status-quo cost, Gapguard cost) (`web/src/lib/m3.ts`, tested).
  On run c037b1e82e18 this draws the same 20 as status quo alone: of the 244 closures with eligible positions, Gapguard
  costs more in 0, less in 14 and the same in 230.
- Deviations accepted: "2015–2026" is copied from REPORT; no demo-video placeholder. Design pass after the acceptance
  window (separate instructions).
