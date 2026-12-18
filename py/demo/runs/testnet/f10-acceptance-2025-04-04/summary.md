# Demo run: 2025-04-04 (2025-04-04_2025-04-07)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: Robinhood Chain testnet (46630)
- network: `robinhood-testnet`; demo window 90000006: freezeStart 1797602262, resumeAt 1797603462, crossEndsAt 1797604662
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
    1 lot(s), supply 1.064961610233482096; 1 demand bid(s); mode PRO_RATA; price 32732428360; sold 1.064961610233482096; raised 348.587797 USDC
    lot b1: repay 331698786 seized 1064961610233482096 → sold 1064961610233482096 proceeds 348587797 returned 0 paid 331698786 unpaid 0 surplus 16889011
    bid bid1 tick 39 price 32732428360 budget 348692596 → collateral 1064961610233482096 spent 348587797 refund 104799
  AMZN cross: floor 23282624685 (first band lo 24637698079), tick 25301999, reserve 23282624685, resume 23970315789; resume − floor = 687691104 (+271.79 bps of the anchor)
    1 lot(s), supply 1.15550309400973908; 1 demand bid(s); mode PRO_RATA; price 23965778658; sold 1.15550309400973908; raised 276.925314 USDC
    lot b4: repay 263863714 seized 1155503094009739080 → sold 1155503094009739080 proceeds 276925314 returned 0 paid 263863714 unpaid 0 surplus 13061600
    bid bid2 tick 27 price 23965778658 budget 276944484 → collateral 1155503094009739080 spent 276925314 refund 19170
  totals: lots 2, assets filled 2, surplus 29.950611 USDC to 2 borrower(s), fallback calls 0, bad debt 0, positions under HF 1 after 0
