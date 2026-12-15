# Demo run: 2025-04-04 (2025-04-04_2025-04-07)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: dry run, Anvil fork of 46630 at 127.0.0.1 (no key, no broadcast to a remote RPC)
- network: `local-fork`; demo window 90000002: freezeStart 1797374976, resumeAt 1797376176, crossEndsAt 1797377376
- scenario kind: historical-gap; sources: anchors: F08 primary freeze snapshot 2026-12-12_freeze_69234122 (Base block 69,234,122): TSLAc/AMZNc oracle prices (Q4); g: py/data/gaps.csv (Yahoo close d_prev → open d_next), F08 resume rule round-half-even(anchor·(1+g)); depth: py/data/depth_summary.csv curve latest_pre_resume (F08 primary depth, Q5); manifest_sha256: 1dc48c30909f188488902b597385aacb906c3fe4d8859bc5a8898325ab484aa6

> chosen by the E3 rule to show the clearing path, not as evidence (F1); evidence: F08, D-025
> rule: candidates: closures with g for TSLA and AMZN, except 2020-03-13, 2024-08-02, 2026-11-20; qualifies iff (a) >= 1 lot, (b) every cross with lots fills and sells its whole supply, (c) >= 1 borrower gets surplus > 0, (d) no position under HF 1 after settlement; rank: assets with a filled cross desc, lots desc, closure date desc; take the first
> ranking: py/demo/scenarios/selection.csv (placeholder wallet addresses, role order)
> fallback band under shipped params (D-023 Q4)

## Expected (predictor, F08 code, before the run)
```
[historical replay on testnet time; testnet values are not mainnet evidence]
scenario 2025-04-04 (2025-04-04_2025-04-07, historical-gap): expected (predictor, F08 code)
  TSLA: anchor 35040999999 → resume 32750595902 (g -6.5364 %)
  AMZN: anchor 25301999999 → resume 23970315789 (g -5.2632 %)
  risk mode: tb borrow 110.877575 USDC at band borrow price 33191353861 → riskHf 972891949055072678 < 1e18 ⇒ revert HealthFactorBelowOne(riskHf) (HF at the frozen anchor would be 1027108051350780353)
  FROZEN: bid1 bids 10.000000 USDC on TSLA at the floor 31365829399 and withdraws it
  TSLA cross: floor 31365829399 (first band lo 33191353861), tick 35040999, reserve 31365829399, resume 32750595902; resume − floor = 1384766503 (+395.18 bps of the anchor)
    1 lot(s), supply 1.064961610233482014; 1 demand bid(s); mode PRO_RATA; price 32732428360; sold 1.064961610233482014; raised 348.587797 USDC
    lot b1: repay 331698786 seized 1064961610233482096 → sold 1064961610233482096 proceeds 348587797 returned 0 paid 331698786 unpaid 0 surplus 16889011
    bid bid1 tick 39 price 32732428360 budget 348692596 → collateral 1064961610233482096 spent 348587797 refund 104799
  AMZN cross: floor 23282624685 (first band lo 24637698079), tick 25301999, reserve 23282624685, resume 23970315789; resume − floor = 687691104 (+271.79 bps of the anchor)
    1 lot(s), supply 1.155503094009739051; 1 demand bid(s); mode PRO_RATA; price 23965778658; sold 1.155503094009739051; raised 276.925314 USDC
    lot b4: repay 263863714 seized 1155503094009739080 → sold 1155503094009739080 proceeds 276925314 returned 0 paid 263863714 unpaid 0 surplus 13061600
    bid bid2 tick 27 price 23965778658 budget 276944484 → collateral 1155503094009739080 spent 276925314 refund 19170
  totals: lots 2, assets filled 2, surplus 29.950611 USDC to 2 borrower(s), fallback calls 0, bad debt 0, positions under HF 1 after 0
```

