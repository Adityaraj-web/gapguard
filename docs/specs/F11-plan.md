# F11 plan: launch documentation

Branch `f11-launch-docs`. Written 2026-12-29 at `c7a07a8`.
**Approved by the owner on 2026-12-29** with the answers and amendments K1–K9 at the end of this file. They override the
plan text where the two differ.

## Context
The build is finished, but the README still says "No protocol code yet". F11 makes the work readable and checkable. The F11 spec was written on 5 Dec, before F08's result, the testnet runs and the website, so parts of it no longer fit. The README must report that Gapguard is worse on one headline measure, beside the measure where it is better.

## Found while planning: please read first
1. **Licence conflict (Q1).** `contracts/src/market/LiquidationMath.sol` calls itself "a line-by-line port" of Aave V4 but is marked `SPDX: MIT`. Aave V4 at that commit is under the **Business Source License**: test environments only, no production use, and the licence must be reproduced in every copy or derivative. `py/src/gapguard/replay/aavemath.py` is a port of that port. A plain MIT `LICENSE` over the whole repo would claim rights we may not have. This is my reading, not legal advice.
2. **`F-001` is not in the repo or its git history (Q2).** I can't describe it without its text.
3. **F08 does not support "the real risk is execution at the reopen"** (D-009 and spec §3). In the replay, nothing got stuck without Gapguard, even at the reopen. The docs must call this the reason for the design, not a finding.
4. **The shipped band uses no 24/7 perp signal.** The signal band failed F03's pre-registered width rule at every checkpoint. The band comes from past gaps, and only a DEX price can widen it. "Turns 24/7 signals into a band" is no longer true.
5. **"Cushion ≥ 21%" (D-009) is rounded up.** F01 table S2 gives 20.62% for MSFT at HF 1.05. The docs will say 20.6%.
6. **If no band arrives, there is no cross.** `enlist` and `clear` are open to anyone, but opening a cross needs a first band (`OpeningCross.sol:426-427`). Normal liquidation is also blocked while RESUMING (`GapguardMarket.sol:204-206`), so liquidations wait until `crossEndsAt`. The spec's CRE sentence leaves this out.
7. **`gapguard.vercel.app` is someone else's product** (a Shopify app). Ours is `https://gapguard-six.vercel.app`. The link check will reject the wrong one.
8. **Web unit baseline is 315, not 313.** I ran it today: 25 files, 315 passed. py collects 951.

## Deviations from the spec
| Spec | Problem | Smallest change |
|---|---|---|
| §3 finding order, "the real risk is execution" | See 3 above | Order: problem → F01 result → F08 with both sides → design |
| §3 "what Gapguard does (band…)" | See 4 above | Say what the band is built from, and that the signal failed its rule |
| §3 real-weekend numbers | F08 stops at 14 Dec; two closures have happened since | "13 closures through 14 Dec 2026"; no re-run |
| §3 links | No website, simulator or timeline then | Add `/`, `/simulator`, `/timeline`, F03 report |
| §3 CRE does not run | See 6 above | State the no-band case |
| §3 Mermaid | A reviewed figure now exists | Reuse `web/public/architecture.svg` (item 6) |
| §3 LIMITATIONS list | Predates O-12 to O-17 | Extend it (item 8) |
| §3 video: live demo of a replayed weekend | Needs a testnet run | Use the live site only |
| §2 "no new code" vs §4.1 | They conflict | Only the number and link check |
| §4.1 "appears in a results file" | A chance match would pass | Explicit map (item 4) |
| §4.1 covers README, video and thread | The other new docs carry numbers too | Cover all six files |
| §2 MIT licence | See 1 above | MIT plus a notice for the Aave-derived files |
| §4.3 every feature merged | F11 can't be merged on its own branch | F11 row reads "built, awaiting review" |

## 1–2. Story and labels
Rules for every file:
- F08 numbers carry **"labelled historical replay"** in the same paragraph, table caption or post.
- "This is a model" appears once near the top, with "48 of 51 real liquidations were on weekdays".
- The better and worse results share one table or paragraph, in the same type size. No collapsed section.
- Testnet: "shows the contracts do what the model predicts; not evidence about mainnet".

**README results table** (653 closures from 2015–2026 on Aave positions of 12 Dec 2026):

