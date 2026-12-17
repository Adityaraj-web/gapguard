# Demo run: 2025-04-04 (2025-04-04_2025-04-07)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: Robinhood Chain testnet (46630)
- network: `robinhood-testnet`; demo window 90000002: freezeStart 1797503471, resumeAt 1797504671, crossEndsAt 1797505871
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
| seed | 30 | 2,960,077 |
| schedule-demo | 1 | 82,554 |
| cre band freeze | 1 | 575,966 |
| frozen bid + withdraw | 4 | 708,431 |
| over-borrow (expected revert) | 1 | 132,345 |
| cre band mid | 1 | 175,796 |
| cre band late | 1 | 175,808 |
| cre band resume | 1 | 164,620 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre enlist | 2 | 1,570,542 |
| bids TSLA | 3 | 349,170 |
| bids AMZN | 3 | 344,370 |
| cre clear | 2 | 1,260,664 |
| claims 0xD78c40 | 1 | 182,306 |
| claims 0x786473 | 1 | 194,606 |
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
| cre | 3,923,396 |
| deployer | 1,120,024 |
| lender | 94,328 |
| tb | 431,962 |

## Transactions

- reset: [0xb2807edc1d…](https://explorer.testnet.chain.robinhood.com/tx/0xb2807edc1de7b7ff3e7ea02e5771965c6469f796371517df3f2b5365ae4ce43b)
- reset: [0x3626ba762e…](https://explorer.testnet.chain.robinhood.com/tx/0x3626ba762e70388a7252b5ed4cb666855b57ab39d2da954064b71e3bc8fb5894)
- reset: [0x1e3569cb90…](https://explorer.testnet.chain.robinhood.com/tx/0x1e3569cb908583d6122b0120183a2d0c52fe008f072ac2177cc0d3635c54ccab)
- reset: [0x415141326c…](https://explorer.testnet.chain.robinhood.com/tx/0x415141326c319553fcec6f06029fd3f0da950001bcd5eb1b161481de377a6da3)
- reset: [0x2dd97fc6bd…](https://explorer.testnet.chain.robinhood.com/tx/0x2dd97fc6bdba748bb0602fe4883a95a409e8ac6338dc64c2a022969fb5b29e9e)
- reset: [0x7c7fc88631…](https://explorer.testnet.chain.robinhood.com/tx/0x7c7fc886310572a1dde1582a182ce8d286b92dced38f053a609a2e3bec6ca0f0)
- reset: [0xa5d182c5bf…](https://explorer.testnet.chain.robinhood.com/tx/0xa5d182c5bf183e67653a490b5513c0329084f61f58a8bc8fbde628559ecef9be)
- reset: [0x0c559628aa…](https://explorer.testnet.chain.robinhood.com/tx/0x0c559628aa77cf7faeef83c2613b960f0cf5610d33b96274288440cba76ff5db)
- reset: [0xc5659dc3f3…](https://explorer.testnet.chain.robinhood.com/tx/0xc5659dc3f3d7275cb1e8cc89329325db05a7a4d13b5e64624dc1adfb4297ea58)
- reset: [0xb4b3f7f2b9…](https://explorer.testnet.chain.robinhood.com/tx/0xb4b3f7f2b90faebe13771354036d0cb6a796975747426956078a8bbaeaae15a9)
- reset: [0xcc56f66c58…](https://explorer.testnet.chain.robinhood.com/tx/0xcc56f66c5808983ed949622bc8553eb7492ed53eb3d06385f2a4c79b39ea67a0)
- reset: [0x215f9ead5f…](https://explorer.testnet.chain.robinhood.com/tx/0x215f9ead5fa989f1ef3425f9b6ce4c67e3593305027e3e24bfaa1824454263d6)
- reset: [0x99dc2dc508…](https://explorer.testnet.chain.robinhood.com/tx/0x99dc2dc508896f31b6db26ed34d4be0a4e71cf7a12aa395f9e79c843a8b836fb)
- reset: [0x9d0ba00d97…](https://explorer.testnet.chain.robinhood.com/tx/0x9d0ba00d97680d2f4e1045cc83c6f3321263ac4020957e218667c2c957be3ad9)
- reset: [0x4f9064827f…](https://explorer.testnet.chain.robinhood.com/tx/0x4f9064827f38fd8acd652be633a8e496642de74aeb8c3c5c8279cc978af3b8a2)
- reset: [0xbbf714753b…](https://explorer.testnet.chain.robinhood.com/tx/0xbbf714753b89012535a911d14e06b731e8326b10624c28ee17ea125de7f9211a)
- reset: [0x7470e4b738…](https://explorer.testnet.chain.robinhood.com/tx/0x7470e4b7384fb450528ec2255119728ba393a77653945e583d9614dacc974cfb)
- reset: [0x6bf7ce5b07…](https://explorer.testnet.chain.robinhood.com/tx/0x6bf7ce5b07aad2439133398dffadbece320121481b818ae7a89288155d730f01)
- reset: [0x93e4e15c47…](https://explorer.testnet.chain.robinhood.com/tx/0x93e4e15c4727de6f72a13df85cb10935c3f6645d896d3152276de55175fb80cc)
- reset: [0x4803a930db…](https://explorer.testnet.chain.robinhood.com/tx/0x4803a930dbe54b97461d18924a4e061cad7e7c4897ec5eddf883f734aff77f6e)
- reset: [0x41fc7ec268…](https://explorer.testnet.chain.robinhood.com/tx/0x41fc7ec268b0d60f54f5b7cc181de7e5958c485d9680112d69c67725e28ff2d8)
- reset: [0xe1cb022f13…](https://explorer.testnet.chain.robinhood.com/tx/0xe1cb022f133256ec0a7900cfaabf0f82367e07872f1b883100e6752c3ae0bfe0)
- anchor TSLA: [0xfb6249faa3…](https://explorer.testnet.chain.robinhood.com/tx/0xfb6249faa35359e85a72a8c4a249884dc308d7e3ef8c9b1e0e19547861767cfa)
- anchor AMZN: [0x358adc2cdf…](https://explorer.testnet.chain.robinhood.com/tx/0x358adc2cdfc030f04e163682168e0477e86a2e943ccf6dcd0059741550d2e38c)
- seed: [0x60430130fa…](https://explorer.testnet.chain.robinhood.com/tx/0x60430130facf10f92723df35d31c2a7b071c2311b57ac25d60a59c0afb6a1f19)
- seed: [0x08fe9637bb…](https://explorer.testnet.chain.robinhood.com/tx/0x08fe9637bbf9f4475f82a86aa0320815499462474e81a71cd9d8821fc584d296)
- seed: [0x0c1fa24a8d…](https://explorer.testnet.chain.robinhood.com/tx/0x0c1fa24a8d05a53946db2bc709e9c9c5fec277f716217ebb1a21bad0b64ab196)
- seed: [0xeacb977ed8…](https://explorer.testnet.chain.robinhood.com/tx/0xeacb977ed874d734b56490ebbc8dcff60324e7f198a9a3076a2f5a0d4300d26d)
- seed: [0xc3f28d24a7…](https://explorer.testnet.chain.robinhood.com/tx/0xc3f28d24a785dcaa354093367e6c291586a34ebe55d2cac47f50ce393d5b5c65)
- seed: [0x3793492326…](https://explorer.testnet.chain.robinhood.com/tx/0x37934923264012a17dff5a8bd12acc0d495e753c0db3d07a22346bb0de95a435)
- seed: [0xd34368fdbb…](https://explorer.testnet.chain.robinhood.com/tx/0xd34368fdbbc76ad4cd61d6ebc2aee35961dff140ebfd62ab2491dc40d7a4f665)
- seed: [0xbfb7babf9e…](https://explorer.testnet.chain.robinhood.com/tx/0xbfb7babf9e4555a5fd238e1704743c249d4ba6094e0551302ce163d9ba8fa0d3)
- seed: [0xce18b9eaaf…](https://explorer.testnet.chain.robinhood.com/tx/0xce18b9eaaf53b4a5e6fb93f0c91375f818a3fd9d1d3d31e297e7147ce6e9c323)
- seed: [0xf1f149376b…](https://explorer.testnet.chain.robinhood.com/tx/0xf1f149376b551c46189929645fa38d186cded6f0ee7406fe773d2c16f3313e59)
- seed: [0x4b021bb8e6…](https://explorer.testnet.chain.robinhood.com/tx/0x4b021bb8e6ca4fd69a71ccfe7772d9857bfd424d8ee22e77776ce8f1abb6cac6)
- seed: [0x1ac0333f6f…](https://explorer.testnet.chain.robinhood.com/tx/0x1ac0333f6f825d18a49ead9dff1ff70d17b504aa935246f24a4e7570028ae224)
- seed: [0x97d5a7020b…](https://explorer.testnet.chain.robinhood.com/tx/0x97d5a7020b22371f0c5dddaa3595fa55f5468d4c2999f08029869cc466b4e1fb)
- seed: [0x771e7c1398…](https://explorer.testnet.chain.robinhood.com/tx/0x771e7c139854e308285f6cf6f6ace7ea9a405ea640b5b4f10c2a3e20a6983679)
- seed: [0x9a0c6f7d42…](https://explorer.testnet.chain.robinhood.com/tx/0x9a0c6f7d42655b07d1a419374ea09ab7196a5b6859651865d4ff4916843029f7)
- seed: [0x9f646d27bf…](https://explorer.testnet.chain.robinhood.com/tx/0x9f646d27bf24d85fe66fdc11688f9437e82376229fda61b7f33ce72859a350b2)
- seed: [0x341d36f57f…](https://explorer.testnet.chain.robinhood.com/tx/0x341d36f57fa264446ac096b08cdd01d6353ce1f41b82bebd773b03c6903c488e)
- seed: [0x8f41fdaf35…](https://explorer.testnet.chain.robinhood.com/tx/0x8f41fdaf35c881863ee803559739221bd53486c466ca1f34b4038420356cad66)
- seed: [0x5ee018ff1a…](https://explorer.testnet.chain.robinhood.com/tx/0x5ee018ff1ac7173582790c00bcaf141fc9e55c0b16725ad186d790a1a24096ac)
- seed: [0xcffb849e57…](https://explorer.testnet.chain.robinhood.com/tx/0xcffb849e5712e50b7bf8740f115110b8f62478aea71335a24a3eed84f1f702df)
- seed: [0x53cb75220e…](https://explorer.testnet.chain.robinhood.com/tx/0x53cb75220ea8adcc1293d2993a242a45c1004739cbc33194cf733930b21b19c4)
- seed: [0x9e568d9933…](https://explorer.testnet.chain.robinhood.com/tx/0x9e568d9933dcde080c0f10d19f43c37beb0ee0a0246c9c723b6c3327f65f8274)
- seed: [0xbc04c07ffe…](https://explorer.testnet.chain.robinhood.com/tx/0xbc04c07ffe60f97fd5b3f1bb250c712b09829bc08a0c069765659192120265c9)
- seed: [0xc0431a8baf…](https://explorer.testnet.chain.robinhood.com/tx/0xc0431a8baf5ec4ea8463cf1d0035bcc461087fa3b5b1add3267659ea0cf36bf1)
- seed: [0xf14bfd7f5f…](https://explorer.testnet.chain.robinhood.com/tx/0xf14bfd7f5f69918edbf9a9cfdec84c847469fe64a2f797e7410b65eb4a294f01)
- seed: [0xd9c6699487…](https://explorer.testnet.chain.robinhood.com/tx/0xd9c6699487928281b29826d914aaca571bc9a18bebb6cfa74d3575c97aeb8339)
- seed: [0x13385920e3…](https://explorer.testnet.chain.robinhood.com/tx/0x13385920e326817c30f3be7275d360ee20f49d74b9b459d11a94dc94c011e5eb)
- seed: [0xcea85d96df…](https://explorer.testnet.chain.robinhood.com/tx/0xcea85d96df67e878c1034122057d66988cb870795320b626d9ebe8f178d4b5f4)
- seed: [0xc64c0407b5…](https://explorer.testnet.chain.robinhood.com/tx/0xc64c0407b5f2459bdcac230c79fd0cd83f5fae2e52808f68b4ca55a608356931)
- seed: [0xc9f709079a…](https://explorer.testnet.chain.robinhood.com/tx/0xc9f709079a8607e01f3a2b14735475bf2f361e7e9cb0ee2d98652e461f050a1c)
- schedule-demo: [0x516231c621…](https://explorer.testnet.chain.robinhood.com/tx/0x516231c621ed2135889415ca8dc8a563e14dc6ac376800b25b3ea5083e1ebc10)
- cre band freeze: [0x277efc12a2…](https://explorer.testnet.chain.robinhood.com/tx/0x277efc12a265facfed4049bcefc1bfa7d273fad20a4759692cf199901d294dd8)
- frozen bid + withdraw: [0x74e60f65dc…](https://explorer.testnet.chain.robinhood.com/tx/0x74e60f65dc2990219a3835bab332cc871ea3fb97833766f6e11e2349abb7c988)
- frozen bid + withdraw: [0xb8c6ee303c…](https://explorer.testnet.chain.robinhood.com/tx/0xb8c6ee303c38c95505f6cb755ff73755b699ee5a9484912f41b2a950fd08a01d)
- frozen bid + withdraw: [0x4169f69553…](https://explorer.testnet.chain.robinhood.com/tx/0x4169f69553fa1156a3f0d0edfbb129eaad326bb15d1606cd87b57200432612a7)
- frozen bid + withdraw: [0x787178a4e4…](https://explorer.testnet.chain.robinhood.com/tx/0x787178a4e4c1be89838aa43f84ad13fb4638b101782f603dbf86bd46387bad61)
- over-borrow (expected revert): [0xfe6b18f3f0…](https://explorer.testnet.chain.robinhood.com/tx/0xfe6b18f3f0e6bafdcbf3a58021751ba10a4369a3859a131c7a2af777b67364cf) (reverted, expected)
- cre band mid: [0xde629fdcc1…](https://explorer.testnet.chain.robinhood.com/tx/0xde629fdcc1555d66fc0d0d6f6ce0c88e21373bfa27aee8413e5553f8d50b12db)
- cre band late: [0xb78b8656c2…](https://explorer.testnet.chain.robinhood.com/tx/0xb78b8656c271b1686f511d72f9c71d8351ec0a8dfddb5fbfff7d3b0e0b447600)
- cre band resume: [0xb219bd765b…](https://explorer.testnet.chain.robinhood.com/tx/0xb219bd765b9bc0a9933618b07fc0410e127e5284758c65dc063c884a996a28c2)
- reopen TSLA: [0xaebc9cf0c6…](https://explorer.testnet.chain.robinhood.com/tx/0xaebc9cf0c610f0040e5873c412080665665c83de538b75b14d9d446e016267e1)
- reopen AMZN: [0xe075ea500f…](https://explorer.testnet.chain.robinhood.com/tx/0xe075ea500f27e3b16517f23483a11308f14e397f977b3086acf4d74b4b012d98)
- cre enlist: [0x00f6e95bc6…](https://explorer.testnet.chain.robinhood.com/tx/0x00f6e95bc65453281c649cfdeeb99dda5738ef4976174b9725c57252d43799fb)
- cre enlist: [0x91afa10d46…](https://explorer.testnet.chain.robinhood.com/tx/0x91afa10d4638dd18a0c2032287ab537eb5658cea25f2f00a68fc9a5243133290)
- bids TSLA: [0xa02fe92147…](https://explorer.testnet.chain.robinhood.com/tx/0xa02fe92147e7ad9227eecf1b9a64a2ddadfcf7e8309c3525e69cdbe1356f3b66)
- bids TSLA: [0xba530c94fc…](https://explorer.testnet.chain.robinhood.com/tx/0xba530c94fcbda106a23cdb478f21cc236e344b7dd6403fb0acb8cf80ebf0db88)
- bids TSLA: [0x930acf3299…](https://explorer.testnet.chain.robinhood.com/tx/0x930acf3299153c816cc02c500026fb14dcd590eff6a2b68a1ef2ac4d159d621a)
- bids AMZN: [0xafbb0a98ef…](https://explorer.testnet.chain.robinhood.com/tx/0xafbb0a98efbb50288dd232158ca23382125f0d5ce6836c6060c3725779dfd352)
- bids AMZN: [0xf2e128ce7b…](https://explorer.testnet.chain.robinhood.com/tx/0xf2e128ce7b15f4e2b08935d6fcc86e258eab0a7f0de94619f5b6bb190c18ef03)
- bids AMZN: [0xce037a6c75…](https://explorer.testnet.chain.robinhood.com/tx/0xce037a6c752e9f418a461d06aff16ab917e214f9a3beb753875d766a90a5176a)
- cre clear: [0x73246fe336…](https://explorer.testnet.chain.robinhood.com/tx/0x73246fe3362452268c185c4212b5bd436c2268794c913c4d2d9a44256c81ca0d)
- cre clear: [0x325a1f2081…](https://explorer.testnet.chain.robinhood.com/tx/0x325a1f20818c23d5854fdfa436f6e350e36d85c3734f86264203123bc120cb05)
- claims 0xD78c40: [0xfa81836242…](https://explorer.testnet.chain.robinhood.com/tx/0xfa8183624228b97196b8bd7ca84eef696a1083e409fece2ff742896baec83c58)
- claims 0x786473: [0xbe832b9383…](https://explorer.testnet.chain.robinhood.com/tx/0xbe832b93833c31d0bce23a8e426d9c8933bd0d285d33a0b877226d522ef4e56c)
- withdraw surplus: [0x608247e77c…](https://explorer.testnet.chain.robinhood.com/tx/0x608247e77c51fe92067a3681ab24b2ef9bcd9d64724732579a7ddc7aee2f2112)
- withdraw surplus: [0x98e7f970cc…](https://explorer.testnet.chain.robinhood.com/tx/0x98e7f970cc0963e3a060bf02f2094c0e81e7773b22e092c78df3bdffad217a85)
- sweep dust AMZN: [0x6115f09db8…](https://explorer.testnet.chain.robinhood.com/tx/0x6115f09db80e49869c285fb77d4456ef7193424e3b96a9a10bee8aec7e80f7db)
- sweep dust TSLA: [0x2053ef3d38…](https://explorer.testnet.chain.robinhood.com/tx/0x2053ef3d3805727fb7957862ba1ce0c1db30712df51a9ca48a23f514702bc1c4)
