# Integrations

**These are proposals. Nothing on this page is built, and neither the Aave nor the Morpho team has reviewed it.** Facts about other projects were read on 29 December 2026 from the pages and source code linked here.

Gapguard has three parts that a lending market could adopt separately: a price band while the stock feed is frozen, a borrowing limit based on that band, and one auction for the liquidations at the reopen. The auction has an unsolved problem in large crashes (O-12, see [LIMITATIONS.md](LIMITATIONS.md)), so the first two are closer to usable.

## Aave V4

Aave's stock market on Base is one "spoke", with its own risk settings and price oracle.

| Part | What would have to change |
|---|---|
| Band and borrowing limit | The spoke reads [one price per asset][sp-price], for borrowing and for liquidation. A separate, lower price for new borrowing needs a change to the spoke's code. |
| Borrowing limit, without new code | A risk manager could add a stricter setting before each closure. Aave V4 keeps [several versions of an asset's risk settings][aave-overview], and a new version applies to a loan only when its owner borrows, withdraws or enables collateral. This reduces what can be borrowed. It does not use the band. |
| Auction | [Anyone can liquidate][sp-liq] at any time. During the hour after a reopen, liquidations would have to go through the auction instead. That also needs a change to the spoke's code. |

The second row is the smallest step. It has a trap: the same settings also decide when a loan can be liquidated. [Adding a version][sp-add] leaves existing loans alone, but [editing one][sp-edit] affects every loan that uses it. A borrower who borrows during the closure also keeps the stricter setting afterwards, until their next such action.

Aave's liquidation formulas, with links to each source line, are in [aave-v4-liquidation.md](notes/aave-v4-liquidation.md).

## Morpho Blue

Morpho lists several stock tokens as collateral for USDG loans on Robinhood Chain, with loan-to-value limits of 62.5% or 77% (from Morpho's public API, listed markets only; recorded in [CONTEXT.md](CONTEXT.md#markets-at-risk)).

A Morpho market's settings, including its oracle, [can't be changed after it is created][mo-create]. So nothing here can be added to an existing market.

| Part | What would have to change |
|---|---|
| Band | A new market could use an oracle that knows the band. But Morpho uses one price for [borrowing][mo-health] and for [liquidation][mo-liq], so a lower weekend price would also liquidate existing loans. Gapguard avoids that on purpose. |
| Borrowing limit | It would need a separate contract that users borrow through. Morpho itself would still allow direct borrowing at the frozen price. |
| Auction | It could run as a liquidator that sells collateral at one price. But anyone can liquidate directly, so it could be bypassed. |

Losses matter more here, because [bad debt is taken from the lenders of that one market][mo-bad] straight away.

## Related services

- **Chainlink 24/7** publishes stock prices on weekends. Aave's Horizon market is its [launch partner](https://chain.link/blog/introducing-chainlink-24-7). A weekend price could replace part of Gapguard's band. The announcement does not mention a confidence range, which is what the band adds.
- **The current stock feeds on Base** hold their last price while the market is closed. [Base's documentation](https://docs.base.org/specifications/b20/tokenized-stocks) tells developers never to liquidate against a frozen feed. Gapguard's own market does allow it during the freeze, as Aave's does.

## What production would need

1. A fix for the auction's minimum price (O-12), tested in a new labelled replay.
2. An independent audit.
3. CRE workflows running on Chainlink's network instead of in simulation. [Deployment needs approval](https://docs.chain.link/cre/guides/operations/deploying-workflows).
4. Limits on bids and loans per auction that are hard to fill with spam. The [current limits](notes/opening-cross.md#caps-griefing-and-spam-demo-values-production-notes) suit a demo.
5. Rules on who may bid. Coinbase's stock tokens, for example, are [offered only outside the United States](https://docs.base.org/specifications/b20/tokenized-stocks).
6. Shared control and a delay on owner actions, instead of one key.
7. An answer on licensing. Parts of the code derive from Aave V4, whose license text prohibits production use (see [NOTICE.md](../NOTICE.md)).

[sp-price]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/Spoke.sol#L725
[sp-liq]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/Spoke.sol#L347
[sp-add]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/Spoke.sol#L191
[sp-edit]: https://github.com/aave/aave-v4/blob/c1856d565a7b63b7c7e75a2797064eb981af15f4/src/spoke/Spoke.sol#L207
[aave-overview]: https://github.com/aave/aave-v4/blob/1feac3f66307e62d62fab285d6e68d5634bb96fd/docs/overview.md
[mo-create]: https://github.com/morpho-org/morpho-blue/blob/019087435a57416792e0d6f074f65ca01c394a90/src/Morpho.sol#L150-L158
[mo-health]: https://github.com/morpho-org/morpho-blue/blob/019087435a57416792e0d6f074f65ca01c394a90/src/Morpho.sol#L515-L518
[mo-liq]: https://github.com/morpho-org/morpho-blue/blob/019087435a57416792e0d6f074f65ca01c394a90/src/Morpho.sol#L361
[mo-bad]: https://github.com/morpho-org/morpho-blue/blob/019087435a57416792e0d6f074f65ca01c394a90/src/Morpho.sol#L390-L401