| | Without Gapguard | With Gapguard | |
|---|---|---|---|
| Borrowers' liquidation cost | $8.0k | $5.3k | better |
| Debt stuck at the reopen | $0 | $101.2k | **worse** |
| Debt still unresolved after the market opens | $0 | $0 | equal |
| Lender loss | $0 | $0 | equal |
| Borrowing capacity withheld per weekend | none | $448.2k | the cost |

Below it: 19 crosses in 7 closures were blocked by their own price floor (O-12). Real closures, reported separately: 13 through 14 Dec, 2 with eligible positions, $693 liquidatable, nothing stuck in either case.

**Opening paragraph, pick one (Q3):**
- **A, result first (recommended).** "Tokenized US stocks now back stablecoin loans, but their price feeds stop from Friday to Sunday evening while borrowing and liquidations stay open. Gapguard is a prototype risk layer for that gap. In a labelled historical replay, a model that applies 653 past market closures to today's Aave positions, it cut borrowers' liquidation cost from $8.0k to $5.3k. It also left $101.2k of debt stuck at the reopen, where the existing design left none. Lenders lost $0 either way."
- **B, question first.** "What happens to a loan backed by Tesla stock when the stock's price feed stops for the weekend? I measured it, built a design to handle it, and tested both. Price gaps since 2015 would not have caused lender losses at Aave's current settings. In a labelled historical replay (a model), my design made liquidations cheaper for borrowers, $5.3k against $8.0k, but left $101.2k of debt stuck at the reopen, against $0 without it."
- **C, system first.** "Gapguard is a lending-market prototype for tokenized stocks. It adds a price band while the feed is frozen, a borrowing limit based on that band, and one auction at the reopen. It runs on a public testnet. In a labelled historical replay (a model), it lowered borrowers' cost from $8.0k to $5.3k and raised debt stuck at the reopen from $0 to $101.2k."

## 3. README outline (about 900 words; the first 400 are the two-minute read)
| Section | Words |
|---|---|
| Title, one sentence, links (site, simulator, timeline) | 40 |
| Opening paragraph | 90 |
| What I found: F01 in two sentences, results table, floor-blocked note, real closures | 170 |
| How it works: band, risk mode, opening cross; figure | 130 |
| What is measured, modelled, only on testnet, not built | 80 |
| Try it / read more: DEMO.md, F01, F03 and F08 reports, architecture, integrations, limitations, specs | 80 |
| Limitations in three lines | 60 |
| Repo map and quick start per part (code blocks) | 200 |
| Zero cost, licence, built with Claude Code | 50 |

F01 sentence: worst gap −14.9% (TSLA) in 651 closures; the smallest drop that could cause lender loss at HF 1.05 is 20.6% (MSFT); assumes liquidations execute at the normal bonus.

## 4. Number check
**Command:** `cd py && uv run gg docs check`. Offline. Code in `py/src/gapguard/docscheck/{tokens,sources,links,launch,run}.py`, plus a `docs` subcommand in `cli.py`. A pytest runs it on the real files, so the py suite catches a break.

**Covers:** `README.md`, `docs/{ARCHITECTURE,INTEGRATIONS,LIMITATIONS}.md`, `docs/launch/{demo-video-script,x-thread}.md`. Not CONTEXT or DECISIONS, which are dated logs.

**Map:** `docs/numbers.json`, one entry per use:
```json
{"file": "README.md", "context": "Borrowers' liquidation cost | $8.0k", "number": "$8.0k",
 "source": "py/results/f08/headline.json", "field": "G_sq_borrower_cost_usd", "format": "usd_k1"}
```
- **Every number must have an entry.** `context` must occur exactly once in the file and contain the number. No entry fails; an unused entry fails.
- **The value is read from the named field, formatted, and compared as text.** It never searches for a match, so a chance match can't pass.
- **Entry kinds:**
  - `field`: JSON key or CSV row and column.
  - `text`: a regex with one capture that matches exactly once, for REPORT.md tables.
  - `const`: the same, for a contract or config line.
  - `plain`: dates, clock times and names, with a reason. Refused for anything with `$`, `%`, `k` or `M`.
- **Spelled-out numbers** from "two" up, and "half", "twice" and "double", count as numbers.
- **Skipped:** URLs, code blocks, IDs such as F08 or O-12, hashes. Inline code is skipped unless it holds a `$` or `%` amount.
- **No derived numbers** (no "34% cheaper").