```

## Observed on chain
- risk mode: tb's borrow reverted with `HealthFactorBelowOne(972891949055072678)` at borrow price 33191353861 (transaction reverted: True)
- FROZEN: bid at 31365829399 for 10.000000 USDC placed and withdrawn (TSLA floor 31365829399)
- TSLA cross: 1 lot(s), supply 1.064961610233482096; mode PRO_RATA, price 32732428360, sold 1.064961610233482096, raised 348.587797 USDC; dust 0 USDC units, 0 collateral units
  - lot 0xba94c4e610f9cb2ce334f8ffde4cc6db801b086e: sold 1064961610233482096, proceeds 348587797, returned 0, paid 331698786, unpaid 0, surplus 16889011
- AMZN cross: 1 lot(s), supply 1.15550309400973908; mode PRO_RATA, price 23965778658, sold 1.15550309400973908, raised 276.925314 USDC; dust 0 USDC units, 0 collateral units
  - lot 0x49269bf2377bfeda32b8ad1376400ae35dc54e5a: sold 1155503094009739080, proceeds 276925314, returned 0, paid 263863714, unpaid 0, surplus 13061600
- surplus withdrawn: 29950611 USDC units to 2 borrower(s); bad debt added: 0

## Model ↔ chain (E4)
EXACT: every compared field equal in integer units.

## Invariants (read-only, F05 I1–I5, F06 X1–X5)

| check | ok | detail |
|---|---|---|
| I1 usdc accounting | yes | 600000000000 == 600000000000 |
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
| X3 lots settled once TSLA 90000004 | yes | 0 lots, 0 unsettled |
| X3 lots settled once TSLA 90000005 | yes | 0 lots, 0 unsettled |
| X4 prices AMZN 90000006 | yes | price 23965778658 ≥ reserve 23282624685 ≥ floor 23282624685, sold 1155503094009739080 ≤ 1155503094009739080 |
| X3 lots settled once AMZN 90000006 | yes | 1 lots, 0 unsettled |
| X5 tick aggregates AMZN 90000006 tick 27 | yes | budget 276944484 == 276944484, count 1 == 1 |
| X4 prices TSLA 90000006 | yes | price 32732428360 ≥ reserve 31365829399 ≥ floor 31365829399, sold 1064961610233482096 ≤ 1064961610233482096 |
| X3 lots settled once TSLA 90000006 | yes | 1 lots, 0 unsettled |
| X5 tick aggregates TSLA 90000006 tick 39 | yes | budget 348692596 == 348692596, count 1 == 1 |
| X1 cross USDC held | yes | 0 == 0 |
| X2 cross AMZN held | yes | 0 == 0 |
| X2 cross TSLA held | yes | 0 == 0 |

## Gas (per step)

| step | txs | gas |
|---|---|---|
| reset | 26 | 1,741,416 |
| anchor TSLA | 1 | 75,228 |
| anchor AMZN | 1 | 75,228 |
| seed | 30 | 2,975,887 |
| schedule-demo | 1 | 82,554 |
| cre band freeze | 1 | 575,990 |
| frozen bid + withdraw | 4 | 711,066 |
| over-borrow (expected revert) | 1 | 135,615 |
| cre band mid | 1 | 175,808 |
| cre band late | 1 | 175,808 |
| cre band resume | 1 | 164,596 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre enlist | 2 | 1,579,574 |
| bids TSLA | 3 | 351,805 |
| bids AMZN | 3 | 334,705 |
| cre clear | 2 | 1,265,874 |
| claims 0xD78c40 | 1 | 182,306 |
| claims 0x786473 | 1 | 177,506 |
| withdraw surplus | 2 | 89,663 |
| sweep dust AMZN | 1 | 70,785 |
| sweep dust TSLA | 1 | 70,785 |

## Gas (per wallet)

| wallet | gas |
|---|---|
| b1 | 716,060 |
| b2 | 601,225 |
| b3 | 618,325 |
| b4 | 670,893 |
| b5 | 610,565 |
| b6 | 600,965 |
| bid1 | 1,245,177 |
| bid2 | 512,211 |
| cre | 3,937,650 |
| deployer | 1,120,024 |
| lender | 94,328 |
| tb | 435,232 |

## Transactions

- reset: [0x084a7edb37…](https://explorer.testnet.chain.robinhood.com/tx/0x084a7edb37e0a890410c1c80f82c419237dd5d42f074ed0cc2a592fb3caa047e)
- reset: [0xa60a9dd86d…](https://explorer.testnet.chain.robinhood.com/tx/0xa60a9dd86dc4428f50b3dad4be7743def35d8fb4856a08e835861991dfc74c98)
- reset: [0x043fe96deb…](https://explorer.testnet.chain.robinhood.com/tx/0x043fe96deb859c69c4bb0d78d8ce1b9dc730ce250106c70dba080c36356d21c1)
- reset: [0xc834e1b847…](https://explorer.testnet.chain.robinhood.com/tx/0xc834e1b847e64132027d7b3ff1c571d5c6236fe86db98a4219b0ffea4744b941)
- reset: [0x75e5a5baa5…](https://explorer.testnet.chain.robinhood.com/tx/0x75e5a5baa53a1ea8bbf879e5e2c11f4e2bf971c7db05d1eba4b294236e65dfe5)
- reset: [0xea728dac1f…](https://explorer.testnet.chain.robinhood.com/tx/0xea728dac1f63be723613c6c5c50960b3fc742c6b1d81459bd97ee800431c83a3)
- reset: [0x803790c60c…](https://explorer.testnet.chain.robinhood.com/tx/0x803790c60c2dbf911cedf0b6b99de588218d736458fc29d9eadfe5830a915420)
- reset: [0xca4358f1f6…](https://explorer.testnet.chain.robinhood.com/tx/0xca4358f1f6ed30a8d0d5cb4bd41d4a70af6a4004e44b1a37af519faa2ed7be50)
- reset: [0xf3a2f7dfa5…](https://explorer.testnet.chain.robinhood.com/tx/0xf3a2f7dfa5c878ae7326be401de0bb2d3616bf91da994d88102b7cd3a0fdc1bb)
- reset: [0xda36cef464…](https://explorer.testnet.chain.robinhood.com/tx/0xda36cef464f07047deda61022bc1286c4186be197e89629268861249a64d48b2)
- reset: [0x9931e1fe23…](https://explorer.testnet.chain.robinhood.com/tx/0x9931e1fe23484b31f838d272ff899d3b63ba434464bbcd89f52cb7d92696a101)
- reset: [0x18e2443893…](https://explorer.testnet.chain.robinhood.com/tx/0x18e244389350c53184e59d1197069ad0d890f74ebcb97fcafbdbeb82697923f5)
- reset: [0x42bfd91673…](https://explorer.testnet.chain.robinhood.com/tx/0x42bfd91673e0133be007a0828373319b28e5b723fd5391a3830a688389878475)
- reset: [0x7dcaa2ebb6…](https://explorer.testnet.chain.robinhood.com/tx/0x7dcaa2ebb6a3cd9ea76fb430f62b004a2e860edfea6c61d2af71ebe1caac0a25)
- reset: [0xf813b9b585…](https://explorer.testnet.chain.robinhood.com/tx/0xf813b9b585feef182b0b2e376afdb49d546ee8ba771e172305a6670e3ce5e28b)
- reset: [0x7155c89df5…](https://explorer.testnet.chain.robinhood.com/tx/0x7155c89df5064bac3a45825e5bb1cf58d43b21b0a2318467162a9db1aa6fb331)
- reset: [0xe6f5053074…](https://explorer.testnet.chain.robinhood.com/tx/0xe6f50530742c34fda1b0fd08920a376bc1e597fada406b82d24356d20805133b)
- reset: [0x4727410ab2…](https://explorer.testnet.chain.robinhood.com/tx/0x4727410ab2c46ac67c7487404f7d0d7c8824e4f39aa8716b0f1bbc17053e6075)
- reset: [0x9cb55d7474…](https://explorer.testnet.chain.robinhood.com/tx/0x9cb55d7474b7d9ed88622af2e435ce24c0697aeb35e87c94780d130f16d7ca4a)
- reset: [0xbcfde39619…](https://explorer.testnet.chain.robinhood.com/tx/0xbcfde39619e23d68ba1070c2d4dbfd545285b9306f586018750d327cb8f72c3e)
- reset: [0xddd7d2691b…](https://explorer.testnet.chain.robinhood.com/tx/0xddd7d2691b8877546bd4990ce182e6db57d153d11c737f69aed93df856d69ee6)
- reset: [0x0bbf868ca9…](https://explorer.testnet.chain.robinhood.com/tx/0x0bbf868ca91b6744330dd9a9d57eea50293da236ced74af2990078e352a066c0)
- reset: [0xc599b1c539…](https://explorer.testnet.chain.robinhood.com/tx/0xc599b1c5390ddde26beebdf4471870a24eb5dca638eb01f781b9f0c4d353993c)
- reset: [0x18ce9190a4…](https://explorer.testnet.chain.robinhood.com/tx/0x18ce9190a4526ed8a4088b8c854c9f8fe2a24fae98c055c7ef49ef0e89311d43)
- reset: [0x9222504892…](https://explorer.testnet.chain.robinhood.com/tx/0x922250489229c6baaba0dd0e7a95154956e52ae4515fd9675e424e4e474a5afe)
- reset: [0x4bb3edbbe7…](https://explorer.testnet.chain.robinhood.com/tx/0x4bb3edbbe764c3dfd73fef6eb0c8ca1fcde425d9c67a717213ee56e75bdf4a97)
- anchor TSLA: [0x6800959c38…](https://explorer.testnet.chain.robinhood.com/tx/0x6800959c38889bd262a0d50e483d4f5f155b66a3efea3c3980b4f6d6ff0825f1)
- anchor AMZN: [0xd23684980a…](https://explorer.testnet.chain.robinhood.com/tx/0xd23684980a0e1a6e6e930cc9dff5c424be4cc0d6c53004582e2be27605349160)
- seed: [0xdff9a696de…](https://explorer.testnet.chain.robinhood.com/tx/0xdff9a696de4ab4ca92eec4e5aa0b4b9de832e9d7593d20ac75b3587be01befda)
- seed: [0x2c1e63d31a…](https://explorer.testnet.chain.robinhood.com/tx/0x2c1e63d31a9b70ff91a47f030371ab2c9ea9d22e13ab397b429f35cae4c03bcc)
- seed: [0xc8a5913ccf…](https://explorer.testnet.chain.robinhood.com/tx/0xc8a5913ccfef5e6240e86126be57010a7199360e977440196f844f6562861690)
- seed: [0x93876bb03e…](https://explorer.testnet.chain.robinhood.com/tx/0x93876bb03e45dd4183da09b8546a4b5a2b9f04400e18c3ff9b5630dc889faa77)
- seed: [0xdf849cabd3…](https://explorer.testnet.chain.robinhood.com/tx/0xdf849cabd3f171c46c10de2c46e1b149359a186dc2621a5bd73892f95700e52f)
- seed: [0x10b0f9bb1e…](https://explorer.testnet.chain.robinhood.com/tx/0x10b0f9bb1ef94c5946bd8544563510df4535d59139474e450e98a0cb98a01402)
- seed: [0x0cef774ea0…](https://explorer.testnet.chain.robinhood.com/tx/0x0cef774ea0b922f17c164f59d16a73cfd113c3d015f92dff18eb1e9e54c337c9)
- seed: [0x2a7f205be5…](https://explorer.testnet.chain.robinhood.com/tx/0x2a7f205be543a4a9aeeb511c9dcefe0fa1d22c6e139b34fd11931b49cf3f4056)
- seed: [0xd370135e8d…](https://explorer.testnet.chain.robinhood.com/tx/0xd370135e8d00344c91b8f577aa75dc7473795869bbfed232054cdea6855f7cc4)
- seed: [0x73d28b7e74…](https://explorer.testnet.chain.robinhood.com/tx/0x73d28b7e7436d35c399efc602ebca9a051b9a29617c339ddbca8aa50bdc8307d)
- seed: [0x29b58f56bb…](https://explorer.testnet.chain.robinhood.com/tx/0x29b58f56bbb1bf7d0e7dce69e5f0fb6c2bb561d71a1f68a38b595ecbf4e245eb)
- seed: [0x74f3b14865…](https://explorer.testnet.chain.robinhood.com/tx/0x74f3b148659616c4f215a5f5136817eac8624df1b0f3f2e0058194d9372ed5b1)
- seed: [0xa59b3b70e4…](https://explorer.testnet.chain.robinhood.com/tx/0xa59b3b70e45aace0be5064fb8f161b6d1a1f608f57f92d858ea88ca703a3f5df)
- seed: [0xd1346453f3…](https://explorer.testnet.chain.robinhood.com/tx/0xd1346453f3fbc8efbe9ff59a9b6741e1a7fb07b4598a9043a1c62800ce210952)
- seed: [0x83940dc118…](https://explorer.testnet.chain.robinhood.com/tx/0x83940dc11843cc2a95da6456375d837420540cd404272ab0a430ed2030d47fed)
- seed: [0xbaaad9d58f…](https://explorer.testnet.chain.robinhood.com/tx/0xbaaad9d58f53e7ac133d5306a15bfef0158619a4e3743340ba2a9f4328ff304e)
- seed: [0xe13841b674…](https://explorer.testnet.chain.robinhood.com/tx/0xe13841b6746ffb227b93b7f315ef1b9495e25f832a0f5c0888abae4172eb16e0)
- seed: [0x4a7997ff46…](https://explorer.testnet.chain.robinhood.com/tx/0x4a7997ff46881bd67e4958f61790b3d7706c99bf4733eebede229ca9776a84e4)
- seed: [0xab4e3fcd14…](https://explorer.testnet.chain.robinhood.com/tx/0xab4e3fcd147ba1126b45e169930d0bc662f7b183a061dee71d31667e7853a9d5)
- seed: [0xf8b1ad1316…](https://explorer.testnet.chain.robinhood.com/tx/0xf8b1ad13168bb53ca70e266f2abf4fcec18dfe89d949491fce6786472c8062f4)
- seed: [0xd8247f65b3…](https://explorer.testnet.chain.robinhood.com/tx/0xd8247f65b36b81e77dd850bd108ef6d32d1cb9650a827f7e76c3612b405275d5)
- seed: [0x1932e97b6a…](https://explorer.testnet.chain.robinhood.com/tx/0x1932e97b6a36c7c35e79215250c496206bf6bcdaf65e84c80c7ab8185195aa38)
- seed: [0x0086a4bc1d…](https://explorer.testnet.chain.robinhood.com/tx/0x0086a4bc1d02d83a3cdbbf75a4da8add8302e9069ea73b712849ee5374ea59b3)
- seed: [0xb6e8b72c2a…](https://explorer.testnet.chain.robinhood.com/tx/0xb6e8b72c2ae2e1740c429f382c0e4d8fdb84c076717bb288853b733e4b394213)
- seed: [0xb24699b45b…](https://explorer.testnet.chain.robinhood.com/tx/0xb24699b45b72f08968eaf99812d103425d1efa23bb0204766d3029b38be5e221)
- seed: [0x593d61207f…](https://explorer.testnet.chain.robinhood.com/tx/0x593d61207fe166296989757aae8ef51541d0249f398f174ac565d177bd3ccb16)
- seed: [0x996ebb93db…](https://explorer.testnet.chain.robinhood.com/tx/0x996ebb93db2cb1ea53ad4c51b9ec6ea5483bac5e3b4d7c5d69f0d68a88790609)
- seed: [0xeab80b9e48…](https://explorer.testnet.chain.robinhood.com/tx/0xeab80b9e4833b8cf78978fe2d96693a2b6f9b62994b971e1c78dbf74af6796ea)
- seed: [0x9f429f283e…](https://explorer.testnet.chain.robinhood.com/tx/0x9f429f283ee7d11435dc1350edcb8a30d82d1afc3eaca62884c99f27a47c7f06)
- seed: [0x4a5ab42fc4…](https://explorer.testnet.chain.robinhood.com/tx/0x4a5ab42fc49e7fb64bbf81228af6afee45cc68925f92430c01ce126669792cd4)
- schedule-demo: [0xf1c8e67fdd…](https://explorer.testnet.chain.robinhood.com/tx/0xf1c8e67fdd2a6d88b4cbe5d0a6291b64d03ea1bd91a84c5e28f397682612c935)
- cre band freeze: [0xa6cd000042…](https://explorer.testnet.chain.robinhood.com/tx/0xa6cd0000422e60b8fbc92deec3ad69fd11b0af3da1df3986f90e2ede3d14a821)
- frozen bid + withdraw: [0x97bdf9e02b…](https://explorer.testnet.chain.robinhood.com/tx/0x97bdf9e02b560edc3f1337783f1638b436e6238f1d82f6909d0bae5aecfc311c)
- frozen bid + withdraw: [0xc534fbce73…](https://explorer.testnet.chain.robinhood.com/tx/0xc534fbce7301e5d903bfaa2f7862dcf27d0bce5db0f991a43cb02e88f9c2d9ff)
- frozen bid + withdraw: [0xd4387180bc…](https://explorer.testnet.chain.robinhood.com/tx/0xd4387180bc8e31ec167c18f1efa8250207843b98fa88e1f289808197a81ca254)
- frozen bid + withdraw: [0xd76ac731f8…](https://explorer.testnet.chain.robinhood.com/tx/0xd76ac731f81c4da2880db76a7f4135cc05039a6cff8404239d4a593e8534a356)
- over-borrow (expected revert): [0xc2528763fc…](https://explorer.testnet.chain.robinhood.com/tx/0xc2528763fc4dab07630a346f2ee7c22448a391abf1be6013faf3a4b9a4fd7866) (reverted, expected)
- cre band mid: [0x4140efc9a8…](https://explorer.testnet.chain.robinhood.com/tx/0x4140efc9a88cc064cded3f04da1c0b7643cb5586da9c1cf6d7ef45064bcfa195)
- cre band late: [0x64eeff18a0…](https://explorer.testnet.chain.robinhood.com/tx/0x64eeff18a0defef38843dbc98bf00e3bdb156d4c4c804a9d2e7574786663535f)
- cre band resume: [0x920af38940…](https://explorer.testnet.chain.robinhood.com/tx/0x920af389401ad3d3e221db267d536dadf0e70677d387ffe1b77ed6b4544585d8)
- reopen TSLA: [0x32b9906268…](https://explorer.testnet.chain.robinhood.com/tx/0x32b9906268b7010069ab892010b20132abcd7bf7e10e94aa75dea0722774e276)
- reopen AMZN: [0x4b3d833ac6…](https://explorer.testnet.chain.robinhood.com/tx/0x4b3d833ac617d82baf7a87f959d239b98277184a2930e28e8ffc75866ca91d82)
- cre enlist: [0x33692faaae…](https://explorer.testnet.chain.robinhood.com/tx/0x33692faaae0cad7b9e5381bec197821404423a373c737d2d733e5b52c6e927fd)
- cre enlist: [0x34c0f187ff…](https://explorer.testnet.chain.robinhood.com/tx/0x34c0f187ffea65746cf6b33c57567b0a00acabc6668ede4ff160bc25c69e79ea)
- bids TSLA: [0xb25ea598ce…](https://explorer.testnet.chain.robinhood.com/tx/0xb25ea598ce0b9e45fe492e38264694745d89d48f680925d2a8bbb91532db7555)
- bids TSLA: [0x6e3fbbfd9f…](https://explorer.testnet.chain.robinhood.com/tx/0x6e3fbbfd9fbc7fa48ac86ef49d3695b0dccf94c3d4a09ffe7f3615d14cda1c9f)
- bids TSLA: [0x61f880f299…](https://explorer.testnet.chain.robinhood.com/tx/0x61f880f2994ae83a3114196bfdbfc0ed4fbf1ba73ca28276981f76964d56032e)
- bids AMZN: [0x257c71c5ab…](https://explorer.testnet.chain.robinhood.com/tx/0x257c71c5abc4f2f1fff3c7f54cbd2458bf00ac8529a760dde385af479df65f1d)
- bids AMZN: [0xa7088a4446…](https://explorer.testnet.chain.robinhood.com/tx/0xa7088a44467c23de30a94b16910c70453a77a525699ea40c5be606111679a9c8)
- bids AMZN: [0x99387be1ba…](https://explorer.testnet.chain.robinhood.com/tx/0x99387be1bac02c9884ae32055b857f9731fa739daa9dfe93203faca988a8a90b)
- cre clear: [0x193f0e6baa…](https://explorer.testnet.chain.robinhood.com/tx/0x193f0e6baa275721f5c804d731e31349818999f1c6bcfbeb2a5100ef8152cc02)
- cre clear: [0x85ff316158…](https://explorer.testnet.chain.robinhood.com/tx/0x85ff316158c8f3202c3ccf3fea6bc440aebc71c34b2d98e3d5a3595ee6e39737)
- claims 0xD78c40: [0xdc9a6c3dc7…](https://explorer.testnet.chain.robinhood.com/tx/0xdc9a6c3dc73abcaa4b9f8ff7e206ec1482c807841fdd9118dad17ee80f03dd24)
- claims 0x786473: [0x0e970b70c9…](https://explorer.testnet.chain.robinhood.com/tx/0x0e970b70c95937e3b675e30d47618935a3c0688752bee1c5529ee7a664d40971)
- withdraw surplus: [0x9dca550144…](https://explorer.testnet.chain.robinhood.com/tx/0x9dca550144f617c63673398be691010fcd48a241ef5520b0974dbc19b6bbb097)
- withdraw surplus: [0xe8c64e6cb5…](https://explorer.testnet.chain.robinhood.com/tx/0xe8c64e6cb56eb5cd41874dda74647f7cb3551a5010e2e3bd241b7d74f225337b)
- sweep dust AMZN: [0xe356456eb9…](https://explorer.testnet.chain.robinhood.com/tx/0xe356456eb9ed308b0dd5fa0ac4f6e02e2fcf4e888f4498d4f18b10f7398d21f9)
- sweep dust TSLA: [0x8ae701464c…](https://explorer.testnet.chain.robinhood.com/tx/0x8ae701464cb23250b2e604365eed5362cc6594497cfd5f904d0bc7faedc6edbd)
