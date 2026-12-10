# F06 — Opening cross: plan

Branch `f06-opening-cross`. Approved by the owner on 2026-12-10 with the answers and amendments in §8, which take
precedence over §1–§7 where they differ.

## Context
At the resume, every position the gap pushed under HF 1 becomes liquidatable on one oracle update. Today that is a race:
each liquidator takes a fixed bonus and sells into the same thin pool. F06 adds `OpeningCross`. It is a single-shot,
uniform-price batch per (closure, collateral asset). Bidders commit USDC during the freeze. Lots are the Aave-mirror
seize amounts from F05's `enlistToCross`. The surplus goes back to borrowers, and unsold collateral returns to the
position for the normal path after `crossEndsAt`. F06 also adds `CrossKeeper`, a CRE receiver that enlists and clears.
Every function it calls is permissionless. Sources: `docs/specs/F06.md`, D-015, D-016, D-017, D-019, D-021, and the F05
interfaces (`GapguardMarket`, `IGapguardMarket`, `ICrossVenue`).

---

## 1. Scope summary (from the spec) and conflicts

**In scope:** `OpeningCross` (implements `ICrossVenue`), `CrossKeeper is ReportReceiver` (kind 2 ENLIST, kind 3 CLEAR),
unit, fuzz, invariant and end-to-end tests, a gas report, `docs/notes/opening-cross.md`, and edits to CLAUDE.md and the
contracts README. Also in scope: `test/vectors/cross.json` (≥ 40 cases, byte-stable) and an independent Python reference.
**Out of scope:** multi-round or continuous auctions, time priority, allowlists, fees on the cross (spec §2), deploy
scripts (F09), and any change to `GapguardMarket`, `IGapguardMarket`, `LiquidationMath` or `ICrossVenue` (none is needed).

Conflicts found. Each one is an Open question in §7. I don't resolve them myself:

| # | Conflict | Where |
|---|---|---|
| C1 | The spec says the floor is "fixed from the **first** band stored for this window", but `BandRegistry` keeps only the **latest** band per (asset, closureId). A cross that snapshots the band when it opens would let whoever opens it choose the band, and so the floor. F08 §30 assumes the first band. | Q1 |
| C2 | The spec's rule "p\* = the highest **tick** price with B(i)/p_i ≥ S" can sell more than the supply. Example: bids above the clearing tick alone already demand more than S at p_i. Likewise, "undersubscribed ⇒ p\* = floor, all fill" oversells when the lowest bid sits above the floor and demand at the floor is ≥ S. A between-tick price, as in CCA, is needed. | Q2 |
| C3 | The prompt asks for "the band at clearing, and no fresh band ⇒ no floor ⇒ no clear". The spec fixes the floor from the first band and never moves it. In RESUMING the CRE sends no bands (F07: RESUMING → keeper only), so a freshness rule at clearing would block most clears. | Q3 |
| C4 | Fee (F05 Q4): the prompt leaves it open, while spec §2 excludes "fees on the cross (D-017)". D-017's text doesn't list fees. | Q4 |
| C5 | Dust goes to `feeRecipient` (spec §7), and the prompt says no rounding may favour a bidder. My design keeps both (see §3.6), but the market can't receive dust because that would break F05 invariant I1. | Q5 |
| C6 | Spec §3 says the bid carries `maxPrice` ("must sit on a tick, clamped to the top"), while §4 says `bid(asset, tick, budget)`. Also, `clear(asset)` and `settleLots(asset, start, count)` can't address a cross after its window ends, because there is no current window then. | Q6 |
| C7 | The spec doesn't say what happens if nobody clears before `crossEndsAt`. | Q7 |

---

## 2. Diagnostics and gates before building

| Gate | Command (from `contracts/` unless noted) | Pass condition |
|---|---|---|
| G0a F04+F05 baseline | `forge test` | summary shows **186 passed, 0 failed** (any other count is recorded and stops the build) |
| G0b fork baseline | `set -a && . ../.env && set +a && script/fork_parity.sh; echo "exit=$?"` | `exit=0` (read-only, chain 8453; URL never printed) |
| G0c vectors baseline | `git diff --exit-code test/vectors/liquidation.json` after G0a | exit 0 |
| G1 branch | `git rev-parse --abbrev-ref HEAD && git status --porcelain && git log --oneline main..HEAD` | `f06-opening-cross`, empty, empty |
| G2 toolchain | `forge --version; grep -n "solc_version\|evm_version" foundry.toml; git -C lib/openzeppelin-contracts describe --tags; ls lib/openzeppelin-contracts/contracts/utils/ReentrancyGuard.sol` | 0.8.39, prague, v5.7.0, file exists. No new dependency. |
| G3 schedule diag | `cd ../py && uv run python -c "import json;c=json.load(open('schedule/closures_upcoming.json'))['closures'];from datetime import datetime as D;f=lambda s:D.fromisoformat(s.replace('Z','+00:00'));print(min((f(x['cross_ends_utc'])-f(x['resume_utc'])).seconds for x in c))"` | prints `3600`: every window has 60 min > `settleBuffer` (600 s), so `clearAt` is always after `resumeAt` |
| G4 worked example | `python3` one-liner in `docs/notes/opening-cross.md` (integer maths of §3.5) | prints p\* = 38500000000, refund 82000000000, sold 1e21, raised 385000000000 (already checked once while planning) |
| G5 per commit | `forge test` + `git diff --exit-code test/vectors/liquidation.json` | F04/F05 suites stay green, F05 vectors stay byte-identical |
| G6 end of build | G0a–G0c again + `forge coverage --no-match-path "test/fork/**" --report summary` | all green; `fork_parity.sh` exit 0; coverage of `src/cross/*` reported |

