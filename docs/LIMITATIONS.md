# Limitations

What Gapguard gets wrong, what the numbers can't tell you, and what is missing. The most important points come first. Each dollar figure from the labelled historical replay is a total over all 653 closures in it, not the result of one weekend.

## The results

- **Gapguard leaves more debt stuck at the reopen.** In the labelled historical replay, $101.2k of debt could not be liquidated when the price feed restarted on Sunday evening, against $0 without Gapguard. The worst single closure left $34.3k. All of it was resolved after the stock market opened, but lenders carried that risk for longer than they would have without Gapguard.
- **The cause is the auction's minimum price (O-12).** It is set from the first weekend band. In 19 auctions, across 7 closures, the stock reopened below that minimum, so nobody had a reason to bid. These were some of the largest price drops in the data, when the auction is needed most. How to fix this is undecided, and any fix needs a new, separately labelled replay.
- **The saving is small.** Borrowers' liquidation cost fell from $8.0k to $5.3k, summed over all the closures from 2015 to 2026.
- **Real data is thin.** Of the 13 real closures from launch to 14 December 2026, only 2 had positions that could be liquidated, worth $693 in total.
- **Safety has a cost.** The borrowing limit withholds $448.2k of borrowing capacity on an average weekend, whether or not prices then fall.
- **Without Gapguard, nothing got stuck.** Today's positions are small next to the trading pools, so the replay does not show that the existing design fails at the reopen. That worry is a reason for this design, not a finding.

## The model

- Each closure is replayed on the Aave positions of 12 December 2026. Nobody adds collateral, repays or borrows in response. A different day's positions give different totals; the [F08 report](../py/results/f08/REPORT.md) lists two other days.
- Of the 51 real liquidations up to 4 December 2026, 48 happened on weekdays. The replay covers only closures.
- The price drop is the stock's move from one day's close to the next open. The price feed's own jump is usually smaller.
- Pool depth comes from one pool per token, measured at one time. Gas costs and front-running are left out.
- The bidders are modelled: traders who buy in the auction and sell in the pool. Nobody has bid with real money.
- Some supplied tokens are not switched on as collateral, and the position snapshots don't record that. The replay inferred the token for 62 positions (F-001).

## The band

- It is built from past price gaps. A band based on weekend perpetual-futures prices failed a width test fixed in advance, so the shipped band does not use them. Only a price from an on-chain pool can change it, and only by making it wider.
- Weekend perpetual prices for these stocks go back about a year, so that test had little data.

## The price feed

- The feed updates on a 0.5% move, or at least every 24 hours, during its trading hours. It does not update while the market is closed ([Base's documentation](https://docs.base.org/specifications/b20/tokenized-stocks), read 29 December 2026).
- So the frozen price can already be old when the freeze begins. At the start of the Christmas 2026 closure, Amazon's price was 19.0 hours old ([data](https://github.com/Adityaraj-web/gapguard/blob/df114875607fc3d4d0624e0dc1207c9b00cb45db/py/data/oracle_reopen.csv)). Gapguard's band starts from that price and does not correct for its age.

## Trust and security

- **No audit.** Don't use this with real funds.
- **One key controls the settings.** The owner can change price feeds, risk settings and the source of reports, with no delay.
- **No schedule means no protection.** If the owner has not loaded a closure, the contracts treat the weekend as a normal day.
- **No band means no auction.** Liquidations then wait until the auction window ends.
- **CRE runs only as a simulation, started by hand.** Deployment access was requested on 4 December 2026 and had not been granted by 29 December 2026.
- **On testnet, anyone can submit reports.** The testnet forwarder contract checks no signatures.

## The testnet runs

- Prices were replayed, the stock tokens came from a faucet, and anyone can mint the test dollars. The runs show that the contracts do what the model predicts. They are not evidence about mainnet.
- No completed testnet run included a bid from outside the project. That was only shown on a local copy of the chain.

## Operations

- When Ethereum fees spike, some keeper reports can need more gas than CRE allows (O-13).
- One gas check in the CRE runbook mixes two kinds of gas (O-14).
- Seven lines of the deployment check look identical, although they check different tokens (O-15).
- The CRE command-line tool is one version behind (O-16).
- If CRE goes down during a demo, the run can't be resumed (O-17).

The open items are described in [DECISIONS.md](DECISIONS.md#open).

## License

Some files are derived from Aave V4, which is not under the MIT license. Its text limits use to test environments until it changes to MIT. The Solidity files still carry the wrong header (O-18). See [NOTICE.md](../NOTICE.md).
