# F10b plan — cross simulator and window timeline

Spec: `docs/specs/F10b.md` (approved) · Decision: D-028 · Branch: `f10b-simulator`

> Approved 2026-12-23 with the owner's answers and amendments H1–H7 (§13). Where §13 and the body differ, §13 wins; the
> body already carries the changes, marked with their label.

## Context
The live pages show something only while a demo window runs. F10b adds two static pages that need no chain, wallet or
server. `/simulator` clears a real closure's cross with the visitor's own bids. `/timeline` walks through testnet window
90000006, all 86 transactions linked. The risk that matters is a page whose numbers differ from the chain, so the
exactness gate comes before any page code.

**Checked while planning** (in memory, nothing written; `web/src/lib/cross.ts` on the committed run files):

| check | result |
|---|---|
| Default simulation vs `observed.json`, all 6 crosses (3 runs × 2 assets) | 138 fields, 0 differences (90 for the four simulator crosses) |
| W1–W8 | all exact |
| Bare integers above 2^53, `prediction.json` 2020-03-13 | 49, of which `JSON.parse` changes 37 (as the spec says) |
| The same in the other files | `observed` 2020: 33/24 · 2025 `prediction`: 41/28 · 2025 `observed`: 29/19 |
| `txs.json` of 90000006 | 86 hashes, no duplicates, block order; the spec's step table adds up (59 + 27) |
| 2025-04-04 run vs acceptance run | `observed.json` and `prediction.json` byte-identical |

## Deviations (repo vs spec, smallest change)
1. **Masthead reaches viem.** `Masthead` imports `REPO_URL` from `config/chain.ts`, which imports viem, so every page
   does. Fix in §4.
2. **All bare integers become text**, not only those above 2^53. Otherwise one field (`returned`) is a number in one lot
   and a string in the next.