---

## 3. Cross design

### 3.1 Identity and snapshot
- `crossId = keccak256(abi.encode(closureId, asset))`. The cross opens **lazily** on the first `bid` or `enlist` of the
  window. It snapshots values once and never changes them afterwards:
  - the window (`resumeAt`, `crossEndsAt`, `clearAt = crossEndsAt − settleBuffer`)
  - the first band of the window: `anchor` and `lo` (via `registry.firstBandFor(asset, closureId)`, Q1)
  - `maxBonus = market.collateralConfig(asset).maxLiquidationBonus`
  - the tick, cap and minimum-budget parameters, and the unit factor `k`
- Owner parameter changes affect only crosses opened later.
- The asset must be a registry asset **and** listed in the market.
- **Units:** prices have 8 decimals, USDC has `uDec` (6), the collateral has `cDec`. `k = 10^(cDec + 8 − uDec)`, which is
  1e20 for an 18-decimal stock. The quantity bought for `x` USDC units at price `p` is `x·k/p`. The value of `q` units is
  `q·p/k`. The constructor/open requires `cDec + 8 ≥ uDec`. All products use OZ `Math.mulDiv` (512-bit intermediates).

### 3.2 Floor and ticks (contract units)
- `floor = ceilDiv(lo · (20_000 − maxBonus), 10_000)`, with `maxBonus` as stored (10,550 → ×9,450/10,000, i.e. 1 − 5.5%).
  It rounds **up**: a higher floor favours borrowers.
- `Δ = anchor · tickBps / 10_000` (floor division; `tickBps` defaults to 10; requires Δ > 0). `price(i) = floor + i·Δ`
  for `i ∈ [0, 512)`.
- The band is the first band of the window (Q1), snapshotted when the cross opens. Staleness later is ignored (Q3).
- **No band for the window → the cross never opens.** `bid` and `enlist` revert `NoBand`. No lot is ever created, so
  the market's `liquidate` reverts `UseOpeningCross` until `crossEndsAt`. After that the normal Aave-mirror path applies
  (D-016 fallback).

### 3.3 Timeline (all times come from the F04 schedule; `t` = block.timestamp)

| Interval | bid / topUp | withdraw | enlist | clear | settleLots / claim |
|---|---|---|---|---|---|
| `freezeStart ≤ t < resumeAt` (FROZEN) | yes | **yes** | no | no | no |
| `resumeAt ≤ t < clearAt` (RESUMING) | yes | **no** (bids lock at `resumeAt`) | yes | no | no |
| `clearAt ≤ t < crossEndsAt` | no | no | no | **once, anyone** | after clear |
| `t ≥ crossEndsAt`, cleared | no | no | no | no | yes |
| `t ≥ crossEndsAt`, not cleared | no | no | no | no (expired, Q7) | yes: full refunds and full collateral return |

The market reopens `liquidate` at `crossEndsAt` (phase OPEN). Lots that are still open keep their collateral and
pending debt out of the market's HF until `settleLots` runs.

### 3.4 Bids
- `bid(asset, maxPrice, budget) → bidId`. Rules:
  - `maxPrice < floor` reverts `BelowFloor`.
  - Above the top tick, the bid is clamped to tick 511.
  - Otherwise the price must sit exactly on a tick, else `OffTick`.
  - `budget ≥ minBidBudget` (default 10 USDC, Q8). The USDC is pulled into escrow (exact-in, as in CCA).
  - At most `maxBidsPerCross = 256` active bids. Withdrawn bids free their slot.
- `topUp(bidId, extra)`: owner of the bid only, before `clearAt`, same tick.
- `withdraw(bidId)`: owner of the bid only, while FROZEN, returns the full budget.
- **Storage per cross:** `tickBudget[512]`, `tickBids[512]` (count), and a 2-word bitmap of non-empty ticks. The
  aggregates are updated on bid, top-up and withdraw, so `clear` never reads individual bids.

