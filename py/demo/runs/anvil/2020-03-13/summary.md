# Demo run: 2020-03-13 (2020-03-13_2020-03-16)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: dry run, Anvil fork of 46630 at 127.0.0.1 (no key, no broadcast to a remote RPC)
- network: `local-fork`; demo window 90000001: freezeStart 1797372117, resumeAt 1797373317, crossEndsAt 1797374517
- scenario kind: historical-gap; sources: anchors: F08 primary freeze snapshot 2026-12-12_freeze_69234122 (Base block 69,234,122): TSLAc/AMZNc oracle prices (Q4); g: py/data/gaps.csv (Yahoo close d_prev → open d_next), F08 resume rule round-half-even(anchor·(1+g)); depth: py/data/depth_summary.csv curve latest_pre_resume (F08 primary depth, Q5); manifest_sha256: 1dc48c30909f188488902b597385aacb906c3fe4d8859bc5a8898325ab484aa6

> fallback band under shipped params (D-023 Q4)
> F08 (D-025) counts this closure among the floor-blocked crosses; O-12 handled by option A, D-022 unchanged

## Expected (predictor, F08 code, before the run)
```
[historical replay on testnet time; testnet values are not mainnet evidence]
scenario 2020-03-13 (2020-03-13_2020-03-16, historical-gap): expected (predictor, F08 code)
  TSLA: anchor 35040999999 → resume 30097231900 (g -14.1085 %)
  AMZN: anchor 25301999999 → resume 23268059532 (g -8.0387 %)
  risk mode: tb borrow 110.877575 USDC at band borrow price 33191353861 → riskHf 972891949055072678 < 1e18 ⇒ revert HealthFactorBelowOne(riskHf) (HF at the frozen anchor would be 1027108051350780353)
  FROZEN: bid1 bids 10.000000 USDC on TSLA at the floor 31365829399 and withdraws it
  TSLA cross: floor 31365829399 (first band lo 33191353861), tick 35040999, reserve 31365829399, resume 30097231900; resume − floor = -1268597499 (-362.03 bps of the anchor) → FLOOR-BLOCKED
    2 lot(s), supply 1.886795931771386714; 0 demand bid(s); mode NO_DEMAND (nothing sold); price 0; sold 0; raised 0.000000 USDC
    lot b2: repay 207060454 seized 724090270358052429 → sold 0 proceeds 0 returned 724090270358052429 paid 0 unpaid 207060454 surplus 0
    lot b1: repay 331698786 seized 1162705661413334161 → sold 0 proceeds 0 returned 1162705661413334161 paid 0 unpaid 331698786 surplus 0
  AMZN cross: floor 23282624685 (first band lo 24637698079), tick 25301999, reserve 23282624685, resume 23268059532; resume − floor = -14565153 (-5.76 bps of the anchor) → FLOOR-BLOCKED
    1 lot(s), supply 1.192191906448831995; 0 demand bid(s); mode NO_DEMAND (nothing sold); price 0; sold 0; raised 0.000000 USDC
    lot b4: repay 263863714 seized 1192191906448832099 → sold 0 proceeds 0 returned 1192191906448832099 paid 0 unpaid 263863714 surplus 0
  after crossEndsAt: bid2 liquidates b4 AMZN: repay 263863714 seized 1192191906448832099 (fee 5817506401676505)
  after crossEndsAt: bid2 liquidates b2 TSLA: repay 207060454 seized 724090270358052429 (fee 3611851704873896)
  after crossEndsAt: bid2 liquidates b1 TSLA: repay 331698786 seized 1162705661413334161 (fee 6061498708789894)
  totals: lots 3, assets filled 0, surplus 0.000000 USDC to 0 borrower(s), fallback calls 3, bad debt 0, positions under HF 1 after 0
```

## Observed on chain
- risk mode: tb's borrow reverted with `HealthFactorBelowOne(972891949055072678)` at borrow price 33191353861 (transaction reverted: True)
- FROZEN: bid at 31365829399 for 10.000000 USDC placed and withdrawn (TSLA floor 31365829399)
- TSLA cross: 2 lot(s), supply 1.886795931771386714; mode NO_DEMAND (nothing sold), price 0, sold 0, raised 0.000000 USDC; dust 0 USDC units, 0 collateral units
  - lot 0xb10024330f99c1d18bd60837717b0346a3d0cec2: sold 0, proceeds 0, returned 724090270358052429, paid 0, unpaid 207060454, surplus 0
  - lot 0xb37155f90518a6032a11f7192ac4c83ac438c266: sold 0, proceeds 0, returned 1162705661413334161, paid 0, unpaid 331698786, surplus 0
