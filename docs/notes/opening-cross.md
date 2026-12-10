# Opening cross (F06)

Spec: `docs/specs/F06.md`. Plan and owner answers: `docs/specs/F06-plan.md` (§7, §8). Decision: D-022 (amends D-016).
Code: `contracts/src/cross/{CrossMath, OpeningCross, CrossKeeper}.sol`. Independent reference: `py/scripts/ref_cross.py`.

## The mechanism in plain words
At the Sunday resume, every position the weekend gap pushed under HF 1 becomes liquidatable on the same oracle update.
Without a cross, that is a race: each liquidator takes the fixed max bonus and sells into the same thin pool.

The opening cross runs one sealed-budget, uniform-price batch for each (closure, collateral asset):

1. **During the freeze**, anyone escrows USDC with a limit price on a tick ladder that sits below the band. A bid can be
   topped up or withdrawn until the resume.
2. **After the resume**, once the asset's feed has published its first post-resume price, anyone can enlist liquidatable
   positions. The market moves the Aave-mirror seize amount (fee portion included) into the cross as a *lot*, and the
   matching repay becomes pending debt.
3. **At `clearAt`** (`crossEndsAt − settleBuffer`: with the 600 s default, 50 minutes after the resume in every scheduled window, whose cross lasts 60 minutes), anyone calls `clear()`. It
   finds one price `p*`. Every bid strictly above it fills fully, the marginal tick fills pro-rata, and bids below it
   are refunded. No bid pays more than its limit, beyond the A3 rounding bound below.
4. **Settlement:** each lot gets its share of the proceeds and of any unsold collateral. The market repays the pending
   debt from the proceeds, credits any surplus to the borrower, puts any shortfall back on their debt, and returns the
   unsold collateral to the position. Bidders `claim` their collateral and refund.
5. **At `crossEndsAt`** the phase is OPEN again, and anything still liquidatable goes through the normal Aave-mirror
   path.

Every action is permissionless. `CrossKeeper` (CRE report kinds 2 ENLIST and 3 CLEAR) is just one more caller.

## Timeline (one closure, times from the F04 schedule)
```
freezeStart                resumeAt          first post-resume       clearAt              crossEndsAt
 (Fri 20:00 ET)            (Sun 20:00 ET)     feed round (≈0.3–0.9 min) (crossEndsAt − 600 s)  (resume + 60 min)
     |--------- FROZEN ---------|------------------- RESUMING -------------------|------- OPEN ------>
     | bid / topUp / withdraw   | bid / topUp (no withdraw)                       |
     |                          |        | enlist, enlistMany (≤ 64 lots)         |
     |                          |                                   | clear (once, anyone)
     |                          |                                   | settleLots, claim -----------------> (any time)
     |                          | market.liquidate → UseOpeningCross           | normal liquidate
     not cleared by crossEndsAt → EXPIRED: full refunds, every lot returned in full, normal path
```

## Prices and ticks (contract units)
- Prices have 8 decimals. `k = 10^(cDec + 8 − uDec)` (1e20 for an 18-decimal stock against 6-decimal USDC). `q`
  collateral units cost `q·p/k` USDC units.
- **Floor** `= ⌈band.lo · (20_000 − maxBonus) / 10_000⌉`, from the window's **first** band
  (`BandRegistry.firstBandFor`). A later band never moves it. Ticks: `price(i) = floor + i·Δ` with
  `Δ = ⌊anchor · tickBps / 10_000⌋`, for i in [0, 512). A limit at or above the top tick is clamped to it.
- **Reserve** (D-022) `= max(floor, ⌈P · 10_000 / maxBonus⌉)`, with P the oracle's liquidation price read inside
  `clear()`. The walk stops at the reserve, so **the cross never sells below Aave's max-bonus price at the reopened
  oracle price.** Unsold collateral returns to the position.

## Clearing (`CrossMath`)
Supply `S` = the sum of the lots' seized amounts. The walk goes top-down over the non-empty ticks at or above the
reserve, with `A` the budgets strictly above the current tick `m`:
1. If `A·k ≥ S·p_m`, the bids above already buy everything at `p_m`. The result is **BETWEEN**, with
   `p* = ⌈A·k/S⌉ ∈ [p_m, p_prev]`. Bids above m fill fully, and m and everything below are refunded. The spec's tick-only
   rule would have sold more than S here.
2. If `(A + b_m)·k ≥ S·p_m`, the result is **PRO_RATA** at `p* = p_m`. Then `Q_above = ⌊A·k/p*⌋`,
   `Q_t = min(S − Q_above, ⌊b_m·k/p*⌋)` and `R_t = ⌈Q_t·p*/k⌉`. Each bid on tick m gets `⌊budget·Q_t/b_m⌋` and spends
   `⌈budget·R_t/b_m⌉`.
3. Ticks exhausted: no budget at all gives **NO_DEMAND**. `A·k ≥ S·reserve` gives **EXACT** (`p* = ⌈A·k/S⌉`).
   Otherwise the result is **UNDER**: `p* = reserve`, every bid fills, and the rest of S returns.

