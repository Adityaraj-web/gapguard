# Gapguard

**Weekend-gap risk for lending markets that accept tokenized stocks as collateral.**

Since September 2026, tokenized US stocks back stablecoin loans on Aave V4 (Base) and Morpho (Robinhood Chain). The equity price feeds behind these markets run 24/5: they hold their last value from Friday 8pm to Sunday 8pm ET, while borrowing, withdrawals and liquidations stay open. Meanwhile the same stocks keep trading around the clock, as perps and as on-chain tokens.

Gapguard asks three questions:
1. How large is the gap between the frozen weekend price and the reopen price, and when does it become bad debt for lenders?
2. Can 24/7 weekend signals become an honest uncertainty band before the market reopens?
3. What should a lending market do with that band, both for new borrowing and for the liquidations that all trigger at reopen?

## Status
Phase 0: validation spike (F01). No protocol code yet. Architecture is decided after the spike; see `docs/DECISIONS.md`.