3. **`observed.json` lacks two numbers the timeline needs:** the reopened prices (step 5) and the amount of the refused
   borrow (step 3). **H1:** the diagnostic reads both from the chain (the `Cleared` log, the borrow's calldata), checks
   them against the scenario and `riskMode.borrow`, and records them in `tx_times.json`.
4. **`txs.json` does not say which `cre clear` is which asset.** The keeper writes in config order (TSLA, then AMZN), but
   that is an inference. The diagnostic reads it from the `Cleared` log, so I propose running it in step 1, not step 3
   (Q1).
5. **`windowStrip` says "last window" and "read from the BandRegistry".** Both would be wrong here, so it gains an
   optional label and marks. `/weekend` output does not change.
6. **Mode wording lives inside `CrossView.tsx`**, which reaches the wallet code. `MODE_WORDS` and `MODE_PAST` move
   unchanged to `lib/crossview.ts`.
7. **Lighthouse ≥ 90 on `/` is not reliably true on mobile today** (75 / 82 / 91 in F10). **H7:** a deviation from spec
   criterion 6; see §9.

## 1. Integers as text
- **New `web/scripts/ints.ts`:** `parseExact(text)` scans the raw JSON with one regex that matches strings first, then
  numbers. It puts quotes around bare integers and leaves strings, decimals and exponents alone. Then it runs
  `JSON.parse`. No dependency.
- **`small(s)`** turns a string into a number for tick, mode, block and status, and throws if it is not a safe integer.
- **Generated output:** amounts and prices are written as bigint literals with the source's own digits
  (`supply: 1064961610233482096n`). There is no parsing in the browser.
- **Two new outputs** in `src/generated/`, same pattern as today (sources, sha256, `--check`, MANIFEST):
  - `simulator.ts` — `SIM_CROSSES: readonly SimCross[]` (4), `SIM_CONST`, `SIM_F08`, `SIM_LABELS`
  - `timeline.ts` — `TL_WINDOW`, `TL_TXS` (86), `TL_OBS`, `TL_CHECK`
- **Types** live in `src/lib/simtypes.ts`: `SimCross { scenario, asset, closureId, window, anchor, lo, hi, resume, lots[],
  modelBids[], observed, clearTx }` and `TlTx { step, hash, block, time, status, fn }`. The generated files import only
  these types, so `tsc` checks them.
- **Round-trip test:** for the 6 `prediction.json` and `observed.json` files, every integer token equals
  `BigInt(parsed).toString()`. An independent second reading (`JSON.parse` reviver `context.source`, Node 22) must give
  the same tokens. The 49 / 37 counts are asserted, so the test cannot pass on an empty set.

## 2. The exactness gate (before any page code)
`src/lib/simulator.ts` `runCross(cross, bids)` calls the existing `solve`, `fill` and `lotShare`, then `settle()`, a port
of `GapguardMarket.settleFromCross` lines 274–276 (`paid = min(proceeds, repay)`, `unpaid`, `surplus`).

| group | fields compared with `observed.json` |
|---|---|
| cross (10) | supply, floor, tickSize, reserve, mode, price, sold, raised, usdcDust, collateralDust |
| bids (count + 6 each) | tick, price, budget, collateral, spent, refund |
| settlements (count + 6 each) | sold, proceeds, returned, paid, unpaid, surplus |
| inputs, asserted but not counted | lot order, who, repay, seized; bidder |

Fields per cross: 2020-03-13 TSLA 24, AMZN 18; 2025-04-04 TSLA 24, AMZN 24. **Total 90**; the test asserts that count.
Window 90000006 adds 48 (138 in all). W1–W8 are typed from spec §7, one test each, covering every column of that table.
The page's comparison uses the same function, so page and test cannot drift apart. **H3:** bids are matched by identity
(the model's bid id), settlements by lot. A difference is a bug to
diagnose, never a number to adjust.

## 3. Sources of the constants
Every constant has a committed source; none is typed in.

| constant | committed source | cross-check in a test |
|---|---|---|
| `tickBps` 10 | `contracts/src/cross/OpeningCross.sol:61` | 10 is the only integer giving the observed `tickSize` of all four crosses |
| `settleBuffer` 600 | same file, `:62` | `crossEndsAt − 600` = the clearAt in `docs/DEMO.md` |
| `minBidBudget` 10 USDC | same file, `:94` | the chain accepted the frozen bid of exactly 10,000,000 |
| bid cap 256 | same file, `:38` and `:63` | — |
| max bonus 10550 | `contracts/script/config/market.json` | equals `marketConfig` in `deployments/robinhood-testnet.json` |

- `sync.ts` reads each with a strict pattern and throws unless it matches exactly once.
- These are source defaults. In the committed transactions the owner only ever called `sweepDust` on the cross, but
  windows 90000003 and 90000005 left no committed record. So the diagnostic (§7) also reads `tickBps()`,
  `minBidBudget()`, `settleBuffer()` and `crossOf()` of the six crosses at `latest`, and fails on any difference.

## 4. Module boundaries
- **New `src/config/links.ts`** with no imports: `CHAIN_ID`, `EXPLORER`, `REPO_URL`, `txUrl`, `addressUrl`.
  `config/chain.ts` re-exports them, so existing imports still work. `Masthead` imports from `links`.
- **New `src/components/TxLink.tsx`**, plain markup. The two pages do not use `Live.tsx`.
- **`test/unit/boundaries.test.ts`** parses imports with the installed `typescript` package and follows them from each
  `page.tsx` and `layout.tsx`. Type-only imports are skipped because they are erased.
  - Fails on `lib/{chain,reads,poller,wallet,bid}`, `config/chain`, `generated/abi`, or any package outside
    `react`, `react-dom`, `next`. An import it cannot resolve also fails.
  - **Control:** the same walk from `/cross` must reach all five modules and viem.
- **`test:out`:** the scripts loaded by the two pages contain neither the RPC host nor `eth_call`; those of `/cross` do.
  All `src` and stylesheet URLs are same-origin.
- **By hand at the end:** the browser's request list on both pages shows only the site's own files.

## 5. `/simulator`
**Files:** `app/simulator/page.tsx` (server: masthead, title, labels, sources, foot), `app/simulator/Simulator.tsx` (the
only client component), `components/PriceLanes.tsx`, `lib/simulator.ts` (all logic, pure).

**State:** one reducer, `{ closure, asset, books }`. Each of the four crosses keeps its own `{ modelOn, bids[], nextId }`,
so switching loses nothing. Actions: choose, add, remove, toggle model, reset this cross. Everything else is derived.

**Picking a price among 512 ticks:** a select is too long and a slider too coarse on a phone (under 1 px per tick).
- A price field, and buttons −10, −1, +1, +10 ticks.
- Three quick picks: the floor; the first tick at or above the reopened price; one tick above the model's bid.
- Beside it: "$327.32 · floor + 39 ticks · 0.06% below the reopened price".
- The field and the messages carry all 8 decimals, because the site's 2-decimal prices are cut, not rounded: a typed
  "$313.65" would be under the floor of $313.65829399.
- **H4:** the reopened-price pick is disabled, with the reason, when that price is below the floor; "beat the model" is
  hidden when no model bid is in the book; every pick lands on a valid tick.
- **H5:** at most 8 decimals in a price and 6 in a budget; extra digits are refused, never rounded. An invalid entry
  shows its message and changes nothing. Text goes straight to bigint, never through a float.
- **H2:** a non-zero amount never shows as zero ("less than 0.0001 TSLA", exact value in the title); same for percentages.
- A typed price is checked with `priceToTick`, and the contract's errors become plain words:

| contract | shown |
|---|---|
| `BelowFloor` | "Below the floor. The contract refuses any price under $313.65829399." (button: use the floor) |
| `OffTick` | "The contract takes prices only on a tick. Nearest: $327.32428360 or $327.67469359." (two buttons) |
| at or above the top tick | "Counts as the top tick, floor + 511." |
| `BudgetTooSmall` | "The smallest bid is 10.00 test USDC." |
| `BidCapReached` | "This cross holds at most 256 bids." |

**Figure, `PriceLanes`:** one lane per item on a shared price axis: band (hatched, anchor tick), floor, reserve, reopened
price, clearing price, your bids. Lanes avoid label collisions (2025-04-04 TSLA reopens at $327.50 and clears at
$327.32). The floor's line runs through every lane, with "no sale below the floor" to its left. Positions are
percentages in HTML, like `GapStrip`, so text keeps its size at 375 px. The accessible name states the values.

**Comparison (H3):** simulation beside testnet: the cross, the model's bids and the settlements. The visitor's bids are
listed separately and are never counted. With the model's bids off, their rows say "not in this simulation".
- "Equal to the testnet result in all 24 integers." only when the bid book is the testnet book and every field matches.
- Otherwise: "Your changes to the book change N of the fields. The testnet column is what the chain did without them."

2025-04-04 is compared with its F09 run (90000002), with a note that window 90000006 gave the same integers. F08's row
sits below under "A different book: real Aave positions, 7 tokens".

**No JavaScript:** the default (2025-04-04, TSLA) is rendered at build time, comparison included. A `<noscript>` line says
that choosing and bidding need JavaScript.

```
1280 px (column 1040)
 GAPGUARD  Weekend-gap research      headline simulator timeline weekend market cross method
 ═════════════════════ weekend strip ══════════════════════════════════════════════════════
 Clear a real closure's cross
 Simulation using the same maths as the contracts. Nothing here is sent to a chain.
 Historical replay on testnet time; testnet values are not mainnet evidence. The closure's
 gap is applied to prices of 12 December 2026.
 Closure (•) 4 Apr 2025  ( ) 13 Mar 2020      Asset (•) TSLA  ( ) AMZN
 [closure label: selected by rule / floor-blocked, O-12]
 ── Set-up ¹ ───────────────────────────────────────────────────────────────────────────────
 band            ▨▨▨▨▨▨▨▨|▨▨▨▨▨▨▨▨  $331.91 – $366.46, anchor $350.40
 floor      |  $313.65
 reserve    |  $313.65
 reopened   ┊      ●  $327.50
 clears at  ┊     ◆   $327.32
 Lots:  borrower b1 · debt to repay 331.69 · for sale 1.0649 TSLA
 ── Bids ──────────────────────────────┬── Result ──────────────────────────────────────────
 [x] Model's bid  $327.32  348.69      │ Clears at $327.32; the last tick fills in part.
 Your bids: none yet                   │ Sold 1.0649 TSLA · raised 348.58 test USDC
 Price [ 327.32 ] [−10][−1][+1][+10]   │ Your bids: received / spent / refunded
 [floor] [reopened] [beat the model]   │ b1: repaid 331.69 · left 0 · surplus 16.88 · back 0
 Budget [ 200 ] test USDC  [Add bid]   │
 [Reset this cross]                    │
 ── Beside the testnet result ² ────────────────────────────────────────────────────────────
 field      simulation      testnet, window 90000002 (clear transaction ↗)
 Equal to the testnet result in all 24 integers.
 ── The same closure in the F08 replay ³ (a different book) ──     Sources

375 px
 GAPGUARD                         Set-up lanes: label above, bar below
 headline simulator timeline      Lots (stacked rows)
 weekend market cross method      Bids: price full width; −10 −1 +1 +10 on one row;
 title, labels in full ink          quick picks wrap; budget; Add bid
 Closure (•)( )  Asset (•)( )     Result, directly under the bids
 [closure label]                  Comparison: field, then "simulation | testnet"
```

## 6. `/timeline`
**Files:** `lib/timeline.ts` (pure), `app/timeline/page.tsx` (server, the full list), `app/timeline/Stepper.tsx` (client,
build step 4). `STEPS` maps exact `txs.json` labels to steps; an unknown label throws.

| # | labels (tx) | numbers shown | state after the step |
|---|---|---|---|
| 0 | reset 26, anchor 2, seed 30, schedule-demo 1 (59, collapsed) | `seed`: amount, debt, health factor of b1–b6 | open; 6 borrowers |
| 1 | cre band freeze (1) | `bands.*.freeze` anchor, lo, hi, fallbackLo | frozen; freeze band |
| 2 | frozen bid + withdraw (4) | `frozenBid` floor, price, budget, withdrawn | no bids |
| 3 | over-borrow (1, status 0) | `riskMode` borrowPrice, riskHf, reverted; amount asked, from the calldata (H1) | borrow refused |
| 4 | cre band mid, late, resume (3) | `bands.*` for each | latest band |
| 5 | reopen TSLA, AMZN (2) | reopened prices, from the `Cleared` log (H1) | resuming; prices live |
| 6 | cre enlist (2) | `crosses.*.lots` repay, seized; supply | 2 lots |
| 7 | bids TSLA, AMZN (6) | `crosses.*.bids` tick, price, budget | 2 bids |
| 8 | cre clear (2) | price, sold, raised; settlements paid, unpaid, surplus, returned | cleared, settled |
| 9 | claims (2) | `bids` collateral, spent, refund | bids paid |
| 10 | withdraw surplus 2, sweep dust 2 (4) | `surplusPaid`, dust, `badDebt` | all paid out; bad debt 0 |

- **Each step:** one or two sentences, its numbers, block time (UTC), the phase from `phaseAt()`, and its links with the
  function name. The refused borrow is tagged "reverted, as expected".
- **Axis:** `windowStrip` with freeze, resume, clearAt and cross end, plus one tick per step at its real time. Steps 1–3
  are seconds apart, so only the current step's tick is labelled.
- **Stepper:** Previous and Next as buttons with a polite live region. The server passes ready-made strings, so the
  transactions are not shipped twice. Without JavaScript the panel shows the final state.
- **Close:** EXACT over 136 fields and invariants 28/28, both read from the files, and "no outside bid was in this window".

## 7. Times diagnostic: `py/scripts/diag_f10b_tx_times.py` (not run in plan mode)
- **Reads** over the public RPC, no key, no `.env`, reusing `post` and `Http429` from `diag_f10_public_rpc.py`:
  1. `eth_chainId` must be 46630.
  2. For the 86 hashes: `eth_getTransactionByHash` (selector, from, to) and `eth_getTransactionReceipt` (block, status).
  3. For the `cre clear` transactions of the other two runs: receipts only.
     **H1:** `crossIdOf(asset, closureId)` maps each `Cleared` log to its asset; `oraclePrice` and `reserve` from the log
     must equal the scenario's reopened price and `observed.json`'s reserve; the refused borrow's calldata amount must
     equal `riskMode.borrow`. No crossId is written to any file the site uses.
  4. `eth_getBlockByNumber` once per distinct block (timestamp).
  5. The constants of §3, at `latest`. This works because state, unlike blocks, is only kept for about 23 minutes.
- **Cost:** about 270 calls in batches of 10, so about 30 sequential requests with a 1 s pause.
- **Checks:** block, status, from and to equal `txs.json`; the selector is in the script's list of known signatures;
  times never go backwards; each clear receipt holds exactly one `Cleared` log, for a known asset.
- **On failure:** a 429 or timeout backs off 2, 4, 8, 16, 32 s, then stops. Any missing or different value prints both
  sides, exits 1 and writes nothing. The file is written once, at the end, by renaming a temporary file. No time is ever
  estimated.
- **Output:** `tx_times.json` beside `txs.json` in the acceptance folder: read time, head block, `{hash, block, time,
  selector, fn}`, the asset of each clear, and the constants.

## 8. Secret scan (A9 as amended by D-028)
**Rule:** a 32-byte hex in `out/` passes only if (a) it is on the owner-reviewed allowlist, or (b) it equals, ignoring
case and `0x`, the `hash` field of an entry in `txs.json` of `2020-03-13`, `2025-04-04` or `f10-acceptance-2025-04-04`,
read with `git show HEAD:` so an uncommitted edit cannot widen it. `hex-allowlist.json` does not change; the new pages
show source sha256 values shortened.

The rule moves to a small function in `test/out/secret-scan.ts`, unit-tested in the normal suite:
- a listed hash passes, also in upper case or without `0x`;
- the same hash with its last digit changed fails;
- a random 32-byte value fails;
- a real hash from a run not on the list (`2026-11-20`, `deploy`) fails;
- a 32-byte value in another field of `txs.json` fails.

## 9. Seven links, one line on `/`
- **Order:** Headline, Simulator, Timeline, Weekend, Market, Cross, Method. At 375 px the nav already wraps, so seven
  links make two rows of about 38 px targets. Between 640 and 1100 px it takes its own row, aligned left. CSS only.
- **Line on `/`**, straight after the replay label: "Try it: clear a real closure's cross with your own bids in the
  simulator, or follow one testnet window in the timeline." Plain `<a>`, no client code, no prefetch.
- **Scores:** three runs before and three after, same machine and gzip server. Pass: desktop ≥ 90 on all three pages, the
  mobile median on `/` not below its own "before", accessibility ≥ 95 everywhere. **H7:** the owner runs PageSpeed
  Insights (mobile) on the Vercel preview for all three pages; the PR text leaves a line for each result.
- `headline.ts` and `m3_per_closure.ts` are checked with `git diff main` before each commit.

## 10. Labels (full ink, checked in `test:out`)

| label | where |
|---|---|
| "Simulation using the same maths as the contracts. Nothing here is sent to a chain." | `/simulator`, under the title and again above the result |
| "historical replay on testnet time; testnet values are not mainnet evidence" + gap applied to prices of 12 December 2026 | both pages, under the title |
| "chosen by a stated rule to show the clearing path, not as evidence" | `/simulator` beside the closure choice when 2025-04-04 is chosen; `/timeline` under the title |
| Floor above the reopened price; no model bidder bids; filling it means paying more than the reopened price; O-12, not evidence for any fix | `/simulator` beside the closure choice when 2020-03-13 is chosen, and with any fill there |
| "This bid would pay X% more than the reopened price" (H6; 2 decimals: AMZN on 2020-03-13 is 0.06%) | next to that bid's result |
| "A different book" | on F08's row |

"Replay" is used only for F08 and the testnet label; a test checks the two titles and headings.

## 11. Build sequence
Tests first in each step; all suites before every commit, counts in the message.

| step | commits | done when |
|---|---|---|
| 1 | plan · `ints.ts` + round trip · `simulator.ts` + `runCross` + gate + W1–W8 · diagnostic + `tx_times.json` | 90 + 48 fields and W1–W8 exact |
| 2 | `links.ts`, wording move, boundary test · secret-scan rule · `/simulator` + its masthead link | **STOP: screenshots at 1280 and 375 px, light and dark, both closures** |
| 3 | `timeline.ts` + `/timeline` as the full list + its masthead link | 86 links, right phases |
| 4 | stepper and state so far | first to drop if late |
| 5 | line on `/`, docs (`web/README.md`, CLAUDE.md, D-028 outcome), Lighthouse, `/tmp/pr-f10b.md` | final run green |

**Cut line:** if step 3 is not done by the evening of Fri 25 Dec, steps 1, 2 and 5 merge without `/timeline`, and the line
on `/` names only the simulator. Each masthead link lands with its page, so a cut leaves no dead link. If the RPC is down
in step 1, `/simulator` does not wait: it links both clear transactions of the run without naming an asset.

## 12. Tests

| suite | now | expected | added |
|---|---|---|---|
| forge / bun / spike | 301 / 235 / 84 | unchanged | — |
| py | 938 | 946 | diagnostic's pure checks, on fixtures (8) |
| web unit | 239 | 305 | integers 10 · gate and W1–W8 16 · simulator rules and state 14 · constants and sources 5 · boundaries 4 · timeline 10 · secret scan 5 · strip 2 |
| web test:out | 32 | 48 | the 3 existing per-page checks × 2 = 6 · simulator default, labels, equality 3 · timeline links, labels, closing check 3 · no RPC code 2 · same-origin 1 · line on `/` 1 |

New counts are estimates; the commit messages carry the real ones. The sources test also fails if any MANIFEST source is
under `py/data`, `py/params`, `py/results/f03`, `research/` or `cre/**/generated`.

## Verification
1. `cd web && npm run typecheck && npm test && npm run build && npm run test:out`, and `npm run sync -- --check`.
2. forge, bun, py and spike suites; `git diff main --stat -- contracts cre py/src py/results` is empty.
3. `npm run serve`, then in a browser: W1, W5, W6 and W8 entered by hand give the spec's numbers; keyboard only;
   JavaScript off; 375 px without sideways scroll; light and dark; only same-origin requests.
4. Lighthouse as in §9. You run the env-leak check, Vercel preview, push and merge.

## Main risks
- **Public RPC slow, limited or missing old blocks.** The diagnostic writes nothing on failure; `/simulator` has its
  fallback, and `/timeline` waits.
- **Simulation mistaken for evidence, above all a "fixed" 2020-03-13.** The O-12 text appears with every fill there,
  with the premium in percent.
- **`/timeline` weight** (86 hashes in the HTML and again in Next's page data). Step 0 is collapsed, there are no copy
  buttons, and the size is measured in step 3.
- **Edits to shared files** (`Masthead`, `gapstrip`, `CrossView`, `config/chain`). They are additive or pure moves, and
  the existing tests must pass unmodified, apart from the page list in `out.test.ts` and its scan rule.
- **Time.** The stepper goes first, then the timeline; never the gate, the comparison or the labels.

## 13. Owner's answers and amendments (2026-12-23)
**Answers.** Q1 the diagnostic runs in step 1. Q2 `/simulator` compares 2025-04-04 with window 90000002. Q3 price field,
tick buttons and quick picks, no slider. Q4 each cross keeps its bids until reload. Q5 Lighthouse on `/`: desktop ≥ 90,
mobile against its own "before" (H7). Q6 the new pages stand second and third in the masthead. Q7 constants are read from
`OpeningCross.sol` and confirmed on chain. Deviations 1–7 accepted; H1 replaces deviation 3.

| label | amendment | applied in |
|---|---|---|
| H1 | Chain evidence: `Cleared` mapped to its asset through the cross id of each (asset, closureId); oraclePrice, reserve and the refused borrow's amount decoded, checked and recorded; no crossId in a file the site uses | §6, §7; `py/scripts/diag_f10b_tx_times.py`, `tx_times.json` (step 1); shown on `/timeline` (step 3) |
| H2 | A non-zero amount or percentage never shows as zero; tested with W2 | §5; `web/src/lib/format.ts`, `test/unit/simulator.test.ts` (step 2) |
| H3 | The comparison counts the cross, the model's bids and the settlements, matched by identity; the visitor's bids never; "equal" needs the testnet book and every field | §2, §5; `web/src/lib/simulator.ts` `compare()`, `test/unit/simulator.test.ts` (steps 1–2) |
| H4 | Quick picks: reopened price disabled with its reason below the floor; "beat the model" hidden without a model bid; always a valid tick | §5; `quickPicks()` (step 2) |
| H5 | At most 8 price and 6 budget decimals, refused and never rounded; an invalid entry changes nothing; text to bigint, no float | §5; `parseUnits()`, `checkBid()` (step 2) |
| H6 | "This bid would pay X% more than the reopened price", in integers from the clearing price | §5, §10; `premium()` (step 2) |
| H7 | Q5 is a deviation from spec criterion 6; the owner runs PageSpeed Insights (mobile) on the preview; the PR text has a line per page | Deviation 7, §9; `/tmp/pr-f10b.md` (step 5) |
| H8 | Browser check: also W2, its tiny returned amounts read "less than 0.0001 TSLA"; on 2020-03-13 the reopened-price pick is disabled with its reason and "beat the model" is hidden | Verification 3 (step 2) |
| H9 | Two more screenshots, 2020-03-13 TSLA with W1's bid at 1280 and 375 px, light, showing the premium sentence and the O-12 text beside the result; 10 in all | §11, step 2 |
| H10 | All suites before each of step 2's three commits; the script fails if any suite fails and reports each suite's result and count | §11, step 2 |
| H11 | The F08 paragraph on 2025-04-04 says why AMZN and TSLA had no bid. Confirmed with a traced run on F08's code and pinned data (`939e238`): $0.1264 of AMZN and $0.1057 of TSLA, floor not above the reopened price, all demand dropped by the 10 USDC minimum; NVDA sold in full. The amount is derived in `sync.ts` | `web/scripts/sync.ts`, `Simulator.tsx` (before step 3) |
| H12 | Two quick picks at the same price become one button naming both reasons | `quickPicks()` (before step 3) |
| H13 | Rows that differ: normal weight, "differs" in small text, never colour alone; the sentence with the count stays | `Simulator.tsx` (before step 3) |
| H14 | `/cross`: the loading placeholder's overflow and the bid table's outcome row, each reproduced first, markup and CSS only; no fault, no change; dropped first if time is short | own commit, step 5 |
| H15 | The stepper opens at step 0 with "Previous" disabled; "First step" removed; without JavaScript the panel and its controls are hidden (a `<noscript>` style, so nothing moves when the script loads) and the list is the page; the time axis stays | `Stepper.tsx`, `timeline/page.tsx` (step 5a) |
| H16 | The closing check says that EXACT means the contracts did what our own model predicted, to the last unit; it checks the implementation and is not outside proof | `timeline/page.tsx` (step 5a) |
| H17 | A plain link near the top of `/timeline` jumps to the result | `timeline/page.tsx` (step 5a) |
| H18 | "Frozen price", not "last close" or "anchor", on `/timeline` and `/simulator`, screen-reader labels included: the anchor is the oracle's price frozen at 20:00 ET, not the 16:00 close | `lib/timeline.ts`, `PriceLanes.tsx` |
| H19 | Plain words for a pro-rata clear on the two pages ("bids at the clearing price share what is left in proportion to their budgets"; with one bid at that price, it "buys what is left"); `/cross` keeps its wording; each page first names F08 as "the main backtest (F08)". The compared mode is unchanged | `lib/simulator.ts` `modeWords`, `Simulator.tsx` |
| H20 | A footnote marker on a two-line heading touched the line above: every marker is now raised within its own line, line spacing unchanged; checked at 320, 375 and 1280 px | `globals.css` `.fn` |
| H21 | The same correction as H18 on `/weekend` ("Anchor, last close") and `/method` ("last close"): both mean the oracle's frozen price. Wording only | `WeekendView.tsx`, `method/page.tsx` (after step 5) |

**Stop rule.** If a constant read from the chain differs from the source, or any exactness check fails, stop and show both
values; choose neither and adjust nothing.
