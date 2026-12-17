# Demo run: 2020-03-13 (2020-03-13_2020-03-16)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: Robinhood Chain testnet (46630)
- network: `robinhood-testnet`; demo window 90000001: freezeStart 1797497813, resumeAt 1797499013, crossEndsAt 1797500213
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
    2 lot(s), supply 1.88679593177138659; 0 demand bid(s); mode NO_DEMAND (nothing sold); price 0; sold 0; raised 0.000000 USDC
    lot b2: repay 207060454 seized 724090270358052429 → sold 0 proceeds 0 returned 724090270358052429 paid 0 unpaid 207060454 surplus 0
    lot b1: repay 331698786 seized 1162705661413334161 → sold 0 proceeds 0 returned 1162705661413334161 paid 0 unpaid 331698786 surplus 0
  AMZN cross: floor 23282624685 (first band lo 24637698079), tick 25301999, reserve 23282624685, resume 23268059532; resume − floor = -14565153 (-5.76 bps of the anchor) → FLOOR-BLOCKED
    1 lot(s), supply 1.192191906448832099; 0 demand bid(s); mode NO_DEMAND (nothing sold); price 0; sold 0; raised 0.000000 USDC
    lot b4: repay 263863714 seized 1192191906448832099 → sold 0 proceeds 0 returned 1192191906448832099 paid 0 unpaid 263863714 surplus 0
  after crossEndsAt: bid2 liquidates b4 AMZN: repay 263863714 seized 1192191906448832099 (fee 5817506401676505)
  after crossEndsAt: bid2 liquidates b2 TSLA: repay 207060454 seized 724090270358052429 (fee 3611851704873896)
  after crossEndsAt: bid2 liquidates b1 TSLA: repay 331698786 seized 1162705661413334161 (fee 6061498708789894)
  totals: lots 3, assets filled 0, surplus 0.000000 USDC to 0 borrower(s), fallback calls 3, bad debt 0, positions under HF 1 after 0
