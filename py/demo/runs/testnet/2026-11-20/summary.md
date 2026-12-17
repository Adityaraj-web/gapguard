# Demo run: 2026-11-20 (2026-11-20_2026-11-23)

**historical replay on testnet time; testnet values are not mainnet evidence**

- mode: Robinhood Chain testnet (46630)
- network: `robinhood-testnet`; demo window 90000004: freezeStart 1797515442, resumeAt 1797516642, crossEndsAt 1797517842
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
| I1 usdc accounting | yes | 400000000000 == 400000000000 |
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
| X3 lots settled once TSLA 90000004 | yes | 0 lots, 0 unsettled |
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
| cre band freeze | 1 | 576,014 |
| frozen bid + withdraw | 4 | 711,066 |
| over-borrow (expected revert) | 1 | 135,615 |
| cre band mid | 1 | 175,808 |
| cre band late | 1 | 175,808 |
| cre band resume | 1 | 164,620 |
| reopen TSLA | 1 | 75,228 |
| reopen AMZN | 1 | 75,228 |
| cre enlist | 0 | 0 |
| cre clear | 1 | 269,846 |
| sweep dust TSLA | 1 | 70,785 |

## Gas (per wallet)

| wallet | gas |
|---|---|
| b1 | 669,625 |
| b2 | 601,225 |
| b3 | 618,325 |
| b4 | 627,665 |
| b5 | 610,565 |
| b6 | 600,965 |
| bid1 | 711,066 |
| cre | 1,362,096 |
| deployer | 1,049,239 |
| lender | 94,328 |
| tb | 435,232 |

## Transactions