| Number | Source and field |
|---|---|
| $8.0k / $5.3k | F08 `headline.json` `G_sq_…` / `H_gg_borrower_cost_usd` |
| $0 / $101.2k | `A_sq_…` / `B_gg_stuck_at_resume_usd` |
| $0 / $0 unresolved | `C_sq_…` / `D_gg_unresolved_usd` |
| $0 / $0 lender loss | `I_sq_…` / `J_gg_bad_debt_usd` |
| $448.2k | `K_capacity_removed_usd_per_weekend.mean` |
| 653; 19; 7 | `n_closures`; `floor_blocked.crosses`; `.closures` |
| 13; 2; $693 | `real_weekends.n`; `.closures_with_eligible`; `.sq_m1_usd` |
| 48 of 51 | F08 `REPORT.md` line 7 (text) |
| −14.9%, 651, 20.6% | F01 `REPORT.md` S1 and S2 (text) |
| 152 / 136 / 80 fields | `py/demo/runs/testnet/<id>/compare.json` `fields_compared` |
| 19.0 h | `py/data/oracle_reopen.csv` **at `df11487`**, AMZNc 2026-12-24_2026-12-28, `pre_hours_before_freeze` |

**Launch checks, same command:** each post ≤ 280 characters (raw, and with URLs counted as 23); 6 to 8 posts; each post containing an F08 number also says "historical replay"; spoken pace per video section.

## 5. Numbers that change weekly
- Main text uses pinned results only: F08, F01's report, the testnet runs.
- **Live paths** are `py/data`, `py/params`, `py/results/f03`, `py/schedule`, `research/spike/data/snapshots` and `cre/**/generated`. A map entry using one must name a commit; the value is read with `git show <commit>:<path>`. Without a commit the check fails.
- Any such number in the text carries a date and a link to that commit.
- `widen_w`, |U| and the current closure count do not appear. The README links F03's report at F08's data commit `88b9d5f`, as `/method` does.
- A test changes the live files in a temporary repo and confirms the check still passes. The check needs full git history; a shallow clone gets a clear message.

## 6. ARCHITECTURE.md (about 900 words)
**Figure: reuse `architecture.svg`** (recommended). It is reviewed, matches the site and has one source. Mermaid would be a second version to keep in step. One line under it says the shipped band does not use the perp signal.

Contents: components; phase timeline (link to the F06 note); report envelope (link to `contracts/README.md`); trust model. Every row links to a line at a fixed commit:

| Claim | Contract line |
|---|---|
| Phase comes from the owner's schedule, not from CRE | `BandRegistry.sol:72,164` |
| Only the forwarder can deliver a report; replays are refused | `ReportReceiver.sol:61,68-73` |
| Owner can change forwarder, feed, risk settings and cross venue, with no delay | `ReportReceiver.sol:86`, `GapguardOracle.sol:43`, `GapguardMarket.sol:97-122` |
| No band: borrow price 0, PAUSED | `GapguardOracle.sol:95-98` |
| Stale band: PAUSED | `GapguardOracle.sol:101-105` |
| Borrowing and withdrawing with debt use the risk check | `GapguardMarket.sol:164,174,436-440` |
| Anyone can bid, enlist, clear, settle, claim and sweep | `OpeningCross.sol:136,188,210,219,256,289,326` |
| Only the venue can move collateral into a cross | `GapguardMarket.sol:241-242` |
| Clearing never goes below the reserve | `OpeningCross.sol:276-280` |

**If CRE does not run:**
- *No band at all:* borrowing stops, the cross can't open, and liquidations wait until `crossEndsAt` (one hour after the reopen on the live schedule).
- *Bands stop partway:* they go stale after 2 h and borrowing pauses. Anyone can still enlist and clear.
- *Owner never loaded the window:* the phase stays OPEN and there is **no protection**.

## 7. INTEGRATIONS.md (about 700 words)
Opens with: "Proposals. Nothing here is built, and neither team has reviewed it."
- **Aave V4:** route liquidations during a reopen window; a separate borrow price per spoke; or risk-steward changes that affect new risk only. Links to source lines through `docs/notes/aave-v4-liquidation.md`.
- **Morpho Blue:** market settings are immutable and one price drives borrowing and liquidation. Only the band-aware oracle fits, for new markets only, and it would also lower the liquidation price. The cross would need a wrapper.
- **Production needs:** solve O-12, bid and lot caps, bidder access, DON deployment, owner controls, audits, Aave's licence.