```

## Observed on chain
- risk mode: tb's borrow reverted with `HealthFactorBelowOne(972891949055072678)` at borrow price 33191353861 (transaction reverted: True)
- FROZEN: bid at 31365829399 for 10.000000 USDC placed and withdrawn (TSLA floor 31365829399)
- TSLA cross: 2 lot(s), supply 1.88679593177138659; mode NO_DEMAND (nothing sold), price 0, sold 0, raised 0.000000 USDC; dust 0 USDC units, 0 collateral units
  - lot 0x5de3dffce67d81930319585997c0d18b8604a1e2: sold 0, proceeds 0, returned 724090270358052429, paid 0, unpaid 207060454, surplus 0
  - lot 0xba94c4e610f9cb2ce334f8ffde4cc6db801b086e: sold 0, proceeds 0, returned 1162705661413334161, paid 0, unpaid 331698786, surplus 0
- AMZN cross: 1 lot(s), supply 1.192191906448832099; mode NO_DEMAND (nothing sold), price 0, sold 0, raised 0.000000 USDC; dust 0 USDC units, 0 collateral units
  - lot 0x49269bf2377bfeda32b8ad1376400ae35dc54e5a: sold 0, proceeds 0, returned 1192191906448832099, paid 0, unpaid 263863714, surplus 0
- after crossEndsAt, normal path: 0x49269bf2377bfeda32b8ad1376400ae35dc54e5a AMZN repay 263863714 seized 1192191906448832099 fee 5817506401676505
- after crossEndsAt, normal path: 0x5de3dffce67d81930319585997c0d18b8604a1e2 TSLA repay 207060454 seized 724090270358052429 fee 3611851704873896
- after crossEndsAt, normal path: 0xba94c4e610f9cb2ce334f8ffde4cc6db801b086e TSLA repay 331698786 seized 1162705661413334161 fee 6061498708789894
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
| anchor TSLA | 1 | 75,228 |
| anchor AMZN | 1 | 75,228 |
| seed | 30 | 3,061,031 |
| schedule-demo | 1 | 96,374 |
| cre band freeze | 1 | 593,102 |
| frozen bid + withdraw | 4 | 734,411 |
| over-borrow (expected revert) | 1 | 132,345 |
| cre band mid | 1 | 175,796 |
| cre band late | 1 | 175,808 |
| cre band resume | 1 | 164,620 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre enlist | 2 | 1,901,053 |
| cre clear | 2 | 1,144,204 |
| sweep dust AMZN | 1 | 70,785 |
| sweep dust TSLA | 1 | 70,785 |
| fallback liquidation 0x49269B | 3 | 326,228 |
| fallback liquidation 0x5De3dF | 3 | 326,228 |
| fallback liquidation 0xba94C4 | 3 | 308,293 |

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
| bid2 | 960,749 |
| cre | 4,154,583 |
| deployer | 1,150,944 |
| lender | 145,224 |
| tb | 288,052 |

## Transactions

- anchor TSLA: [0xd76f443e33…](https://explorer.testnet.chain.robinhood.com/tx/0xd76f443e333675db7031f778a22808965c0162e6dc4f92adfcd4bb5550855cfe)
- anchor AMZN: [0x60c57833af…](https://explorer.testnet.chain.robinhood.com/tx/0x60c57833af0e04da6e024bd758a48e6cec07a88c991bb44425f979b58322bd34)
- seed: [0xfe9c0cc7e7…](https://explorer.testnet.chain.robinhood.com/tx/0xfe9c0cc7e7c39f274428f86b0d2c04e66d5305e2afa76cbc65ea8311cc3f903d)
- seed: [0x088c5d0998…](https://explorer.testnet.chain.robinhood.com/tx/0x088c5d09986c8c3769b0336fdc3006f1148c4fc0e3c59be08377e6ebd0a85817)
- seed: [0x60debd9ce5…](https://explorer.testnet.chain.robinhood.com/tx/0x60debd9ce5597e00d0a64218cb4706fa9624934520aaa9558c34c1a684044595)
- seed: [0xe30694496c…](https://explorer.testnet.chain.robinhood.com/tx/0xe30694496c793ef23470614570f4a721c23879ad2537f05635e36b1e75e13c68)
- seed: [0xeecda2d6ea…](https://explorer.testnet.chain.robinhood.com/tx/0xeecda2d6ea5a45a3d25ac57e39acbdb103c57711d7666e4b457a3712b61f0046)
- seed: [0xb5bb066ee9…](https://explorer.testnet.chain.robinhood.com/tx/0xb5bb066ee9576014c4b979abcc43b66a51af05b9bcfe48cdc7fa8183e275b9bd)
- seed: [0xa08261bf8c…](https://explorer.testnet.chain.robinhood.com/tx/0xa08261bf8c4c0167d6a61f2397d754349bf32c0af246724cb0e067ada971811b)
- seed: [0xf5ebdac294…](https://explorer.testnet.chain.robinhood.com/tx/0xf5ebdac294d7b6b6fd44acabecd4e384c685f07e13fb26674e5e604ef10d2424)
- seed: [0x95aa243389…](https://explorer.testnet.chain.robinhood.com/tx/0x95aa243389fbe0312752142eb6cb9e1de89e84f5f14ef3c296e53b6066f48388)
- seed: [0x1b8837b83b…](https://explorer.testnet.chain.robinhood.com/tx/0x1b8837b83b6a28afa9125a9a217285d61b881fa321bce9fb1ccb7e553fa56560)
- seed: [0x8007fe3eb6…](https://explorer.testnet.chain.robinhood.com/tx/0x8007fe3eb6d0f345ef66d52277dbbdf71c8d24987b35a719f65c1c07cfcfb4b4)
- seed: [0xbafd305204…](https://explorer.testnet.chain.robinhood.com/tx/0xbafd30520450df4e3dc3f9a1ee6d39fdc9482a39e4106ac7ecec3fabf1343220)
- seed: [0xbf1936e2d1…](https://explorer.testnet.chain.robinhood.com/tx/0xbf1936e2d1bfd66a6e64e3932cbf12c69ecc1ed58eb614875ed3802c7fd8a035)
- seed: [0x5953efbbd0…](https://explorer.testnet.chain.robinhood.com/tx/0x5953efbbd0b15b287bc331539dad94eeef63d824a3c9bbfd818ebba978c5c097)
- seed: [0x4bf717b572…](https://explorer.testnet.chain.robinhood.com/tx/0x4bf717b572f89c99bde8a756713c63dd0003388b02a2db1c31872c2e4e963dc9)
- seed: [0x83fc22bca3…](https://explorer.testnet.chain.robinhood.com/tx/0x83fc22bca380397001d85a8cbaf9dd603d3a7a3559c6f3786f294beb8c446a84)
- seed: [0xf96dd22885…](https://explorer.testnet.chain.robinhood.com/tx/0xf96dd22885ae78b549b8791693155af13ae5e4263f80af9589b9704d76dde40c)
- seed: [0xe0b98920f6…](https://explorer.testnet.chain.robinhood.com/tx/0xe0b98920f60a59e1f2cc4ce5c11543000ead995d49008186b4ea65e639bcfce2)
- seed: [0xfad4df967f…](https://explorer.testnet.chain.robinhood.com/tx/0xfad4df967f529033568cc67590dfaf53686e796dca6973bf8254c4e7ae2b8538)
- seed: [0x1bbf359577…](https://explorer.testnet.chain.robinhood.com/tx/0x1bbf3595771039b85de71ff841740cd64674107253a98844654796144e722cf1)
- seed: [0x06dc8484f2…](https://explorer.testnet.chain.robinhood.com/tx/0x06dc8484f222f00877f126ccfa900f11f04efe5df3e94dd3e4f54267c5f0fc32)
- seed: [0x592b336d80…](https://explorer.testnet.chain.robinhood.com/tx/0x592b336d80d8229a8761faa77acadcca8809e18082330fd4464549a17c019fc9)
- seed: [0x90f306c3d9…](https://explorer.testnet.chain.robinhood.com/tx/0x90f306c3d9acbc8e9c60dfa0eaafbbcfc48adcc3d42cbe2184cf2af34ddb4d49)
- seed: [0x3837b217fd…](https://explorer.testnet.chain.robinhood.com/tx/0x3837b217fd66295ede9787ee9b2dcdf9aee2df2bec0700a6e6cd9115e2158ba9)
- seed: [0x29c7b56dee…](https://explorer.testnet.chain.robinhood.com/tx/0x29c7b56dee95f2775702fd927c86b1004751cb69ec77092b1d02a698db3c1031)
- seed: [0xf874fd46a4…](https://explorer.testnet.chain.robinhood.com/tx/0xf874fd46a4e99169ca18414d841a5b9655d4bdbd05b4f463d591c97b68e8f247)
- seed: [0x5b9cbc7bb7…](https://explorer.testnet.chain.robinhood.com/tx/0x5b9cbc7bb7c80e3572a1cc6f650f8f241da8759b46d2e0703c7232c970537f95)
- seed: [0xc1917d0e6e…](https://explorer.testnet.chain.robinhood.com/tx/0xc1917d0e6e66e65329b530fd606f6017c9df9580bb5bdd450c4a40808d79e7c0)
- seed: [0xe16defabb8…](https://explorer.testnet.chain.robinhood.com/tx/0xe16defabb82c362d489fc4237b4c4f0627bb4104c3ec9886cfc92af5aa61d701)
- seed: [0x2ab12b6e05…](https://explorer.testnet.chain.robinhood.com/tx/0x2ab12b6e050350a038b6117fb7f9085ecdd747ad16e5a031419cfc2edc5b0c50)
- schedule-demo: [0xd4cf581e8f…](https://explorer.testnet.chain.robinhood.com/tx/0xd4cf581e8f7ad00b772d6bb6fc6b6c189d8101cd6598aa772b7a0c3f2488d0b6)
- cre band freeze: [0xa4987f89ec…](https://explorer.testnet.chain.robinhood.com/tx/0xa4987f89ec541f00b890ca322e2d966eaaa43d6472bc6618efe0cd5319d6ac36)
- frozen bid + withdraw: [0x05fc33c9cc…](https://explorer.testnet.chain.robinhood.com/tx/0x05fc33c9ccc8337b9629737c61774ba48fc8de0be4e387d599050282204862fe)
- frozen bid + withdraw: [0xdd311a6aff…](https://explorer.testnet.chain.robinhood.com/tx/0xdd311a6aff57deff21a7540d982fc11484a22ddb44c5c7f233a934bb9bc7b5ae)
- frozen bid + withdraw: [0x99d98e45e2…](https://explorer.testnet.chain.robinhood.com/tx/0x99d98e45e28217602cb97f020b02c088da0851c06c06d07f9c673a1cc9f2fd17)
- frozen bid + withdraw: [0x9300611d8a…](https://explorer.testnet.chain.robinhood.com/tx/0x9300611d8a45154dd38c873701f6d2a37bc731f20a098ba020306d12a68a715c)
- over-borrow (expected revert): [0xbc44c22903…](https://explorer.testnet.chain.robinhood.com/tx/0xbc44c22903d7b68fc2c89452e9a1b67c92f5b271932853b44cab51a4293b87d6) (reverted, expected)
- cre band mid: [0xf5838b9a26…](https://explorer.testnet.chain.robinhood.com/tx/0xf5838b9a260ef6da2e48992b2a501382ba68f8d95a7b014f8226cd0ebaf30255)
- cre band late: [0x959221ee77…](https://explorer.testnet.chain.robinhood.com/tx/0x959221ee7797e07bf9a755af2546c6e36faadbe0ea04755cc84718ca0e1de084)
- cre band resume: [0x274ab7a7f7…](https://explorer.testnet.chain.robinhood.com/tx/0x274ab7a7f7e6e205b1e909a2ad6a54cc0b1cc7d6cf1ed68d7fb0af91d471fbe4)
- reopen TSLA: [0x9c1522af58…](https://explorer.testnet.chain.robinhood.com/tx/0x9c1522af58af94cdc98382b3ef466f99cb0299fabb91d39c60948c813177e443)
- reopen AMZN: [0x9d981d67b1…](https://explorer.testnet.chain.robinhood.com/tx/0x9d981d67b1a30115f5889e3bf7819b0549f9c47740ed4875107038cb2d0beb8d)
- cre enlist: [0x49b7257c73…](https://explorer.testnet.chain.robinhood.com/tx/0x49b7257c73dcc9d4c10b06728c48a049b6877cb0dc598103cc131e5d926958a0)
- cre enlist: [0xc76b322769…](https://explorer.testnet.chain.robinhood.com/tx/0xc76b3227695b41d2d3d55b4846830403eeb3aa933dedf9d84ad7afe303b0acee)
- cre clear: [0xa185c427c3…](https://explorer.testnet.chain.robinhood.com/tx/0xa185c427c344222f0e9bc51d490254837089abf9156e630c160dae554a33d852)
- cre clear: [0x55fad0958d…](https://explorer.testnet.chain.robinhood.com/tx/0x55fad0958d54f3370ad912b6249d6a3bba60b16ee5205891b07324f8dca38075)
- sweep dust AMZN: [0xa08af8aa29…](https://explorer.testnet.chain.robinhood.com/tx/0xa08af8aa296e63f13c731349c1e61cd17b9c9f9e76a04ce55741cf0b0d17828f)
- sweep dust TSLA: [0x9eafe2e444…](https://explorer.testnet.chain.robinhood.com/tx/0x9eafe2e444f93f942428a9bafe7a171563fca34ea8c2b0e75114a716fc56b717)
- fallback liquidation 0x49269B: [0xd73ef03702…](https://explorer.testnet.chain.robinhood.com/tx/0xd73ef0370259f2af4695cc4fd79786b5ce917c2d4d496441b740809e9c760a7e)
- fallback liquidation 0x49269B: [0x05ff8c7a1a…](https://explorer.testnet.chain.robinhood.com/tx/0x05ff8c7a1a6df6067921e4a9d5c644795aad8ce02e668d6a6e7a22c9cb756e7d)
- fallback liquidation 0x49269B: [0x65891e9a3d…](https://explorer.testnet.chain.robinhood.com/tx/0x65891e9a3dc68261538d636ea4b11416265f4dfb8a197e59ef7e91e3ca5b3bc4)
- fallback liquidation 0x5De3dF: [0x603feb0ec2…](https://explorer.testnet.chain.robinhood.com/tx/0x603feb0ec284b6776065ba9282ddc7521abef53d05132514cc3e26388f112bb1)
- fallback liquidation 0x5De3dF: [0x9b537457a5…](https://explorer.testnet.chain.robinhood.com/tx/0x9b537457a5c6d7b86a431d741401e862b0bbe65befc3dcb437fd464bcde34a68)
- fallback liquidation 0x5De3dF: [0x50b3183827…](https://explorer.testnet.chain.robinhood.com/tx/0x50b31838275a9d1df8df85732e29b1c1c719fd59cad365480366d09b57c69492)
- fallback liquidation 0xba94C4: [0x4a447f92ae…](https://explorer.testnet.chain.robinhood.com/tx/0x4a447f92aec8a55d7fd64a4bd39244a170156348550e8fb73c4ad846c30cf93c)
- fallback liquidation 0xba94C4: [0x285f883d5e…](https://explorer.testnet.chain.robinhood.com/tx/0x285f883d5e32ed01fc4d082e98a0e150da9cff38a8abcc6c7b5716033f8f0bfb)
- fallback liquidation 0xba94C4: [0xc1e5bf9a61…](https://explorer.testnet.chain.robinhood.com/tx/0xc1e5bf9a61d6fd1e52be14a6e05205f1aab765fde802f7f8014f399a36d3c2cf)