### 3.5 Clearing algorithm (deterministic, O(ticks), no per-bid loop)
Let `S` = Σ lot.seized. Walk the non-empty ticks from the top (bitmap msb). Let `A` = the budgets strictly above the
current tick `m`, and `b_m` = tick m's budget.
1. **Above-tick bids already cover S at p_m:** `A·k ≥ S·p_m`. Then `p* = ceilDiv(A·k, S)`, which lies in
   `[p_m, p_prev]`. Every bid above m fills fully. Tick m and every tick below it are refunded (between-tick price, Q2).
2. **Tick m covers the rest:** `(A + b_m)·k ≥ S·p_m`. Then `p* = p_m`. Bids above m fill fully, and tick m fills
   pro-rata.
3. Otherwise set `A += b_m` and continue.
4. **Ticks exhausted:** if `A·k ≥ S·floor`, then `p* = ceilDiv(A·k, S)` and every bid fills fully (exact fill).
   Otherwise the cross is **undersubscribed**: `p* = floor` and every bid fills fully.
   - `S = 0` gives `NO_SUPPLY`: everything is refunded.
   - No bids gives `NO_DEMAND`: all collateral returns.

Aggregates stored at the clear:
- `Q_above = ⌊A·k/p*⌋`.
- At a pro-rata tick: `Q_t = min(S − Q_above, ⌊b_m·k/p*⌋)`, `R_t = ⌈Q_t·p*/k⌉` (≤ b_m), and `B_t = b_m`.
- `Q_sold = Q_above + Q_t` (≤ S).
- `R_lots = A + R_t`. Fully filled bidders spend their whole budget, so the lots receive all of it.

**Per-bid fill** (pull, in `claim`):
- Above the clearing tick (or every bid in the all-fill cases): `spent = budget`, `q = ⌊budget·k/p*⌋`.
- At the pro-rata tick: `q = ⌊budget·Q_t/B_t⌋`, `spent = ⌈budget·R_t/B_t⌉`, refund = budget − spent.
- Below: refund the full budget.

**Rounding table.** Every direction goes against the bidder, and no division favours a bidder over borrowers or lenders:

| Quantity | Direction | Favours |
|---|---|---|
| floor | up | borrower (higher minimum) |
| p\* between ticks | up | borrower (seller) |
| bidder's collateral `q` | down | lots / dust, never the bidder |
| pro-rata `spent` | up (so the refund rounds down) | lots / dust |
| `R_t` | up | lots |
| per-lot sold and proceeds (§3.6) | prefix-floor, exact total | each lot within 1 unit of its exact share; the totals are exact |

**Proven bounds** (each one has a fuzz test):
- every filled bidder has `spent·k ≥ q·p*` (never below p\*) and `spent ≤ budget` (never above their limit, since
  p\* ≤ tick price);
- `Σ q ≤ Q_sold ≤ S`;
- `Σ spent ≥ R_lots`;
- `p* ≥ floor`;
- every filled bidder pays the same p\*, up to a per-bid rounding of less than 1 USDC unit plus 1 collateral unit.

**Worked oversubscribed example** (spec Lesson 2, contract units):
- Parameters: cDec 18, uDec 6, k = 1e20, anchor = 400e8, `tickBps = 25` → Δ = 1e8 ($1), lo = 38,624,338,624 → floor =
  36,500,000,000 ($365).
- Bids: 118,500 USDC @ $395 (i 30), 156,000 @ $390 (i 25), 192,500 @ $385 (i 20), 111,000 @ $370 (i 5).
- Lots: alice 600e18 and bob 400e18, so S = 1e21.

Walk:
- i 30: A = 0. Case 2 fails: 118,500e6·1e20 < 1e21·395e8.
- i 25: A = 118,500e6. Case 1 fails, and case 2 fails (274,500e6·1e20 = 2.745e31 < 3.9e31). Demand is 703.8 units.
- i 20: A = 274,500e6. Case 1 fails (2.745e31 < 3.85e31). Case 2 holds (4.67e31 ≥ 3.85e31) → **p\* = 385e8**, 1,212.99
  units demanded.

Aggregates:
- Q_above = 712,987,012,987,012,987,012
- Q_t = 287,012,987,012,987,012,988
- R_t = 110,500,000,000
- Q_sold = 1e21 (the supply clears exactly)
- R_lots = 385,000,000,000

Bidders:
- The $395 bid gets 307,792,207,792,207,792,207 (307.79 units). The $390 bid gets 405,194,805,194,805,194,805 (405.19).
- The $385 bid gets 287.01 units and a refund of **82,000 USDC** exactly.
- The $370 bid gets a full refund.
- Collateral dust is 0 and USDC dust is 0.

Lots:
- alice: sold 600e18, proceeds 231,000 USDC. bob: sold 400e18, proceeds 154,000 USDC. Returned 0 each.
- The market then applies each lot's `repay`: the excess goes to `surplusOf`, and a shortfall goes back to `debtOf`.

