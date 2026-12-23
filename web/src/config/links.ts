// Chain id, explorer and repository links, with no import: static pages use these without pulling in viem (F10b).
// Sources: see config/chain.ts, which re-exports them.
export const CHAIN_ID = 46630;
export const EXPLORER = "https://explorer.testnet.chain.robinhood.com";
export const REPO_URL = "https://github.com/Adityaraj-web/gapguard";

export const txUrl = (h: string) => `${EXPLORER}/tx/${h}`;
export const addressUrl = (a: string) => `${EXPLORER}/address/${a}`;
