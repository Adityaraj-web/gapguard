# Demo run: 2026-11-20 (2026-11-20_2026-11-23)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: dry run, Anvil fork of 46630 at 127.0.0.1 (no key, no broadcast to a remote RPC)
- network: `local-fork`; demo window 90000003: freezeStart 1797377773, resumeAt 1797378973, crossEndsAt 1797380173
- scenario kind: real-reopen; sources: anchors: py/data/oracle_reopen.csv pre_answer (last oracle answer before the freeze); resume: py/data/oracle_reopen.csv post_answer (first oracle answer after the 20:00 ET resume), j; depth: py/data/depth_summary.csv curve latest_pre_resume (F08 primary depth, Q5); manifest_sha256: 1dc48c30909f188488902b597385aacb906c3fe4d8859bc5a8898325ab484aa6

> fallback band under shipped params; signal path not exercised (Q3, D-023 Q4)
> real oracle reopen (j), not the Yahoo daily gap g

## Expected (predictor, F08 code, before the run)
```
[historical replay on testnet time; testnet values are not mainnet evidence]
scenario 2026-11-20 (2026-11-20_2026-11-23, real-reopen): expected (predictor, F08 code)
  TSLA: anchor 35045000000 → resume 35837923693 (j +2.2626 %)
  AMZN: anchor 25087900000 → resume 25409392845 (j +1.2815 %)
  risk mode: tb borrow 110.890232 USDC at band borrow price 33195142721 → riskHf 972891948167715980 < 1e18 ⇒ revert HealthFactorBelowOne(riskHf) (HF at the frozen anchor would be 1027108050418723986)
  FROZEN: bid1 bids 10.000000 USDC on TSLA at the floor 31369409872 and withdraws it
  TSLA cross: floor 31369409872 (first band lo 33195142721), tick 35045000, reserve 33969595918, resume 35837923693; resume − floor = 4468513821 (+1275.08 bps of the anchor)
    no lots (no TSLA position under HF 1 at the resume price)
  AMZN cross: floor 23085612199 (first band lo 24429219258), tick 25087900, reserve 24084732555, resume 25409392845; resume − floor = 2323780646 (+926.26 bps of the anchor)
    no lots (no AMZN position under HF 1 at the resume price)
  totals: lots 0, assets filled 0, surplus 0.000000 USDC to 0 borrower(s), fallback calls 0, bad debt 0, positions under HF 1 after 0
```

## Observed on chain
- risk mode: tb's borrow reverted with `HealthFactorBelowOne(972891948167715980)` at borrow price 33195142721 (transaction reverted: True)
- FROZEN: bid at 31369409872 for 10.000000 USDC placed and withdrawn (TSLA floor 31369409872)
- TSLA cross: no lots
- AMZN cross: no lots
- surplus withdrawn: 0 USDC units to 0 borrower(s); bad debt added: 0

## Model ↔ chain (E4)
EXACT: every compared field equal in integer units.

## Invariants (read-only, F05 I1–I5, F06 X1–X5)

| check | ok | detail |
|---|---|---|
| I1 usdc accounting | yes | 300000000000 == 300000000000 |
| I2 collateral AMZN | yes | total 3000000000000000000 = Σ users 3000000000000000000 = balance 3000000000000000000 |
| I2 collateral TSLA | yes | total 3500000000000000000 = Σ users 3500000000000000000 = balance 3500000000000000000 |
| I3 borrowers() | yes | 6 owing, 6 listed |
| I3 totalDebt | yes | 1094669118 == 1094669118 |
| I3 totalPending | yes | 0 == 0 |
| I3 totalSurplus | yes | 0 == 0 |
| I4 bad debt never decreases | yes | 0 → 0 |
| I5 lots at current venue | yes | openLots 0, open 0 |
| X3 lots settled once AMZN 90000001 | yes | 1 lots, 0 unsettled |
| X3 lots settled once TSLA 90000001 | yes | 2 lots, 0 unsettled |
| X4 prices AMZN 90000002 | yes | price 23965778658 ≥ reserve 23282624685 ≥ floor 23282624685, sold 1155503094009739080 ≤ 1155503094009739080 |
| X3 lots settled once AMZN 90000002 | yes | 1 lots, 0 unsettled |
| X5 tick aggregates AMZN 90000002 tick 27 | yes | budget 276944484 == 276944484, count 1 == 1 |
| X4 prices TSLA 90000002 | yes | price 32732428360 ≥ reserve 31365829399 ≥ floor 31365829399, sold 1064961610233482096 ≤ 1064961610233482096 |
| X3 lots settled once TSLA 90000002 | yes | 1 lots, 0 unsettled |
| X5 tick aggregates TSLA 90000002 tick 39 | yes | budget 348692596 == 348692596, count 1 == 1 |
| X3 lots settled once TSLA 90000003 | yes | 0 lots, 0 unsettled |
| X1 cross USDC held | yes | 0 == 0 |
| X2 cross AMZN held | yes | 0 == 0 |
| X2 cross TSLA held | yes | 0 == 0 |

## Gas (per step)

| step | txs | gas |
|---|---|---|
| reset | 24 | 1,616,650 |
| anchor TSLA | 1 | 75,228 |
| anchor AMZN | 1 | 75,228 |
| seed | 30 | 2,960,065 |
| schedule-demo | 1 | 82,554 |
| cre band freeze: 2 band(s), closure 90000003, checkpoint freeze | 1 | 568,714 |
| frozen bid + withdraw | 4 | 711,066 |
| over-borrow (expected revert) | 1 | 135,615 |
| cre band mid: 2 band(s), closure 90000003, checkpoint mid | 1 | 168,532 |
| cre band late: 2 band(s), closure 90000003, checkpoint late | 1 | 168,532 |
| cre band resume: 2 band(s), closure 90000003, checkpoint resume | 1 | 157,332 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre clear: CLEAR TSLA closure 90000003 | 1 | 262,582 |
| sweep dust TSLA | 1 | 70,785 |

## Gas (per wallet)

| wallet | gas |
|---|---|
| b1 | 548,817 |
| b2 | 598,580 |
| b3 | 607,930 |
| b4 | 514,617 |
| b5 | 607,930 |
| b6 | 598,330 |
| bid1 | 766,861 |
| bid2 | 55,795 |
| cre | 1,325,692 |
| deployer | 1,049,227 |
| lender | 94,328 |
| tb | 435,232 |

Dry-run fee: tip = 10,000,000 wei, the live 46630 eth_gasPrice at block 165,593,471 (read-only); maxFee = fork base fee + tip.