### 3.6 Lots, settlement and dust
- `enlist(user, asset)` is permissionless, RESUMING and before `clearAt`, at most `maxLotsPerCross = 64`. Steps:
  1. The cross sets a transient expected key `(user, asset)`.
  2. It calls `market.enlistToCross`. The market moves `seized` and calls back `onEnlist`.
  3. `onEnlist` (only the market, the key must match, the closureId must equal the cross's) appends a lot
     `{user, repay, seized, cumSeized, settled}`.
  4. Back in `enlist`, the cross checks that the lot was recorded and that its balance grew by exactly `seized`, then
     clears the key.
- `enlistMany(users[≤32], asset)` pre-checks with market views: listed, collateral > 0, debt > 0, HF < 1, no open lot,
  and the cap. It skips failures with `EnlistSkipped(crossId, user, reason)` and doesn't revert.
- **Allocation (prefix-floor, any order, exact totals):** `cumSold_l = ⌊cumSeized_l·Q_sold/S⌋`,
  `sold_l = cumSold_l − cumSold_{l−1}`, `proceeds_l = ⌊cumSold_l·R_lots/Q_sold⌋ − ⌊cumSold_{l−1}·R_lots/Q_sold⌋`, and
  `returned_l = seized_l − sold_l`. So Σ sold = Q_sold, Σ proceeds = R_lots, and Σ returned = S − Q_sold, exactly.
  Since R_lots ≥ Q_sold·p\*/k, every lot gets proceeds ≥ sold·p\*/k − 1.
- `settleLots(asset, closureId, start, count)` is permissionless and needs a cleared or expired cross. It skips lots
  already settled. For each lot it marks the lot settled first, then calls `forceApprove` and
  `market.settleFromCross(user, asset, proceeds, returned)`. The market pulls the tokens, applies repay, surplus and
  unpaid debt, and runs its bad-debt check. Expired crosses settle with proceeds 0 and the whole lot returned.
- **Dust:** `usdcDust = Σ spent − R_lots` and `collDust = Q_sold − Σ q`. Both are under 1 unit per filled bid: wei of
  collateral and micro-USDC.
  - `sweepDust(asset, closureId)` sends the dust to the cross's `feeRecipient` and emits `DustSwept`. It works only
    when every bid is claimed and every lot is settled, so the dust is exact and no bidder's or borrower's funds are
    touched.
  - Dust can't go to the market: that would break F05 invariant I1 (Q5).

### 3.7 Fee decision (F05 Q4). Recommendation: **A**

| Option | Borrower | Lenders | Bidders | Protocol |
|---|---|---|---|---|
| **A. No fee in the cross:** sell the full `seized` (fee portion included); all proceeds go to the lot. | best: the fee portion is sold for them, so there is more repay and surplus | same debt repaid; slightly less unpaid debt | unchanged | no fee income on cross liquidations |
| B. Collateral fee: `lot.protocolFee` goes to `feeRecipient` at settle and only `seized − fee` is sold | same as Aave | lower repayment, so a little more unpaid debt | less supply | Aave-equivalent income |
| C. USDC fee: `fee/seized` × proceeds goes to `feeRecipient` | between A and B | between | unchanged | income at the clearing price |

A matches spec §2 and keeps `settleFromCross` simple. It also makes "a borrower never loses more than Aave" strictly
true in the borrower's favour. `lot.protocolFee` stays recorded (F05) and goes into the `LotEnlisted` event for F08's
comparison. This would be recorded as D-022.

### 3.8 Triggers, gas and DoS
- `enlist`, `enlistMany`, `clear`, `settleLots`, `claim` and `sweepDust` are all permissionless. `CrossKeeper` (F07's
  keeper handler) calls them as one more caller.
- If nobody enlists, nothing changes until `crossEndsAt`, then the normal path applies. If nobody clears before
  `crossEndsAt`, the cross expires (Q7).
- **Bounds:**
  - `clear`: ≤ 512 bitmap steps and ≤ 256 tick SLOADs. Nothing loops over bids or lots.
  - `enlistMany` ≤ 32 users.
  - `settleLots` loops over `count` lots, and the lot cap is 64.
  - Claims are pull (one bid each). Nothing loops over a user-controlled array without a cap.
- **Why the caps are safe for the demo, and what production would change:**
  - Bids: nothing loops over bids, so the cap only bounds state. A spammer could fill the 256 slots with tiny bids, so
    `minBidBudget` makes that cost ≥ 2,560 USDC (Q8). Production would drop the cap.
  - Lots: 64 lots fit in one keeper transaction, since each settle is about 100k gas (to be measured). Production would
    use per-lot pull settlement with no cap.
  - A griefer with 64 tiny liquidatable positions could fill the lot slots. The positions left out wait for
    `crossEndsAt`. Production would add a minimum lot value or no cap. This is noted in the notes doc.
- **Reentrancy and CEI:** OZ `ReentrancyGuard` (as in F05) on every state-changing external function of `OpeningCross`
  and `CrossKeeper`, except `onEnlist`.
  - `onEnlist` is reached only re-entrantly from `enlist`, so it is gated by `msg.sender == market` plus the transient
    expected key. It writes the lot record only.
  - Every other function writes its state before any token transfer or market call.
  - `clear` makes no external calls except views. External calls go only to the immutable market, registry, USDC and
    the listed asset.

---

## 4. Files

**Add:**
- `contracts/src/cross/CrossMath.sol` (pure library). Functions:
  - `floorPrice`, `tickSize`, `tickPrice`, `priceToTick`
  - `step` (one clearing step for the walk; used by the contract and by the tests on memory arrays)
  - `finish`, `fill(bid) → (q, spent, refund)`
  - `lotShare(cumSeizedPrev, cumSeized, S, Q_sold, R_lots) → (sold, proceeds, returned)`
- `contracts/src/interfaces/IOpeningCross.sol`: the structs, events, errors and views:
  - **Structs:** `Cross` (snapshot + result), `Bid`, `Lot`, `Result`.
  - **Events:** `CrossOpened(crossId, asset, closureId, anchor, lo, maxBonus, floor, tickSize, clearAt, crossEndsAt)`,
    `BidPlaced(crossId, bidId, bidder, tick, price, budget)`, `BidToppedUp(bidId, extra, budget)`,
    `BidWithdrawn(bidId, budget)`, `LotEnlisted(crossId, lotIndex, user, repay, seized, protocolFee, cumSeized)`,
    `EnlistSkipped(crossId, user, reason)`, `Cleared(crossId, mode, price, clearingTick, supply, sold, raised, qTick,
    rTick, bTick)`, `LotSettled(crossId, lotIndex, user, sold, proceeds, returned)`, `Claimed(bidId, bidder, collateral,
    refund)`, `DustSwept(crossId, usdc, collateral, to)`, and the parameter events.
  - **Errors:** `NoBand`, `NotAsset`, `BelowFloor`, `OffTick`, `BudgetTooSmall`, `BidCapReached`, `LotCapReached`,
    `BiddingClosed`, `WithdrawClosed`, `EnlistClosed`, `ClearTooEarly`, `CrossExpired`, `AlreadyCleared`,
    `NotSettleable`, `NotBidder`, `AlreadyClaimed`, `NotMarket`, `UnexpectedEnlist`, `BadEnlistTransfer`, `BadBatch`,
    `OutstandingClaims`, `BadParams`.
- `contracts/src/cross/OpeningCross.sol` (`ICrossVenue`, `IOpeningCross`, `Ownable`, `ReentrancyGuard`):
  - **Constructor:** `(IGapguardMarket market, IBandRegistry registry, IERC20 usdc, address feeRecipient)`.
  - **Actions:** `bid`, `topUp`, `withdraw`, `enlist`, `enlistMany`, `onEnlist`, `clear(asset)` (current window),
    `settleLots(asset, closureId, start, count)`, `claim(bidId)`, `sweepDust(asset, closureId)`.
  - **Owner setters:** `setTickBps`, `setSettleBuffer`, `setCaps` (≤ 256 / 64), `setMinBidBudget`, `setFeeRecipient`.
  - **Views:** `crossOf`, `crossIdOf`, `bidOf`, `lotAt`, `lotCount`, `tickBudget`, `previewClaim`, `previewLot`,
    `clearAtOf`.
- `contracts/src/cross/CrossKeeper.sol` (`ReportReceiver`), with `_handle`:
  - kind 2 decodes `(address asset, address[] users)` (≤ 32) and calls `enlistMany`. Skips come through as the cross's
    events plus `KeeperEnlist(asset, enlisted, skipped)`.
  - kind 3 decodes `(address asset, uint64 closureId)`. It calls `clear` if the cross isn't cleared yet (`WrongClosure`
    if the closureId isn't the current window's), then `settleLots` in batches of 8 while
    `gasleft() > settleGasReserve` (default 300k).
  - Any other kind reverts `UnsupportedKind`. The envelope and replay protection are F04's, inherited unchanged.