## Observed on chain
- risk mode: tb's borrow reverted with `HealthFactorBelowOne(972891949055072678)` at borrow price 33191353861 (transaction reverted: True)
- FROZEN: bid at 31365829399 for 10.000000 USDC placed and withdrawn (TSLA floor 31365829399)
- TSLA cross: 1 lot(s), supply 1.064961610233482014; mode PRO_RATA, price 32732428360, sold 1.064961610233482014, raised 348.587797 USDC; dust 0 USDC units, 0 collateral units
  - lot 0xb37155f90518a6032a11f7192ac4c83ac438c266: sold 1064961610233482096, proceeds 348587797, returned 0, paid 331698786, unpaid 0, surplus 16889011
- AMZN cross: 1 lot(s), supply 1.155503094009739051; mode PRO_RATA, price 23965778658, sold 1.155503094009739051, raised 276.925314 USDC; dust 0 USDC units, 0 collateral units
  - lot 0xa4ee39dc3da28df2b6465da9a19109e6eca90de2: sold 1155503094009739080, proceeds 276925314, returned 0, paid 263863714, unpaid 0, surplus 13061600
- surplus withdrawn: 29950611 USDC units to 2 borrower(s); bad debt added: 0

## Model ↔ chain (E4)
EXACT: every compared field equal in integer units.

## Invariants (read-only, F05 I1–I5, F06 X1–X5)

| check | ok | detail |
|---|---|---|
| I1 usdc accounting | yes | 200000000000 == 200000000000 |
| I2 collateral AMZN | yes | total 1844496905990260920 = Σ users 1844496905990260920 = balance 1844496905990260920 |
| I2 collateral TSLA | yes | total 2435038389766517904 = Σ users 2435038389766517904 = balance 2435038389766517904 |
| I3 borrowers() | yes | 4 owing, 4 listed |
| I3 totalDebt | yes | 503059102 == 503059102 |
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
| X1 cross USDC held | yes | 0 == 0 |
| X2 cross AMZN held | yes | 0 == 0 |
| X2 cross TSLA held | yes | 0 == 0 |

## Gas (per step)

| step | txs | gas |
|---|---|---|
| reset | 22 | 1,498,487 |
| anchor TSLA | 1 | 75,228 |
| anchor AMZN | 1 | 75,228 |
| seed | 30 | 2,960,065 |
| schedule-demo | 1 | 82,542 |
| cre band freeze: 2 band(s), closure 90000002, checkpoint freeze | 1 | 568,678 |
| frozen bid + withdraw | 4 | 708,431 |
| over-borrow (expected revert) | 1 | 132,345 |
| cre band mid: 2 band(s), closure 90000002, checkpoint mid | 1 | 168,532 |
| cre band late: 2 band(s), closure 90000002, checkpoint late | 1 | 168,532 |
| cre band resume: 2 band(s), closure 90000002, checkpoint resume | 1 | 157,332 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre enlist: ENLIST TSLA 1 user(s) | 1 | 657,351 |
| cre enlist: ENLIST AMZN 1 user(s) | 1 | 915,727 |
| bids TSLA | 3 | 349,170 |
| bids AMZN | 3 | 344,370 |
| cre clear: CLEAR TSLA closure 90000002 | 1 | 646,350 |
| cre clear: CLEAR AMZN closure 90000002 | 1 | 616,850 |
| claims 0x38449e | 1 | 182,306 |
| claims 0xda49a2 | 1 | 194,606 |
| withdraw surplus | 2 | 89,663 |
| sweep dust AMZN | 1 | 70,785 |
| sweep dust TSLA | 1 | 70,785 |

## Gas (per wallet)

| wallet | gas |
|---|---|
| b1 | 595,252 |
| b2 | 480,417 |
| b3 | 607,930 |
| b4 | 557,845 |
| b5 | 607,930 |
| b6 | 598,330 |
| bid1 | 1,239,907 |
| bid2 | 650,566 |
| cre | 3,899,352 |
| deployer | 1,120,000 |
| lender | 94,328 |
| tb | 431,962 |

Dry-run fee: tip = 10,000,000 wei, the live 46630 eth_gasPrice at block 165,593,107 (read-only); maxFee = fork base fee + tip.