**Fresh checks at build time (read-only pages, no key), each dated:**
| Fact | Official source |
|---|---|
| Aave V4 liquidation rules and dynamic config still as noted | `aave.com/docs/aave-v4/positions/liquidations`; `github.com/aave/aave-v4` `main` against `c1856d5` |
| Aave V4 licence and change date | `LICENSE` in the same repo |
| Morpho: immutable markets, one price, bad debt | `github.com/morpho-org/morpho-blue` `src/Morpho.sol` (`createMarket`, `liquidate`, `_isHealthy`), pinned commit |
| Morpho liquidation bonus formula | `docs.morpho.org/learn/concepts/blue/liquidation/` |
| Morpho stock markets on Robinhood Chain (assets, LLTV) | Morpho's own app or docs; we only have news articles. If not found: "reported" |
| Chainlink 24/7: live, and used by whom | `chain.link/blog/introducing-chainlink-24-7`, `docs.chain.link` |
| Who runs the "Coinbase \<TICKER\>" sources, and any published update rule | Coinbase and Base docs. If none: "we found no published policy as of \<date\>" |
| CRE deployment still needs approval | `docs.chain.link/cre` |

## 8. LIMITATIONS.md (about 800 words)
Grouped, plain words, most important first:
1. **Results:** stuck debt is worse with Gapguard. O-12: in large crashes the auction's minimum price is above the market, so nothing sells. Undecided, and a fix needs a new labelled run.
2. **Model:** daily gaps stand in for oracle gaps; positions don't react; one pool per token; bidders are modelled (`m`); no gas or MEV; about one year of perp history; the positions are small against pool depth.
3. **Oracle:** the update policy is observed, not documented. *(Corrected 2026-12-29: it is published, see L6.)* Example: AMZN's price was already 19.0 h old at the 24 Dec freeze (link at `df11487`).
4. **Trust:** the testnet forwarder checks no signatures, so anyone can submit reports there. No audit, no DON deployment, one owner key, and no protection without a loaded schedule. CRE runs only in simulation, started by hand.
5. **Testnet:** replayed prices, faucet tokens, freely mintable USDC. No exact-match testnet run includes an outside bid; that was shown on a local fork only.
6. **Operations:** O-13 (CRE writes can exceed the gas limit when L1 is expensive), O-14 (one gas check mixes two kinds of gas), O-15 (seven verify lines look identical), O-16 (CRE CLI one version behind), O-17 (a run can't resume after a CRE outage).
7. **Licence**, and **F-001** once you send it.

## 9. CONTEXT.md pass
Nothing is deleted. Old text is struck through or gets a dated note.
| Line | Problem | Fix |
|---|---|---|
| 3 | One check date for the whole file | "Each entry carries its own date" |
| 7 | Seven collateral assets | Point to line 11 (SPCXc is the eighth) |
| 10 | "Chainlink 24/5 feeds" | Superseded by line 12: "Coinbase \<TICKER\>" |
| 30 | Morpho listings, from news only | Date it, "reported", or replace after the fresh check |
| 41 | "Verify on-chain" | Answered by line 42 |
| 42 | "are deviation-triggered" | "consistent with"; no published rule *(corrected 2026-12-29: published, see L6)* |
| 45–46 | Longest pre-freeze age 10.3 h; 12 closures | New entry: 15 closures, 19.0 h, at `df11487` |
| 47–49 | Fit and correlations from 11 closures | "As of 2026-12-06"; link the current report |
| 53, 55, 61 | Market shares from third parties, undated | Add date and source, or "reported" |
| 70 | Nasdaq 23/5 "is scheduled to start" | Past tense, after checking it started |
| 71 | Christmas "upcoming" | Christmas freeze observed; New Year still ahead |
| 103 | CRE access "pending" | Your current status (Q6) |
| 141 | "`contracts/` uses osaka" | **Wrong:** it uses prague |
| 156 | `gapguard.vercel.app` as an origin | Note it is not our site |
| 161 | Windows up to 90000004 | Add: 90000006 has run since |
| 166 | Uniswap CCA chains, undated | Date it, or "reported" |

## 10. Repo fixes
- **DECISIONS:** roadmap F10 "merged (PR #12)", F10b "merged (PR #14)", F11 "built, awaiting review". Add your PageSpeed results to D-027 (19 Dec, mobile, 100 in all four) and D-028 (live site, all 100), marked "owner's run". Add **D-029** for F11: answers, licence, the 20.62% correction.
- **CLAUDE.md:** phase "Phase 2: launched, maintenance", repo map, `gg docs check`, status. Weekly routine unchanged.
- **LICENSE:** MIT, "2026 Adityaraj Paul", plus `NOTICE.md` and `LICENSES/aave-v4-BUSL.txt` (Q1).

## 11. Video script (draft; 120 s)

> **Postponed, not reviewed** (owner, 2026-12-29, L7; O-19). It must follow the README's final wording and K1, K3, K7.
Spoken count treats `$101.2k` as six words. The normal limit is 150 words a minute.

| Time | Shot | On screen | Spoken |
|---|---|---|---|
| 0:00–0:18 | `/`, top | "Feeds stop Friday 8pm to Sunday 8pm ET" | Some lending markets now accept tokenized US stocks as collateral. The stock price feed stops on Friday evening and starts again on Sunday evening. Borrowing and liquidations stay open the whole time. I built Gapguard to see how risky that is. |
| 0:18–0:52 | `/`, scorecard | "Labelled historical replay: a model"; both columns, same size | I replayed 653 past market closures on today's Aave positions. This is a model. Borrowers paid $5.3k in liquidation costs with Gapguard, and $8.0k without it. Lenders lost nothing either way. But $101.2k of debt was stuck at the reopen with Gapguard, and zero without it. It also holds back $448.2k of borrowing per weekend. |
| 0:52–1:27 | `/simulator`: 2020-03-13, then 2025-04-04 | "13 Mar 2020: blocked" / "4 Apr 2025: clears" / "Not evidence" | Here is why. This is the crash of March 2020 in the simulator. The auction has a minimum price, set from the weekend band. Prices reopened below it, so nobody bids and nothing sells. Now April 2025. The price reopens above the minimum. One bid buys all the collateral at one price, and the borrower gets the surplus back. |
| 1:27–1:45 | `/timeline`, stepper | "Testnet, not mainnet evidence" | The same steps ran on Robinhood Chain testnet, with test tokens and replayed prices. Every transaction is linked here. It matched my model exactly, but it is not evidence about mainnet. |
| 1:45–2:00 | README | Site and repo URLs; "Not audited" | Gapguard is not audited and not ready for real money. The next problem is that minimum price. The code and every report are on GitHub. |

211 words as written, 236 as spoken. The fastest section runs at about 138 words a minute.

## 12. X thread (draft; counted by script, longest 275)

> **Postponed, not reviewed** (owner, 2026-12-29, L7; O-19). It must follow the README's final wording and K1, K3, K7.
1. I'm a student and I spent this month building Gapguard: a risk layer for lending markets that take tokenized US stocks as collateral. The stock price feeds freeze every weekend. The loans don't. Here is what I built, what I measured, and what didn't work.
2. First check: could a weekend price gap alone leave lenders with bad debt? Worst gap in 651 market closures since 2015: -14.9% (TSLA). At Aave's current settings, none of the 7 stocks gapped far enough.
3. So I built three parts: a price band while the feed is frozen, a borrowing limit that uses the band's low end, and one auction at the reopen that sells liquidated collateral at a single price.
4. Then a historical replay (a model, not real events): 653 past closures applied to today's Aave positions. Borrowers' liquidation cost: $8.0k without Gapguard, $5.3k with it. Lender loss: $0 in both.
5. What did not work: in that same historical replay, $101.2k of debt was stuck at the reopen with Gapguard, and $0 without it. In big crashes the auction's minimum price sat above the market, so nobody could buy. It also holds back $448.2k of borrowing capacity per weekend.
6. The contracts run on Robinhood Chain testnet with test tokens and replayed prices. The chain matched my model exactly in all three scenarios. That shows the code does what the model says. It is not evidence about mainnet.
7. You can try it. Place your own bids in the auction for a real crash and see it clear, or not: https://gapguard-six.vercel.app/simulator/
8. Code, data and every report, including the bad results: https://github.com/Adityaraj-web/gapguard Not audited, and not for real funds. If you work on lending risk, I'd like to hear what I got wrong.

## 13. Links, build order, tests
**Link check:** relative links, heading anchors and `#L` line links are checked offline as part of `gg docs check`. `gg docs check --external` requests each outside URL once, spaced out, read-only. It is run by hand and never from tests. Its result goes in the PR text.

**Build order, one commit each:**
0. This plan.
1. Number and link check, tests first.
2. Fresh external checks and the CONTEXT pass.
3. LICENSE and notice (after Q1).
4. LIMITATIONS and ARCHITECTURE.
5. INTEGRATIONS.
6. README.
7. Video script and thread.
8. DECISIONS, CLAUDE.md, `py/README.md` command line.
9. Final run, `--external`, then `/tmp/pr-f11.md` after you confirm the build.

**New py tests (about 35):**
- Tokens: currency, percent, minus signs, spelled-out numbers, skipped regions.
- Map: an unmapped number fails; **a number equal to some other field still fails**; wrong field, stale entry, repeated context and `plain` on a `$` amount all fail.
- Sources: a live path without a commit fails; a weekly data change still passes.
- Links: broken file, anchor or line; the wrong Vercel address.
- Launch: 281 characters fails; missing replay label fails; pace.
- The committed docs pass.

| Suite | Baseline | Expected |
|---|---|---|
| forge | 301 | 301 |
| bun | 235 | 235 |
| py | 951 | about 986 (exact count reported) |
| spike | 84 | 84 |
| web unit / test:out | 315 / 57 | 315 / 57 |

All suites run before every commit, independent ones in parallel.

**Final verification:** `gg docs check` passes; changing one README number by hand makes it fail; `git diff main --stat` shows nothing under `contracts/`, `cre/`, `web/`, `py/results`, `py/data` or `py/params`; I open the README on GitHub's renderer only after you push.

## Questions
1. **How should the Aave-derived files be licensed?** *Recommended:* MIT for the repo, with a notice excluding `LiquidationMath.sol`, `aavemath.py` and anything else the build finds, plus Aave's licence text. The wrong `MIT` header stays for now, because F11 may not touch `contracts/`, and even a comment edit changes the bytecode hash `gg demo verify` checks. The notice says so, and a new O-18 tracks the fix.
2. **What is F-001?** *Recommended:* send me its text. Without it I leave it out and say so in the PR.
3. **Which opening: A, B or C?** *Recommended:* A.
4. **Reuse the SVG instead of Mermaid?** *Recommended:* yes.
5. **Does the number check cover all six files?** *Recommended:* yes.
6. **Is CRE deploy access still pending?** *Recommended:* tell me the status; otherwise I write "requested 4 Dec, no update recorded".
7. **For D-028, which pages did you test on PageSpeed, on what date, and was it mobile?** *Recommended:* send these. Otherwise I record only "live site, all 100, owner's run".
8. **Are the first-person lines true for you ("I'm a student", "I spent this month")?** *Recommended:* keep them if so. You review the thread and script before merge in any case.
9. **Should D-009's "≥ 21%" be corrected?** *Recommended:* leave D-009 as written and correct it in D-029.

## Risks
- **Licence.** Publishing a blanket MIT claim is the one mistake here that is hard to take back. The repo is already public with the MIT header.
- **The result reads badly.** A skimmer may see only "$101.2k stuck". The table keeps both sides together, and I won't soften it.
- **Upkeep of the map.** Rewording a sentence means updating its entry. That is the price of refusing chance matches.
- **External facts may have moved** since early December, above all Morpho's listings and Chainlink's coverage. Anything I can't confirm becomes "reported" with a date.
- **Commit links break if history is rewritten.** Don't squash or rebase `main`.

## Owner's answers (2026-12-29)
| Q | Answer |
|---|---|
| Q1 | Yes: MIT for the repo, `NOTICE.md` excluding the Aave-derived files, Aave's licence text taken from commit `c1856d5` (the version we ported). Open O-18 for the headers. |
| Q2 | See K4. |
| Q3 | Opening A, changed by K1. |
| Q4 | Yes, reuse the SVG. |
| Q5 | Yes, all six files. |
| Q6 | CRE deploy access: requested 4 Dec, not granted as of 29 Dec. |
| Q7 | Record "live site, owner's run, all 100, confirmed 29 Dec"; name no pages or device. |
| Q8 | Yes, both first-person lines are true. |
| Q9 | Yes, correct D-009's "≥ 21%" in D-029. |

## Amendments K1–K9 (owner, 2026-12-29; they override the plan)
- **K1. Say what the dollars are.** $8.0k, $5.3k and $101.2k are totals over all 653 closures, not one weekend. Say so in
  the opening, the table caption, the video and thread posts 4 and 5. Beside $101.2k also give the worst single closure
  ($34.3k, `F_gg_worst_closure_stuck`) and say it was all resolved after the market opened. For scale, the README gives
  the liquidatable total ($157.0k, `M1_liquidatable_usd`). Never use these facts to excuse the worse result.
- **K2. Say where the saving is small.** LIMITATIONS and the README's limitations state that the saving comes from modest
  amounts over eleven years of closures, and that only 2 of 13 real closures had eligible positions.
- **K3. The bad-debt claim needs its condition.** "None gapped far enough" and "20.6%" hold at health factor 1.05 and
  normal liquidation execution. Say so in the README and thread post 2, in plain words. If F01's own table shows the same
  result at 1.00, that row may be cited instead.
- **K4. F-001** is the "Follow-up (not F08)" note under D-025 and in F08-plan: the spike snapshot should store the
  on-chain collateral-enabled flag. Without it, F08 inferred the disabled token for 62 positions. Add it to Open as F-001
  and to LIMITATIONS.
- **K5. Licence wording.** `NOTICE.md` states facts only: which files, which source commit, which licence, where its text
  is. No legal conclusions, no claim that our use is approved. Search the whole repo for other derived files, tests and
  Python included, and list what was found and why each is in or out. The README's licence line names the exception.
- **K6. O-18** records the wrong SPDX headers, why F11 leaves them (`gg demo verify` compares bytecode), and that the fix
  gets its own branch soon after F11.
- **K7. Thread post 7** says it is a simulation, and "a real market closure" instead of "a real crash".
- **K8. CLAUDE.md's phase** is "Phase 2: built, launch pending". The owner launches, not F11.
- **K9. External facts:** record the page, the date and what it says. If a page can't be read or doesn't settle it, write
  "reported" or "not found as of <date>". No gaps filled from memory.
- **Build:** steps 0 to 6, then stop and report before the video script and thread.

## Amendments L1–L9 (owner, 2026-12-29, after step 6; they override the plan and K1–K9)
README accepted with these changes. Accepted as reported: the published feed rule, "2015 to 2026" instead of "eleven
years", and F01's health factor 1.00 row (16.65%). Section 4 of Aave's licence stays with the owner; `NOTICE.md` does not
comment on it.

- **Scope.** The video script and the X thread are postponed. F11 closes with the README and the other documents. Step 7
  is skipped.
- **L1. "Run it" works on a fresh clone.** On a clean clone of `main`, py's tests give 4 failures because `contracts/out`
  is missing. State the order: submodules, `forge build`, then the others. Test it on a clone of this branch in a temporary
  folder, with no `.env` and none of our environment variables: run every README command as written, report each result,
  delete the folder. The README names any key or file that is needed and not in the repo.
- **L2. The limit also covers withdrawals.** "Existing loans are not affected" is wrong: withdrawing collateral while in
  debt uses the same limit. Say that the band never triggers a liquidation, and that new borrowing and withdrawing
  collateral both use the limit. Checked against the code.
- **L3.** The range comes from past gaps; an on-chain pool price can make the band wider, never narrower.
- **L4.** Last line: "Its data, hosting and testnet use only free tiers. Built by Adityaraj Paul with Claude Code."
- **L5.** "Large drops", not "large crashes": the seven closures are not all market crashes.
- **L6. Feed correction.** Search docs/, CLAUDE.md, py/, cre/ and web/ for text saying the feeds are not Chainlink's or
  that their update rule is undocumented. Fix docs/ and CLAUDE.md; dated logs get a dated correction and keep the old text.
  List what is found under py/, cre/ or web/ instead of editing it. The correction goes in D-029.
- **L7.** `docs/launch/` is not created. The two drafts stay in this plan (§11, §12), marked postponed.
- **L8.** `gg docs check` passes while the two launch files are absent, and checks them as soon as they exist. Both tested.
- **L9.** D-029 records what F11 closes with, the postponement (Open: O-19), and that acceptance criterion 4 moves with
  the two files. CLAUDE.md's phase is "Phase 2: built, launch pending".
