# Gapguard

**A prototype that protects lending markets when tokenized stocks reopen after a weekend.**

[Website](https://gapguard-six.vercel.app) · [Try the auction](https://gapguard-six.vercel.app/simulator/) · [Watch a testnet weekend](https://gapguard-six.vercel.app/timeline/) · [Limitations](docs/LIMITATIONS.md)

Tokenized US stocks now back stablecoin loans, but their price feeds stop from Friday to Sunday evening while borrowing and liquidations stay open. Gapguard is a prototype risk layer for that gap. I tested it in a labelled historical replay: a model that applies 653 past market closures, from 2015 to 2026, to the Aave loans open on 12 December 2026. Summed over all 653 closures, it cut borrowers' liquidation cost from $8.0k to $5.3k. It also left $101.2k of debt stuck at the reopen, where the existing design left none. Lenders lost $0 either way.

## What I found

**Price gaps alone would not have caused losses for lenders.** The worst weekend or holiday drop in 651 closures since 2015 was 14.9% (Tesla). At Aave's settings, the smallest drop that could cost lenders money is 16.65% (Microsoft), even for a loan already at its liquidation limit. This assumes liquidations go through at Aave's normal bonus. So I built Gapguard around the next question: what happens to those liquidations when the price feed restarts?

**Gapguard made one thing better and one thing worse.** This table is from the labelled historical replay. It is a model, not real events, and each dollar figure in the first four rows is a total over all 653 closures.

| | Without Gapguard | With Gapguard | |
|---|---|---|---|
| Borrowers' liquidation cost | $8.0k | $5.3k | better |
| Debt stuck at the reopen | $0 | $101.2k | **worse** |
| Debt still stuck after the stock market opens | $0 | $0 | same |
| Lenders' losses | $0 | $0 | same |
| Borrowing capacity withheld, average per weekend | none | $448.2k | the price of the borrowing limit |

For scale, $157.0k of debt could be liquidated across all the closures. The worst single closure left $34.3k stuck with Gapguard. All the stuck debt was resolved after the stock market opened.

**Why debt gets stuck.** The auction has a minimum price, set early in the weekend. In 19 auctions, across 7 closures, the stock reopened below it, so nobody had a reason to bid. That is an open problem, and it shows up in large drops, when the auction matters most.

**Read this with care.** Of 51 real liquidations on Aave's stock market up to 4 December 2026, 48 happened on weekdays, which the replay does not cover. The full method and results are in the [F08 report](py/results/f08/REPORT.md).

## How it works

![Gapguard architecture: a CRE workflow writes weekend bands on chain, the oracle combines them with the stock price feed for the lending market, and an auction clears liquidations at the reopen](web/public/architecture.svg)

1. **Price band.** While the feed is frozen, a [Chainlink CRE](https://docs.chain.link/cre) workflow publishes a range for where each stock could reopen. The range comes from past gaps. The stock token's price in an on-chain trading pool can make it wider, never narrower. I also tried weekend perpetual-futures prices, but they failed a test I had fixed in advance, so the band does not use them.
2. **Borrowing limit.** While the band is in force, new borrowing and withdrawing collateral from a loan both use the low end of the band if it is below the feed's price. The band never triggers a liquidation: those still use the feed's price.
3. **Opening auction.** At the reopen, collateral from all the liquidations in one stock is sold together at a single price. If the sale raises more than the debt, the borrower gets the rest.

More detail: [architecture](docs/ARCHITECTURE.md), and [what Aave or Morpho would need to change](docs/INTEGRATIONS.md) to use it.

## What is real and what is not

| | |
|---|---|
| **Measured** | Past price gaps, how the price feeds behave, trading pool depth, Aave positions |
| **Modelled** | The replay results above, including the bidders |
| **Only on testnet** | The contracts, with replayed prices and test tokens. Three replayed weekends matched the model exactly. That shows the code does what the model says. It is not evidence about mainnet. |
| **Not done** | An audit, a mainnet deployment, a CRE workflow running on Chainlink's network |

## Limitations

- Not audited. Don't use it with real funds.
- The saving comes from modest amounts, added up over all the closures from 2015 to 2026. In the 13 real closures from launch to 14 December 2026, only 2 had loans that could be liquidated.
- The minimum price problem is not solved.

The full list is in [LIMITATIONS.md](docs/LIMITATIONS.md).

## Run it

You need [Foundry](https://getfoundry.sh), [uv](https://docs.astral.sh/uv/), [Bun](https://bun.sh) and Node 22. The order matters: the Python and Bun tests read files that `forge build` creates. These commands need no keys, no `.env` file and no paid services.

```bash
git clone https://github.com/Adityaraj-web/gapguard && cd gapguard
git submodule update --init contracts/lib/forge-std contracts/lib/openzeppelin-contracts
(cd contracts && forge build)

(cd contracts && forge test)
(cd py && uv run pytest)
(cd cre/gapguard-workflow && bun install && bun test)
(cd web && npm ci && npm test)
(cd research/spike && uv run pytest)
(cd py && uv run gg docs check)
```

One Python test is skipped on a fresh clone, because it reads a download cache that is not in the repo. The last command compares the results on this page with the files they come from.

| Folder | What is in it |
|---|---|
| [`contracts/`](contracts/README.md) | Solidity contracts (Foundry) |
| [`py/`](py/README.md) | Data, band model, replay, testnet runner |
| [`cre/`](cre/README.md) | CRE workflow (TypeScript, Bun) |
| [`web/`](web/README.md) | Website (static Next.js) |
| [`research/spike/`](research/spike/README.md) | First study: is the gap a real problem? |

Some other commands in those folders do need more: rebuilding the data needs a free Base RPC key, and simulating the CRE workflow needs a free Chainlink account. `.env.example` lists the settings.

## Read more

- Reports: [first study](research/spike/REPORT.md), [band model](https://github.com/Adityaraj-web/gapguard/blob/88b9d5f7300aaabb3cde09630ad0e5ac87a9ab23/py/results/f03/REPORT.md), [historical replay](py/results/f08/REPORT.md), [testnet runs](docs/DEMO.md)
- Background: [decisions](docs/DECISIONS.md), [verified facts](docs/CONTEXT.md), [specs and plans](docs/specs)

## License

MIT, except for eight files derived from Aave V4, which are under Aave's Business Source License. [NOTICE.md](NOTICE.md) lists them.

Its data, hosting and testnet use only free tiers. Built by Adityaraj Paul with Claude Code.
