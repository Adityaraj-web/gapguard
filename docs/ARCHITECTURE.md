# Architecture

How the parts fit together, who can do what, and what happens when something stops. Everything here is built and runs on Robinhood Chain testnet. It is not audited.

![Gapguard architecture: a CRE workflow writes weekend bands on chain, the oracle combines them with the stock price feed for the lending market, and an auction clears liquidations at the reopen](../web/public/architecture.svg)

The figure shows 24/7 venues as an input. The workflow reads them, but the shipped band is built from past price gaps, and only an on-chain pool price can widen it.

## The parts

| Part | What it does |
|---|---|
| [CRE workflow](../cre/README.md) | Calculates a price band for each stock and sends it on chain. At the reopen, it tells the auction which loans to include and when to clear. |
| `BandRegistry` | Stores the closure schedule and the bands. The schedule alone decides whether the market is open, frozen or resuming. |
| `GapguardOracle` | Combines the stock price feed with the band. Returns a price for liquidations, a price for new borrowing that is never higher, and a risk level. |
| `GapguardMarket` | A small USDC lending market. Its liquidation maths is ported from Aave V4 (see [NOTICE.md](../NOTICE.md)). |
| `OpeningCross` | The auction at the reopen. It sells all the collateral of one stock at a single price. |
| `CrossKeeper` | Receives the workflow's auction instructions. |

The byte layout of the reports is in [contracts/README.md](../contracts/README.md#report-encoding-f07-must-produce-these-bytes).

## One weekend, step by step

1. **Open.** The price feed is live. New borrowing and liquidations both use its price.
2. **Frozen**, from Friday 20:00 to Sunday 20:00 New York time. The feed holds its last price. New borrowing, and withdrawing collateral while in debt, use the low end of the band if that is lower. Existing loans are still judged at the frozen price, so the band alone never triggers a liquidation. Traders can place and withdraw auction bids.
3. **Resuming**, for one hour from the reopen. Direct liquidation is switched off. Once the feed has published a new price, loans that can be liquidated join the auction, which clears near the end of the hour.
4. **Open again.** Whatever the auction did not sell goes back to the borrower's position, and direct liquidation works as before.

The auction never sells below a minimum price, which is set from the first band of the weekend and the reopened price. [opening-cross.md](notes/opening-cross.md) has the full rules and the timeline.

## Who can do what

Each claim links to the code at a fixed commit.

| Claim | Code |
|---|---|
| The market's phase comes from the owner's schedule, not from CRE | [BandRegistry, schedule][reg-add] and [phase][reg-phase] |
| Only the forwarder contract can deliver a report | [ReportReceiver][rr-sender] |
| Old, future-dated and repeated reports are refused | [ReportReceiver][rr-replay] |
| The owner can change the forwarder, price feeds, risk settings and auction contract, with no delay | [ReportReceiver][rr-owner], [GapguardOracle][or-owner], [GapguardMarket][mk-owner] |
| The auction contract can't be replaced while it holds collateral | [GapguardMarket][mk-venue] |
| With no band, the price for new borrowing is zero | [GapguardOracle][or-noband] |
| With an outdated band, new borrowing is paused | [GapguardOracle][or-stale] |
| Borrowing, and withdrawing collateral while in debt, must pass the risk check | [GapguardMarket][mk-risk] |
| Anyone can bid, add a loan that can be liquidated, clear and settle | [bid][x-bid], [enlist][x-enlist], [clear][x-clear], [settle][x-settle] |
| Only the auction contract can move collateral into an auction | [GapguardMarket][mk-enlist] |
| The auction clears at or above its minimum price | [OpeningCross][x-reserve] |

On testnet, the second row protects nothing: the forwarder there checks no signatures, so anyone can send reports through it.

## If CRE does not run

- **No band arrives at all.** New borrowing stops, and so does withdrawing collateral while in debt. The auction can't open, because [it needs the first band][x-noband], and [direct liquidation is switched off][mk-usecross] during the auction window. Liquidations wait until the window ends, one hour after the reopen on the live schedule.
- **Bands stop partway through.** After 2 hours the last band counts as outdated, and new borrowing and withdrawals while in debt pause. The auction still works, because anyone can add loans to it and clear it.
- **The owner never loaded the closure.** The contracts treat the weekend as a normal day. There is no band, no borrowing limit and no auction.

## The rest of the repo

- `py/` holds the data pipeline, the band model, the replay and the testnet demo runner. The replay and the contracts use the same integer maths, checked with shared test cases.
- `web/` is the website. Its simulator runs the auction maths in the browser.
- `research/spike/` is the first study, which asked whether the weekend gap is a real problem.

Known problems are in [LIMITATIONS.md](LIMITATIONS.md).

[reg-add]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/BandRegistry.sol#L72
[reg-phase]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/BandRegistry.sol#L164-L168
[rr-sender]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cre/ReportReceiver.sol#L61
[rr-replay]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cre/ReportReceiver.sol#L68-L73
[rr-owner]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cre/ReportReceiver.sol#L86
[or-owner]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/GapguardOracle.sol#L43
[mk-owner]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/market/GapguardMarket.sol#L97-L122
[mk-venue]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/market/GapguardMarket.sol#L111-L113
[or-noband]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/GapguardOracle.sol#L95-L98
[or-stale]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/GapguardOracle.sol#L101-L105
[mk-risk]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/market/GapguardMarket.sol#L436-L440
[mk-enlist]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/market/GapguardMarket.sol#L239-L242
[mk-usecross]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/market/GapguardMarket.sol#L204-L206
[x-bid]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cross/OpeningCross.sol#L136
[x-enlist]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cross/OpeningCross.sol#L210
[x-clear]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cross/OpeningCross.sol#L256
[x-settle]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cross/OpeningCross.sol#L289
[x-reserve]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cross/OpeningCross.sol#L276-L280
[x-noband]: https://github.com/Adityaraj-web/gapguard/blob/c7a07a8a2b4c34ac6e63bc40149fcfc2c19ccd09/contracts/src/cross/OpeningCross.sol#L426-L427
