// Robinhood Chain testnet, the only chain the site reads or writes (F10 plan §4, D-017, D-019). Committed, no env.
// Sources:
//   RPC  https://rpc.testnet.chain.robinhood.com — docs.robinhood.com/chain/connecting, "Public Endpoints" table, RPC
//        row, testnet column (read 2026-12-17). Public, rate-limited, CORS open (*), state history ≈ 23 min
//        (py/scripts/diag_f10_public_rpc.py; docs/CONTEXT.md 2026-12-17).
//   id 46630 and explorer — same page, "Network Configuration" table.
//   Multicall3 0xcA11bde05977b3631167028862bE2a173976CA11 — 3,808 bytes of code on 46630 (CONTEXT, F07 G8).
import { defineChain } from "viem";

export const CHAIN_ID = 46630;
export const CHAIN_ID_HEX = "0xb626";
export const PUBLIC_RPC = "https://rpc.testnet.chain.robinhood.com";
export const EXPLORER = "https://explorer.testnet.chain.robinhood.com";
export const MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11" as const;
export const REPO_URL = "https://github.com/Adityaraj-web/gapguard";

export const robinhoodTestnet = defineChain({
  id: CHAIN_ID,
  name: "Robinhood Chain Testnet",
  nativeCurrency: { name: "Ether", symbol: "ETH", decimals: 18 },
  rpcUrls: { default: { http: [PUBLIC_RPC] } },
  blockExplorers: { default: { name: "Blockscout", url: EXPLORER } },
  contracts: { multicall3: { address: MULTICALL3 } },
  testnet: true,
});

/** wallet_addEthereumChain parameters (EIP-3085). */
export const ADD_CHAIN_PARAMS = {
  chainId: CHAIN_ID_HEX,
  chainName: "Robinhood Chain Testnet",
  nativeCurrency: { name: "Ether", symbol: "ETH", decimals: 18 },
  rpcUrls: [PUBLIC_RPC],
  blockExplorerUrls: [EXPLORER],
} as const;

export const txUrl = (h: string) => `${EXPLORER}/tx/${h}`;
export const addressUrl = (a: string) => `${EXPLORER}/address/${a}`;