- AMZN cross: 1 lot(s), supply 1.192191906448831995; mode NO_DEMAND (nothing sold), price 0, sold 0, raised 0.000000 USDC; dust 0 USDC units, 0 collateral units
  - lot 0xa4ee39dc3da28df2b6465da9a19109e6eca90de2: sold 0, proceeds 0, returned 1192191906448832099, paid 0, unpaid 263863714, surplus 0
- after crossEndsAt, normal path: 0xa4ee39dc3da28df2b6465da9a19109e6eca90de2 AMZN repay 263863714 seized 1192191906448832099 fee 5817506401676505
- after crossEndsAt, normal path: 0xb10024330f99c1d18bd60837717b0346a3d0cec2 TSLA repay 207060454 seized 724090270358052429 fee 3611851704873896
- after crossEndsAt, normal path: 0xb37155f90518a6032a11f7192ac4c83ac438c266 TSLA repay 331698786 seized 1162705661413334161 fee 6061498708789894
- surplus withdrawn: 0 USDC units to 0 borrower(s); bad debt added: 0

## Model ↔ chain (E4)
EXACT: every compared field equal in integer units.

## Invariants (read-only, F05 I1–I5, F06 X1–X5)

| check | ok | detail |
|---|---|---|
| I1 usdc accounting | yes | 100000000000 == 100000000000 |
| I2 collateral AMZN | yes | total 1807808093551167901 = Σ users 1807808093551167901 = balance 1807808093551167901 |
| I2 collateral TSLA | yes | total 1613204068228613410 = Σ users 1613204068228613410 = balance 1613204068228613410 |
| I3 borrowers() | yes | 3 owing, 3 listed |
| I3 totalDebt | yes | 295998648 == 295998648 |
| I3 totalPending | yes | 0 == 0 |
| I3 totalSurplus | yes | 0 == 0 |
| I4 bad debt never decreases | yes | 0 → 0 |
| I5 lots at current venue | yes | openLots 0, open 0 |
| X3 lots settled once AMZN 90000001 | yes | 1 lots, 0 unsettled |
| X3 lots settled once TSLA 90000001 | yes | 2 lots, 0 unsettled |
| X1 cross USDC held | yes | 0 == 0 |
| X2 cross AMZN held | yes | 0 == 0 |
| X2 cross TSLA held | yes | 0 == 0 |

## Gas (per step)

| step | txs | gas |
|---|---|---|
| fund | 11 | 231,000 |
| anchor TSLA | 1 | 75,228 |
| anchor AMZN | 1 | 75,228 |
| seed | 30 | 3,061,019 |
| schedule-demo | 1 | 96,374 |
| cre band freeze: 2 band(s), closure 90000001, checkpoint freeze | 1 | 585,814 |
| frozen bid + withdraw | 4 | 734,411 |
| over-borrow (expected revert) | 1 | 132,345 |
| cre band mid: 2 band(s), closure 90000001, checkpoint mid | 1 | 168,532 |
| cre band late: 2 band(s), closure 90000001, checkpoint late | 1 | 168,532 |
| cre band resume: 2 band(s), closure 90000001, checkpoint resume | 1 | 157,332 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre enlist: ENLIST TSLA 2 user(s) | 1 | 987,874 |
| cre enlist: ENLIST AMZN 1 user(s) | 1 | 915,727 |
| cre clear: CLEAR TSLA closure 90000001 | 1 | 632,552 |
| cre clear: CLEAR AMZN closure 90000001 | 1 | 514,200 |
| sweep dust AMZN | 1 | 70,785 |
| sweep dust TSLA | 1 | 70,785 |
| fallback liquidation 0xa4eE39 | 3 | 326,228 |
| fallback liquidation 0xb10024 | 3 | 326,216 |
| fallback liquidation 0xB37155 | 3 | 308,293 |

## Gas (per wallet)

| wallet | gas |
|---|---|
| b1 | 409,302 |
| b2 | 340,902 |
| b3 | 340,902 |
| b4 | 375,102 |
| b5 | 340,902 |
| b6 | 340,902 |
| bid1 | 734,411 |
| bid2 | 960,737 |
| cre | 4,130,563 |
| deployer | 1,381,932 |
| lender | 145,224 |
| tb | 288,052 |

Dry-run fee: tip = 10,000,000 wei, the live 46630 eth_gasPrice at block 165,592,665 (read-only); maxFee = fork base fee + tip.