- Tests: see §5. Docs: `docs/notes/opening-cross.md`. Python reference: `py/scripts/ref_cross.py` +
  `py/tests/test_cross_ref.py` (Q9).

**Change:**
- If Q1 is approved: `contracts/src/BandRegistry.sol` + `IBandRegistry.sol` get an additive
  `firstBandFor(asset, closureId)`. `_handle` writes `_firstBands` once, on the first band per (asset, closureId).
  There's one extra SSTORE on the first report only. Existing behaviour and events are unchanged.
- `contracts/README.md` (F06 section, gas table, Deviations), `CLAUDE.md` (repo map, commands, status),
  `docs/DECISIONS.md` (D-022 plan answers, roadmap row), `docs/CONTEXT.md` only if a fact changes.

**Unchanged:** GapguardMarket, IGapguardMarket, ICrossVenue, LiquidationMath, GapguardOracle, ReportReceiver,
`fork_parity.sh`, `liquidation.json`, F05's MockCrossVenue and its invariants.

---

## 5. Tests (`contracts/test/cross/`, MarketFixture-based: real BandRegistry, oracle, ReplayFeed and market)

**CrossMath.t.sol (unit + fuzz):**
- `test_floor_units` (10550 → ×9450, ceil)
- `test_ticks_ladderAndClamp`, `test_priceToTick_offTick_belowFloor`
- `test_lesson2_example` (the exact numbers of §3.5)
- `test_betweenTickPrice_case1` (shows the spec's tick-only rule would oversell)
- `test_exactFill`, `test_undersubscribed_floor`, `test_noBids`, `test_noSupply`, `test_tieAtMargin_proRataManyBids`
- `test_lotShare_prefixExact`
- `testFuzz_clear_vsBruteForce`: against a naive O(price-grid) reference in the test, with exact comparisons through
  `Math.mulDiv`
- `testFuzz_fill_bounds`: spent ≤ budget, `spent·k ≥ q·p*`, Σq ≤ Q_sold ≤ S, Σspent ≥ R_lots, p\* ≥ floor
- `testFuzz_lotShare_sums`

**OpeningCross.t.sol (unit, timing and access):**
- `test_bid_belowFloor_reverts`, `test_bid_aboveTop_clamped`, `test_bid_noBand_reverts`, `test_bid_minBudget`,
  `test_bid_cap`
- `test_withdraw_frozen_ok`, `test_withdraw_resuming_reverts`, `test_topUp_rules`
- `test_enlist_outsideResuming_reverts`, `test_enlist_afterClearAt_reverts`, `test_enlist_lotCap`,
  `test_enlistMany_skipsIneligible`, `test_enlistMany_over32_reverts`
- `test_onEnlist_onlyMarket`, `test_onEnlist_unexpected_reverts`
- `test_clear_beforeClearAt_reverts`, `test_clear_twice_reverts`, `test_clear_afterCrossEndsAt_expired`
- `test_settleLots_idempotentBatches`, `test_claim_once`, `test_sweepDust_onlyWhenComplete`
- `test_firstBandFixesFloor` (a later band doesn't move the floor), `test_staleBandAtClear_stillClears`
- `test_reentrancy_tokenCallbackBlocked`, `test_params_snapshotPerCross`

**OpeningCross.e2e.t.sol (real F04/F05 stack, bands via `onReport`):**
- `test_e2e_oversubscribed_surplus`: freeze → band → bids and a withdraw → RESUMING → `liquidate` reverts
  `UseOpeningCross` → kind 2 report enlists (one ineligible user skipped) → stale band → `clearAt` → kind 3 report clears
  and settles → claims → `withdrawSurplus` → `crossEndsAt` → the normal `liquidate` works
- `test_e2e_undersubscribed_partialReturn_thenFallback`
- `test_e2e_noBids_allReturned_fallbackAfterCrossEndsAt`
- `test_e2e_lowPrice_partialRepay_unpaidBackToDebt`
- `test_e2e_noBandWindow_liquidationWaitsForCrossEndsAt`
- `test_e2e_twoAssets_multiLotBorrower`
- `test_borrowerNeverWorse`: per lot, `repaid + surplus ≥ sold·p*/k − 1` and `seized ≤ Aave-mirror seize` (the same
  `LiquidationMath` call at the same block)

**CrossKeeper.t.sol:**
- envelope checks (wrong sender, selector, old, future, replay, stale scheduledAt, unknown kind)
- kind 2 skip behaviour
- kind 3: clears, settles in batches, and runs again with nothing left to clear
- an already-cleared cross is settled without reverting

**invariant/CrossInvariants.t.sol + CrossHandler.sol** (bid, topUp, withdraw, enlist, enlistMany, clear, settle,
claim, sweep, price moves, bands, warp across two windows). After every step:
- **X1 (USDC):** for each cross, balance share = unclaimed refunds + unsettled lot proceeds + dust. Overall
  `usdc.balanceOf(cross) == Σ` over crosses, and Σ budgets in = paid to lots + refunds + dust swept + held.
- **X2 (collateral):** `balanceOf(cross) ==` unsettled lots' seized (before clear) / unreturned + unclaimed (after). Σ
  seized = sold + returned.
- **X3:** every lot is settled once; `market.openLots ==` Σ unsettled lots; `lotOf` is empty after settle.
- **X4:** p\* ≥ floor; no claimed bidder pays above their limit; uniform price within the bound.
- **X5:** the tick aggregates and bitmap equal the active bids.
- **I1–I5 of F05** with OpeningCross as the venue (the same assertions as `MarketInvariants`).

**CrossVectors.t.sol:** writes or checks `test/vectors/cross.json`, ≥ 40 cases:
- no bids, no supply, all bids below the clearing price, exact fill, oversubscribed, undersubscribed
- between-tick (case 1), ties at the margin (1, 2 and 7 bids), every bid on one tick
- top-tick clamp, 1 lot, 64 lots, multiple borrowers
- multi-lot borrower (two assets), 6-decimal collateral, tiny budgets (dust)
- Lesson 2, a stale band at clearing (floor unchanged), an expired cross

`GG_WRITE_VECTORS=1 forge test --match-contract CrossVectors` writes the file. Plain `forge test` requires byte equality
(the F05 pattern).

**Python reference:** `py/tests/test_cross_ref.py` checks Lesson 2 and every case in `cross.json` with an independent
`fractions.Fraction` implementation of §3.5–3.6. Integers must match exactly, and the rational bounds must hold.

**CrossGas.t.sol:** `clear` with 256 bids on ticks 0, 2, …, 510 (all 512 bitmap steps), `settleLots` per lot (1, 8, 64),
`bid`, `claim` and `enlist`. The numbers are logged and go in the PR text.

---

## 6. Commit sequence (feature branch only; never push, merge, rebase or switch to `main`)
Each message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
1. `docs(f06): plan and owner answers (D-022)`: `docs/specs/F06-plan.md` and the DECISIONS entry
2. `test(f04): firstBandFor keeps the first band of a window`, then `feat(f04): BandRegistry.firstBandFor` (only if Q1 is approved)
3. `test(f06): CrossMath clearing, fills and lot shares` (with a reverting stub), then `feat(f06): CrossMath uniform-price clearing`
4. `test(f06): independent Python reference for the clearing (py/scripts/ref_cross.py)`
5. `test(f06): OpeningCross bids, timing and access`, then `feat(f06): OpeningCross venue`
6. `test(f06): end-to-end cross on the real F04/F05 stack`
7. `test(f06): cross invariants and F05 I1–I5 with the real venue`
8. `test(f06): cross vectors for F08 (cross.json)` + the pytest check of the vectors
9. `test(f06): CrossKeeper envelope, enlist and clear`, then `feat(f06): CrossKeeper (kinds 2 and 3)`
10. `test(f06): gas report for clear and settleLots`
11. `docs(f06): opening-cross notes, contracts README, CLAUDE.md`

At the end, after the owner confirms the build: `/tmp/pr-f06.md` (not committed), with the gas table, gates and
deviations.

## Verification
G0–G6 in §2. Final run: `forge test` (186 + the F06 tests, 0 failed), F05 vectors byte-identical, `cross.json` byte-stable
on rerun, `cd py && uv run pytest` green, `script/fork_parity.sh` exit 0, and coverage of `src/cross/*` reported. No
broadcasts and no deploy scripts.

---

## 7. Open questions (my recommendation first)
- **Q1 First band (C1).** Recommend an additive `BandRegistry.firstBandFor(asset, closureId)`. It is stored once per
  window, so the floor can't be chosen by whoever opens the cross. It matches spec §3 and F08 §30, and adds one SSTORE on
  the first report. Alternative: no F04 change, and snapshot the latest band when the cross opens (whoever opens it can
  pick the floor).
- **Q2 Clearing price (C2).** Recommend the CCA-style between-tick price `p* = ⌈A·k/S⌉` when the bids above the margin
  already cover S, and the same rule at the floor. Lesson 2 is unchanged (p\* = 385). Alternative: keep spec's tick-only
  price and fill bids above the margin pro-rata too. That breaks "bids above the clearing tick fill fully".
- **Q3 Band freshness at clearing (C3).** Recommend the spec's rule: the floor comes from the first band and
  staleness at clearing is ignored. No band in the window means no cross, and liquidation waits for `crossEndsAt`.
  Alternative: the prompt's "no fresh band ⇒ no clear". It would block most clears because the CRE sends no bands in
  RESUMING.
- **Q4 Fee (C4).** Recommend option A (no fee in the cross; the full seized amount is sold for the borrower). Record it
  as D-022.
- **Q5 Dust (C5).** Recommend `sweepDust` to the cross's own `feeRecipient` once every bid is claimed and every lot is
  settled. Dust is under 1 unit per bid.
- **Q6 API (C6).** Recommend `bid(asset, maxPrice, budget)`: below the floor reverts, above the top clamps, otherwise
  it must sit on a tick. After the window, functions take `(asset, closureId)`. `clear(asset)` stays tied to the
  current window.
- **Q7 Nobody clears by `crossEndsAt`.** Recommend that the cross expires: bidders get full refunds, lots return in
  full via `settleLots`, and the normal path applies. Alternative: allow a late clear at a price that may be stale.
- **Q8 Bid spam.** Recommend `minBidBudget`, owner-set, default 10 USDC (testnet). It isn't in the spec.
- **Q9 Python reference location.** Recommend `py/scripts/ref_cross.py` + `py/tests/test_cross_ref.py`, test-only. F08
  may turn it into its `cross.py`. Alternative: a Solidity-only brute-force reference, which keeps `py/` untouched.
- **Q10 Floor vs the oracle price at the resume.** If demand is thin, p\* can fall below `liquidationPrice/maxBonus`.
  The borrower then does worse than an Aave liquidation at the oracle price, though never worse at the same price.
  Recommend the spec's fixed floor; F08 measures this. Alternative: `floor = max(band floor, liquidationPrice/maxBonus)`
  at clear.
- **Q11 Example ticks.** Lesson 2 needs Δ = $1 to put 370, 385, 390 and 395 on ticks with anchor 400, so the test uses
  `tickBps = 25` (the default stays 10). OK?

---

## 8. Owner answers and amendments (2026-12-10)

### Answers
- **Q1** Yes: additive `BandRegistry.firstBandFor(asset, closureId)`, stored once on the first band per (asset,
  closureId). Existing F04 tests, events and behaviour unchanged.
- **Q2** Yes: CCA-style between-tick price `p* = ⌈A·k/S⌉`, including at the floor (now: at the reserve).
- **Q3** Yes: the floor comes from the first band; staleness at clearing is ignored. The prompt's "no fresh band ⇒ no
  clear" is withdrawn.
- **Q4** Option A: no fee in the cross. D-022 notes that D-017's text doesn't list fees and spec §2 does.
- **Q5** Yes: `sweepDust` as designed.
- **Q6** Yes: `bid(asset, maxPrice, budget)`; post-window functions take `(asset, closureId)`.
- **Q7** Yes: expire. Full refunds, full lot return, then the normal path.
- **Q8** Yes: `minBidBudget` defaults to 10 USDC. MockUSDC's open mint means it is no anti-spam on testnet; production
  needs a real cost or no cap.
- **Q9** Yes: `py/scripts/ref_cross.py` + `py/tests/test_cross_ref.py`, written from the §3.5–3.6 maths with
  `fractions.Fraction`, not translated from the Solidity.
- **Q10** Changed: **clearing reserve**. `reserve = max(floor, ⌈P · 10_000 / maxBonus⌉)`, where P is the oracle's
  liquidation price read inside `clear()` (reopened per A1). Clearing uses `reserve` wherever §3.5 uses `floor`: the
  walk stops at the reserve, and bids on ticks below it are refunded. Placement still uses the band floor and the
  ticks. Collateral left unsold by the reserve returns, and the normal path applies after `crossEndsAt`. The guarantee:
  **the cross never sells below Aave's max-bonus price at the reopened oracle price.** `Cleared` and `cross.json`
  carry floor, P and reserve.
- **Q11** Yes: `tickBps = 25` in the Lesson 2 test only.

### Amendments
- **A1 Reopen gate.** A diagnostic comes first: what GapguardOracle returns for liquidationPrice/quote in RESUMING
  before the feed's first post-resume update, and whether F04 exposes the feed's `updatedAt`. The rule follows from it:
  - `enlist` reverts `PriceNotReopened` until the asset's feed has `updatedAt ≥ resumeAt`. `enlistMany` skips the user
    with that reason.
  - `clear()` reads P only under the same condition. If the feed hasn't reopened, no lot can exist, so the result is
    NO_SUPPLY.
  - Any change this needs to an F04/F05 contract is shown to the owner first.
  - Tests: enlist at `resumeAt` with a pre-resume feed reverts; enlist after a post-resume update works; the e2e tests
    use a ReplayFeed update.
- **A2** `test_borrowerNeverWorse` checks, per lot, `proceeds ≥ sold·reserve/k − 1` and `reserve ≥ P·10_000/maxBonus`.
  A second e2e test covers thin demand below the reserve: the collateral returns, and after `crossEndsAt` the normal
  `liquidate` matches LiquidationMath at that block.
- **A3 Per-bid overpay bound**, stated and fuzzed: `spent ≤ budget` and `spent·k ≤ q·limitPrice + p* + 2k`. In
  words, a bidder pays at most the value of what they receive at their limit price, plus the value of one collateral
  unit at p\*, plus 2 USDC units.
  - Derivation, full fill: `q = ⌊budget·k/p*⌋ > budget·k/p* − 1`, so `spent·k < (q+1)·p* ≤ q·limit + p*`.
  - Derivation, pro-rata (limit = p\*): `q > b·Q_t/B_t − 1`, `spent < b·R_t/B_t + 1` and `R_t < Q_t·p*/k + 1`, so
    `spent·k < q·p* + p* + b·k/B_t + k ≤ q·p* + p* + 2k`.
  - This replaces "never above their limit" in the notes.
- **A4** `cross.json` adds: the reserve binds above the floor; the reserve sits below the floor (a crash below
  band.lo); the feed has not reopened at clear (NO_SUPPLY). Still ≥ 40 cases, byte-stable.
- **A5** G5 also runs `script/fork_parity.sh` after commit 2 (the BandRegistry change).

### Stop conditions (as in F05)
- Any F04/F05 regression.
- F05 vectors not byte-identical.
- An invariant failure that the spec can't explain.
- A needed change to GapguardMarket, IGapguardMarket, LiquidationMath or ICrossVenue.
- After A1's diagnostic, show the finding before commit 5.
- At the end, stop with the verification summary before writing `/tmp/pr-f06.md`.
