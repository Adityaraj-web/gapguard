// Injected-wallet discovery and chain switching (F10 plan §5, owner answer Q4). viem only, no wallet library.
// EIP-6963 first; window.ethereum only if no wallet announces itself. The visitor always picks the wallet.
import { ADD_CHAIN_PARAMS, CHAIN_ID, CHAIN_ID_HEX } from "@/config/chain";

export interface Eip1193 {
  request(args: { method: string; params?: unknown }): Promise<unknown>;
  on?(event: string, f: (...a: unknown[]) => void): void;
  removeListener?(event: string, f: (...a: unknown[]) => void): void;
}

export interface WalletOption {
  id: string;
  name: string;
  icon?: string;
  rdns?: string;
  provider: Eip1193;
  source: "eip6963" | "window.ethereum";
}

type Win = EventTarget & { ethereum?: Eip1193 };

/** Collect EIP-6963 announcements for `waitMs`; fall back to window.ethereum only if none came. */
export async function discoverWallets(win: Win, waitMs = 400): Promise<WalletOption[]> {
  const found = new Map<string, WalletOption>();
  const on = (e: Event) => {
    const d = (e as CustomEvent).detail as { info?: { uuid: string; name: string; icon?: string; rdns?: string }; provider?: Eip1193 };
    if (!d?.info?.uuid || !d.provider || found.has(d.info.uuid)) return;
    found.set(d.info.uuid, { id: d.info.uuid, name: d.info.name, icon: d.info.icon, rdns: d.info.rdns, provider: d.provider, source: "eip6963" });
  };
  win.addEventListener("eip6963:announceProvider", on);
  win.dispatchEvent(new Event("eip6963:requestProvider"));
  await new Promise((r) => setTimeout(r, waitMs));
  win.removeEventListener("eip6963:announceProvider", on);
  if (found.size) return [...found.values()];
  return win.ethereum
    ? [{ id: "window.ethereum", name: "Injected wallet (window.ethereum)", provider: win.ethereum, source: "window.ethereum" }]
    : [];
}

/** The wallet's chain right now: always a fresh eth_chainId request, never a cached value. */
export async function liveChainId(p: Eip1193): Promise<number> {
  return Number.parseInt(String(await p.request({ method: "eth_chainId" })), 16);
}

const unknownChain = (e: unknown) => {
  const x = e as { code?: number; data?: { originalError?: { code?: number } }; message?: string };
  return x?.code === 4902 || x?.data?.originalError?.code === 4902 || /unrecognized chain|not added|unknown chain/i.test(x?.message ?? "");
};

/** Ask the wallet to switch to 46630, adding it first if the wallet does not know it. Returns the live chain id. */
export async function ensureChain(p: Eip1193): Promise<number> {
  try {
    await p.request({ method: "wallet_switchEthereumChain", params: [{ chainId: CHAIN_ID_HEX }] });
  } catch (e) {
    if (!unknownChain(e)) throw e;
    await p.request({ method: "wallet_addEthereumChain", params: [ADD_CHAIN_PARAMS] });
    // Some wallets (Rabby among them) switch as part of adding; only switch again if they did not.
    const id = await liveChainId(p);
    if (id === CHAIN_ID) return id;
    await p.request({ method: "wallet_switchEthereumChain", params: [{ chainId: CHAIN_ID_HEX }] });
  }
  return liveChainId(p);
}

export async function requestAccount(p: Eip1193): Promise<`0x${string}`> {
  const a = (await p.request({ method: "eth_requestAccounts" })) as string[];
  if (!a?.length) throw new Error("The wallet returned no account.");
  return a[0] as `0x${string}`;
}