The other modes: **NO_SUPPLY** (no lots), **EXPIRED** (nobody cleared by `crossEndsAt`) and **NOT_REOPENED** (lots
exist but the feed's latest round is older than the resume at clearing; see the gate below). Lot shares are prefix
floors over the cumulative seized amounts, so the totals are exact in any order and each lot is within one unit of its
exact share.

Every rounding goes against the bidder: floor and p\* round up, `q` rounds down, and pro-rata `spent` rounds up.
Rounding dust (under one unit per bid) is swept to `feeRecipient` only after every bid is claimed and every lot is
settled.

**Bidder bound (amendment A3).** "Never pays above the limit" is not exactly provable once `q` rounds down. The proven
and fuzzed bound is `spent·k ≤ q·limit + p* + 2k`: a bidder's average price is at most their limit, up to one
collateral unit's worth plus two USDC units. Invariant X4 checks it on every claim.

## Lesson 2 redone with tick maths
Spec Lesson 2: supply 1,000 units (alice's lot 600, bob's 400); budgets 118,500 USDC @ $395, 156,000 @ $390,
192,500 @ $385, 111,000 @ $370.

The parameters put these prices on ticks: anchor $400, `tickBps = 25` → Δ = 1e8 ($1). With lo = 38,624,338,624 and
maxBonus 10,550, the floor is ⌈38,624,338,624 × 9,450 / 10,000⌉ = 36,500,000,000 ($365). So $395 is tick 30, $390 tick
25, $385 tick 20 and $370 tick 5. With P = $380 the reserve is ⌈380e8 × 10,000/10,550⌉ = 36,018,957,346, which is below
the floor, so the floor binds.

| Tick | A above | Test | Outcome |
|---|---|---|---|
| 30 ($395) | 0 | (0 + 118,500e6)·1e20 = 1.185e31 < 1e21·395e8 = 3.95e31 | continue |
| 25 ($390) | 118,500e6 | 1.185e31 < 3.9e31; (A + 156,000e6)·1e20 = 2.745e31 < 3.9e31 | continue (703.8 units) |
| 20 ($385) | 274,500e6 | 2.745e31 < 3.85e31; (A + 192,500e6)·1e20 = 4.67e31 ≥ 3.85e31 | **PRO_RATA, p\* = $385** |

Results (from `CrossMath.t.sol::test_lesson2_example`, `py/tests/test_cross_ref.py` and vector `lesson2`):

| Party | Collateral | USDC |
|---|---|---|
| $395 bid | 307,792,207,792,207,792,207 (307.79 units) | spends 118,500.000000 |
| $390 bid | 405,194,805,194,805,194,805 (405.19) | spends 156,000.000000 |
| $385 bid | 287,012,987,012,987,012,988 (287.01) | spends 110,500.000001, refund **81,999.999999** |
| $370 bid | 0 | refund 111,000.000000 |
| alice's lot | sold 600e18, returned 0 | proceeds 231,000.000000 |
| bob's lot | sold 400e18, returned 0 | proceeds 154,000.000001 |

**Rounding deviation from the spec (owner-accepted).** The spec says the $385 bid gets "82,000 USDC back". The
contract refunds one micro-USDC less. The reason: `Q_above = ⌊A·k/p*⌋` rounds down, so the marginal tick takes the
leftover collateral unit (`Q_t` = …988 rather than …987.0…), and `R_t = ⌈Q_t·p*/k⌉` rounds up to 110,500,000,001.
The extra unit goes to the lots (bob's prefix share), never to a bidder. Collateral dust is 0, and USDC dust is 0.

## Reopen gate (amendment A1)
During RESUMING, `GapguardOracle.liquidationPrice` keeps returning the frozen Friday answer until the feed publishes
its first round after `resumeAt` (diagnostic: `test/cross/ReopenGate.diag.t.sol`, which shows 40,588,400,000 held
across the resume). An enlist or a clear before that round would size lots and the reserve off a price the gap has
already made wrong. So the cross reads the asset's feed through `oracle.feedOf(asset)` (a local `IFeedSource`
interface, with no F04 change) and requires `updatedAt ≥ resumeAt`. Until then, `enlist` reverts `PriceNotReopened`,
and `enlistMany` and keeper kind-2 reports skip with reason 1. If lots exist but the feed's latest round is again
older than the resume at clearing (a backdated round), `clear()` records **NOT_REOPENED**: nothing is sold, every lot
returns in full, every bid is refunded, and the normal path applies after `crossEndsAt`.

## Why this is not Uniswap CCA
CCA's clearing maths is the model (the between-tick price `⌈A·k/S⌉` is CCA's). The mechanism differs:
- **Single shot.** One clear at `clearAt`, with no continuous rounds or per-block supply schedule.
- **Withdrawable during the freeze.** Bids are free to leave until the resume and lock only once the price is about to
  matter. CCA bids are locked.
- **No graduation threshold.** There is no "raise at least X or refund everyone". Thin demand sells what it can at or
  above the reserve.
- **Fallback, not refunds to the seller.** Unsold collateral goes back to the borrower's position, and the normal
  Aave-mirror liquidation takes over at `crossEndsAt`. CCA returns tokens to an issuer. Here there is no escrow
  requirement in Aave to break.

## Caps, griefing and spam (demo values; production notes)
- **Bids:** at most 256 active bids per cross. `clear` never loops over bids (it uses tick aggregates and a 2-word
  bitmap, at most 512 steps), so the cap only bounds state. `minBidBudget` (default 10 USDC) makes filling all 256
  slots cost ≥ 2,560 USDC. **On testnet that is no anti-spam:** MockUSDC has an open mint (Q8). Production needs a
  real cost or no cap.
- **Lots:** at most 64 per cross, so one keeper transaction settles a cross (about 130k gas per lot; see the README gas
  table). A griefer with 64 tiny liquidatable positions could take every slot, and the positions left out then wait
  for `crossEndsAt` and the normal path. Production would add a minimum lot value or per-lot pull settlement with no cap.
- **Batches:** `enlistMany` takes at most 32 users. The keeper settles in batches of 8 while `gasleft()` stays above
  `settleGasReserve`.
- **Reentrancy:** every state-changing entry point is `nonReentrant` except `onEnlist`. That is reached only from
  inside `enlist`, gated by `msg.sender == market` and a one-shot expected key `(crossId, user, asset)`. State is written
  before every transfer.