- reset: [0x8e244ef48a…](https://explorer.testnet.chain.robinhood.com/tx/0x8e244ef48a94338e0e13848db15263990857947888a78aa6fe7af1ad561dad6f)
- reset: [0x38f883809c…](https://explorer.testnet.chain.robinhood.com/tx/0x38f883809c3a6cb619efc8ce24426f1ec248a655b5aa471e9f955f4500fd760f)
- reset: [0x928781afeb…](https://explorer.testnet.chain.robinhood.com/tx/0x928781afeb6f47a29ef92f8388ba78b7dc21c93d30328f767a7b20ee8cdeb908)
- reset: [0xb359e9fe9b…](https://explorer.testnet.chain.robinhood.com/tx/0xb359e9fe9b44c671487a9ebcab805f2a72e5da8911d094e776ef1f7bc934cf78)
- reset: [0xbbe3d10aaf…](https://explorer.testnet.chain.robinhood.com/tx/0xbbe3d10aaf3275961518b69977310481d659682e4f94635bd7074088315e6937)
- reset: [0x475398d584…](https://explorer.testnet.chain.robinhood.com/tx/0x475398d58423fcacbf081577049a178016f61d9da80d3f960095f10f72bf2e27)
- reset: [0x7837340aea…](https://explorer.testnet.chain.robinhood.com/tx/0x7837340aea7d8470d5f8e416ddfc9d67897b204780ae92ba468b060c961cca5c)
- reset: [0xc2288939af…](https://explorer.testnet.chain.robinhood.com/tx/0xc2288939af0e4d439e75324731caffe6bd3f318ae09de77e1e2ef9c8d46a24f2)
- reset: [0x953ad0fa80…](https://explorer.testnet.chain.robinhood.com/tx/0x953ad0fa802f607f0e5c8fca34d5443ac49da5831842345aaa75f91db47dfe01)
- reset: [0x1a091839c3…](https://explorer.testnet.chain.robinhood.com/tx/0x1a091839c3897923d1aa919c4c91599ecf13bf442672b971dd56f81d263ab901)
- reset: [0x97fc33f187…](https://explorer.testnet.chain.robinhood.com/tx/0x97fc33f18751e764df58688cf04d69a45c4a7614c743f246405f14488a6fd8f1)
- reset: [0xf60ea400ef…](https://explorer.testnet.chain.robinhood.com/tx/0xf60ea400eff528713ee4ae62e42820128d650d79557af04575c50ab579a76752)
- reset: [0xb70137b7eb…](https://explorer.testnet.chain.robinhood.com/tx/0xb70137b7ebf3f2919693cf020755c25e8de5b72d8cc75e40fb0861bf07e0bec9)
- reset: [0x6b9cbdc017…](https://explorer.testnet.chain.robinhood.com/tx/0x6b9cbdc017d8007071a98f26e77c48ea5a7326987771106e3d57cb7e895d8529)
- reset: [0x554abc6db8…](https://explorer.testnet.chain.robinhood.com/tx/0x554abc6db8e5ee7eb16e4601dfad8a28b2763c1418836638f5a54d7e48f32089)
- reset: [0xcad7617bd3…](https://explorer.testnet.chain.robinhood.com/tx/0xcad7617bd3412a925ad1535ca4ff39edfbe56d3974e8de73baf1a9e929dbb67c)
- reset: [0x82b6a735ef…](https://explorer.testnet.chain.robinhood.com/tx/0x82b6a735ef86ee3503dc237fcb22f3e42c6879f787d8a35a3a9bbee649e888fa)
- reset: [0x6909e160dd…](https://explorer.testnet.chain.robinhood.com/tx/0x6909e160dd35d5c13ed834c249c23ec7a28fc2eec84f147d0432cf263264125b)
- reset: [0x0d714019b3…](https://explorer.testnet.chain.robinhood.com/tx/0x0d714019b3066d7985fe082989129e38c9c1fe4298ed458328041718bc610a28)
- reset: [0x361d9f8935…](https://explorer.testnet.chain.robinhood.com/tx/0x361d9f8935c59ccea45ecfccba417540f6302d259654dc44838206c120f8b668)
- reset: [0x486ff07442…](https://explorer.testnet.chain.robinhood.com/tx/0x486ff0744201f89369673737937789eb2bceb9f09c7295495c6be8a74b841375)
- reset: [0x1d0de5df15…](https://explorer.testnet.chain.robinhood.com/tx/0x1d0de5df151f19bcdea22f2cb6790a3fc3d2a65c8144d6170fd399eed2fc0f5d)
- reset: [0x70c95955f6…](https://explorer.testnet.chain.robinhood.com/tx/0x70c95955f6563547ad547f6381a77e8e9665c335c2649cc9219e416a0faa3f90)
- reset: [0x9943f3d2ff…](https://explorer.testnet.chain.robinhood.com/tx/0x9943f3d2ff8a61726ce756905c1f7aa756526e3738391e5168e4959c1139e8b8)
- reset: [0x4c89ad0567…](https://explorer.testnet.chain.robinhood.com/tx/0x4c89ad05676f7325077de895cf7654983e0b71e07a467d835cd40446c1e22fd2)
- reset: [0xce4852b34d…](https://explorer.testnet.chain.robinhood.com/tx/0xce4852b34dd2b37fdc4209b01fdb2ad0e6f6ff66b4d472c481e8995332f9f19e)
- anchor TSLA: [0x1ec46f480d…](https://explorer.testnet.chain.robinhood.com/tx/0x1ec46f480de9fd56398771a9f248ff549820967edd224bae8b918d421d46ff69)
- anchor AMZN: [0x5aa8eaabff…](https://explorer.testnet.chain.robinhood.com/tx/0x5aa8eaabff558f4b6c5840ced689f9cff19c8b560046f7dbacfe2fe63e5df804)
- seed: [0x3a431ea794…](https://explorer.testnet.chain.robinhood.com/tx/0x3a431ea7947dc9e0d0196790546074fca841cdad961f97c9af2099f454310221)
- seed: [0xd136ad91b6…](https://explorer.testnet.chain.robinhood.com/tx/0xd136ad91b6dd096cc5db1e019d74fb4fad3402d23c0af1109615262784c010f6)
- seed: [0x0f187f4ef8…](https://explorer.testnet.chain.robinhood.com/tx/0x0f187f4ef8252a15fbd2c7887fb9ae1a87375f6d1371709254500e826d6a6f14)
- seed: [0x9eb6cccb4d…](https://explorer.testnet.chain.robinhood.com/tx/0x9eb6cccb4d822d4a262b3edfe0d74bc34a5e63dafce2131a1f7a9e6706c14534)
- seed: [0xa0ff438896…](https://explorer.testnet.chain.robinhood.com/tx/0xa0ff438896a2df3b139cbf347d5e8688b2b471d080b822e4ff47c87cc4477da4)
- seed: [0xc8ede741d4…](https://explorer.testnet.chain.robinhood.com/tx/0xc8ede741d42a04250a8e3dd8396a896fbe77a4b4041d2cf986dc0224e2d991de)
- seed: [0xf121fae839…](https://explorer.testnet.chain.robinhood.com/tx/0xf121fae839668e19c111f24d45945ec10bc9dc473e603daacd27e365b16f5c57)
- seed: [0xf7bc42e0eb…](https://explorer.testnet.chain.robinhood.com/tx/0xf7bc42e0eb24d9161dc594df3a1ec4a307cc028b71d506387d5f3d90b143d232)
- seed: [0xd5afead159…](https://explorer.testnet.chain.robinhood.com/tx/0xd5afead15942926f2aa4e8516e3e1a893d267b9819f26cd3bf2578740c3278e9)
- seed: [0x0e7e5cadde…](https://explorer.testnet.chain.robinhood.com/tx/0x0e7e5cadde20a4c1032150569dd235e2a612babe4e7382c098a536df86bc0cd5)
- seed: [0xab7f39196a…](https://explorer.testnet.chain.robinhood.com/tx/0xab7f39196a417aeb344a2d8dc5cdb016a336931e5e996013c4fbc4365bca40c2)
- seed: [0x19759ff083…](https://explorer.testnet.chain.robinhood.com/tx/0x19759ff083ac02f116e3dbf1b8db042e8327e56d452bcbbca7988da0814782ea)
- seed: [0xe9395f7834…](https://explorer.testnet.chain.robinhood.com/tx/0xe9395f7834ed1665f155f158b3f57e828fbc51d7851440a665255afdb47093a6)
- seed: [0xb9256dfb72…](https://explorer.testnet.chain.robinhood.com/tx/0xb9256dfb729f64970e7bfc9f180a48006634e14fafa4ea9b5fef0e6a453c5940)
- seed: [0x126284af88…](https://explorer.testnet.chain.robinhood.com/tx/0x126284af8819f3be9e7d717f104e4be563cf8c189100a27abfbacefd3afa7d96)
- seed: [0x5bc86cda8b…](https://explorer.testnet.chain.robinhood.com/tx/0x5bc86cda8b7343d670a06609c0857fefc945af02c4026e235aa85c2933e433cc)
- seed: [0x2c2f6c25fd…](https://explorer.testnet.chain.robinhood.com/tx/0x2c2f6c25fd603891518c32761e56d5c647c2ebb0fc1d16031c98e9fadaf82224)
- seed: [0xf4134a5c77…](https://explorer.testnet.chain.robinhood.com/tx/0xf4134a5c77faef379f94b76525c80633929c6f6947dcc541d11a2b0fe29f44b8)
- seed: [0x906e7284be…](https://explorer.testnet.chain.robinhood.com/tx/0x906e7284bef434cf1a6ffd10a593be1ec67d9b794ceadf9882dee9449eff21b3)
- seed: [0x9eba72587b…](https://explorer.testnet.chain.robinhood.com/tx/0x9eba72587b552f858ab1ec00bf165c5d50b96bcdab53d35f2bd0cf6eb7c723bb)
- seed: [0x9ec856e585…](https://explorer.testnet.chain.robinhood.com/tx/0x9ec856e585ac09223c73bbe54535b5f7e27c9f65fceb3e6cb4f59ff078b654d8)
- seed: [0x96e060fcdc…](https://explorer.testnet.chain.robinhood.com/tx/0x96e060fcdc4abf043c7c97016d2f82e7aa6eef3ff8c1cc953d3b3cf8d8b674f7)
- seed: [0x331bce4fdf…](https://explorer.testnet.chain.robinhood.com/tx/0x331bce4fdf4ff45af351ec3203bf7c7bec0ec8d2eaa2aebf9491e9259de3203d)
- seed: [0x4bb19a3a69…](https://explorer.testnet.chain.robinhood.com/tx/0x4bb19a3a69ea51fb68243ac14a3f4c9368e4bb09598546a322493b45c960bdfa)
- seed: [0xb7f0951348…](https://explorer.testnet.chain.robinhood.com/tx/0xb7f09513487dc5d6c07396def57425eb468e1a3a8c32e5495a387e2a81bb5a8f)
- seed: [0x8b833225ea…](https://explorer.testnet.chain.robinhood.com/tx/0x8b833225ea6d9c254219b7de31b0e497b0690a0866a946eb915d60d409bd3496)
- seed: [0x0f18893fc6…](https://explorer.testnet.chain.robinhood.com/tx/0x0f18893fc6f1f0a9dcd48f933b2a84d3c8aef783e4bfed8327158539ddc63775)
- seed: [0xc353ba9d61…](https://explorer.testnet.chain.robinhood.com/tx/0xc353ba9d6149ceec0e1534b928544c98dc15e8f75d492e91ec1c329a7e2ce0cf)
- seed: [0x7587437e5a…](https://explorer.testnet.chain.robinhood.com/tx/0x7587437e5a843d74b353c05f0b8344a81d323c75f2c27de78fe5c754978fcbe9)
- seed: [0xa0ab372089…](https://explorer.testnet.chain.robinhood.com/tx/0xa0ab372089473f949e2637fd3b00a78b5804fe60d68548df81d0e2f5f6f35029)
- schedule-demo: [0x867b7f4794…](https://explorer.testnet.chain.robinhood.com/tx/0x867b7f4794551c0f2358fb467dab69ed9462bd95b3afc02743aa705a63be071d)
- cre band freeze: [0xb493cfc0d9…](https://explorer.testnet.chain.robinhood.com/tx/0xb493cfc0d9e0959e56c70250b283b62638f80564c524422f0545c0d0f2428fb4)
- frozen bid + withdraw: [0xd33791ffe4…](https://explorer.testnet.chain.robinhood.com/tx/0xd33791ffe40a5be9f361e0d99357eff80b1173cc6f8a4d8aed72c35025a2487d)
- frozen bid + withdraw: [0x1b6fa5ecae…](https://explorer.testnet.chain.robinhood.com/tx/0x1b6fa5ecae1a3af19140ec11dcc08ca7b787ccaeb5f35c1c08809e42cc8e4f08)
- frozen bid + withdraw: [0x94214693e1…](https://explorer.testnet.chain.robinhood.com/tx/0x94214693e14a4019dc465af9c22b9e75dd58d7f2dff8d7ead76fcc8b08e24abd)
- frozen bid + withdraw: [0x49536effdb…](https://explorer.testnet.chain.robinhood.com/tx/0x49536effdbbbf7c4716fb0b81f98ae06e5f83dbba8b871c39a7a3d5730af130f)
- over-borrow (expected revert): [0x7fc777c25c…](https://explorer.testnet.chain.robinhood.com/tx/0x7fc777c25ca5e7dcc75cf8c9746407a2c5e4bc9f772af9abb1d69a30bc9244f0) (reverted, expected)
- cre band mid: [0x0e0e599bda…](https://explorer.testnet.chain.robinhood.com/tx/0x0e0e599bdaddb3af62d9c5c517375224488899e51c79fc0fe62945365214fa1a)
- cre band late: [0x322118a7f9…](https://explorer.testnet.chain.robinhood.com/tx/0x322118a7f90b295c8f5ce2f1b613e3b39ecd17be23661cdea752eb095baad436)
- cre band resume: [0x7f8f329ccd…](https://explorer.testnet.chain.robinhood.com/tx/0x7f8f329ccd585cba46ab050ef3b6e5714e218ee94f7c513c0ccd36df5ca57cc3)
- reopen TSLA: [0x2a595948ec…](https://explorer.testnet.chain.robinhood.com/tx/0x2a595948eca3fc28bcdd03358ebf210e72ce5d86ad71c49a0b843d72fcf6c361)
- reopen AMZN: [0x130c871431…](https://explorer.testnet.chain.robinhood.com/tx/0x130c8714311a084e5e0c095b5f2891ced07ced57f28e7ae17c5b37d55d985c31)
- cre clear: [0xbfbe287709…](https://explorer.testnet.chain.robinhood.com/tx/0xbfbe287709c76e327781ca0086a2eef51bc25fa19b72c7f56e09d9fff1957a46)
- sweep dust TSLA: [0x4e4c906cdc…](https://explorer.testnet.chain.robinhood.com/tx/0x4e4c906cdc24cf34c77b2551e7a86a0ea82b78bec1b125422f725752ce5a8f5f)
