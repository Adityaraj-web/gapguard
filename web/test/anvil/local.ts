// Opt-in Anvil helpers (F10 step 4). Local only, by construction:
//   - the one RPC is the constant ANVIL below; nothing here reads process.env, .env or any configured RPC, and
//     assertLocal() refuses every other URL (the fixture is a fork that also answers eth_chainId 46630, so the site's
//     chain guard alone cannot tell it from the real testnet);
//   - the node must say it is anvil (web3_clientVersion) before anything is sent;
//   - the bidder key is generated at run time (generatePrivateKey) and never written anywhere.
import { createWalletClient, http, type Hex, type PrivateKeyAccount } from "viem";
import { robinhoodTestnet } from "@/config/chain";
import type { Eip1193 } from "@/lib/wallet";

export const ANVIL = "http://127.0.0.1:8545" as const;

export function assertLocal(url: string): void {
  if (url !== ANVIL) throw new Error(`refusing: the Anvil tests use ${ANVIL} only, not ${url}`);
}

export class RpcError extends Error {
  constructor(
    readonly code: number,
    message: string,
    readonly data?: unknown,
  ) {
    super(message);
  }
}

let nextId = 1;
/** One JSON-RPC call to the local node. */
export async function rpc<T = unknown>(method: string, params: unknown[] = [], url: string = ANVIL): Promise<T> {
  assertLocal(url);
  const r = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ jsonrpc: "2.0", id: nextId++, method, params }),
  });
  const j = (await r.json()) as { result?: T; error?: { code: number; message: string; data?: unknown } };
  if (j.error) throw new RpcError(j.error.code, j.error.message, j.error.data);
  return j.result as T;
}

/** Refuse unless the node at ANVIL is anvil and answers chain 46630 (the fork) or 31337. */
export async function assertAnvil(): Promise<number> {
  const client = await rpc<string>("web3_clientVersion");
  if (!/anvil/i.test(client)) throw new Error(`refusing: the node at ${ANVIL} is not anvil (${client})`);
  const id = Number(await rpc<string>("eth_chainId"));
  if (id !== 46630 && id !== 31337) throw new Error(`refusing: chain id ${id}`);
  return id;
}

export type ReceiptGetter = (h: Hex) => Promise<{ status: Hex } | null>;
const getFrom = (url: string): ReceiptGetter => (h) => rpc<{ status: Hex } | null>("eth_getTransactionReceipt", [h], url);

/** Wait for h to succeed. Anvil returns the hash of eth_send(Raw)Transaction before the receipt is queryable, so the
 *  receipt is polled (every 50 ms, up to timeoutMs); status 0 throws with the status and the hash. */
export async function waitSuccess(h: Hex, get: ReceiptGetter = getFrom(ANVIL), timeoutMs = 15_000): Promise<{ status: Hex }> {
  const until = Date.now() + timeoutMs;
  for (;;) {
    const r = await get(h);
    if (r) {
      if (Number(r.status) !== 1) throw new Error(`transaction ${h} reverted (status ${r.status})`);
      return r;
    }
    if (Date.now() >= until) throw new Error(`no receipt for ${h} after ${timeoutMs} ms`);
    await new Promise((res) => setTimeout(res, 50));
  }
}

export const now = async (): Promise<number> => Number((await rpc<{ timestamp: Hex }>("eth_getBlockByNumber", ["latest", false])).timestamp);

/** Mine the next block at exactly t (Anvil time travel, local only). */
export async function warp(t: number): Promise<void> {
  await rpc("evm_setNextBlockTimestamp", [`0x${t.toString(16)}`]);
  await rpc("evm_mine");
}

/** Send a transaction from an impersonated address (local only): used to deliver a band report as the forwarder. */
export async function sendAs(from: Hex, to: Hex, data: Hex): Promise<Hex> {
  await rpc("anvil_impersonateAccount", [from]);
  await rpc("anvil_setBalance", [from, "0x56BC75E2D63100000"]);
  try {
    const h = await rpc<Hex>("eth_sendTransaction", [{ from, to, data, gas: "0x989680" }]);
    await waitSuccess(h);
    return h;
  } finally {
    await rpc("anvil_stopImpersonatingAccount", [from]);
  }
}

/** An EIP-1193 provider like a browser wallet's, backed by a run-time key: it estimates gas first (so a revert comes
 *  back as the node's JSON-RPC error with its revert data, as a wallet's would), then signs locally and sends the raw
 *  transaction to ANVIL. Every other method is forwarded to ANVIL. */
export function keyProvider(account: PrivateKeyAccount, url: string = ANVIL): Eip1193 & { sent: Hex[] } {
  assertLocal(url);
  const wc = createWalletClient({ account, chain: robinhoodTestnet, transport: http(url) });
  const sent: Hex[] = [];
  return {
    sent,
    async request({ method, params }: { method: string; params?: unknown }) {
      const ps = (params ?? []) as unknown[];
      switch (method) {
        case "eth_accounts":
        case "eth_requestAccounts":
          return [account.address];
        case "eth_sendTransaction": {
          const tx = ps[0] as { to: Hex; data?: Hex; value?: Hex };
          const call = { from: account.address, to: tx.to, data: tx.data, value: tx.value };
          const gas = BigInt(await rpc<Hex>("eth_estimateGas", [call], url));
          const h = await wc.sendTransaction({
            to: tx.to,
            data: tx.data,
            value: tx.value ? BigInt(tx.value) : undefined,
            gas: (gas * 13n) / 10n,
          });
          await waitSuccess(h, getFrom(url));
          sent.push(h);
          return h;
        }
        default:
          return rpc(method, ps, url);
      }
    },
  } as Eip1193 & { sent: Hex[] };
}

// ------------------------------------------------------------------ snapshot (owner: rerun without a new fixture)
/** Before the bid test: revert the fork to the snapshot taken right after the fixture deploy (saved in `file`, gitignored,
 *  keyed to the fixture's registry), then take a fresh one, since evm_revert consumes it. No file yet, or one for
 *  another deployment: this is a fresh fixture, so snapshot it now. */
export async function resetToFixtureSnapshot(file: string, registry: string): Promise<"reverted" | "first"> {
  const { existsSync, readFileSync, writeFileSync } = await import("node:fs");
  let how: "reverted" | "first" = "first";
  if (existsSync(file)) {
    const s = JSON.parse(readFileSync(file, "utf8")) as { registry: string; id: Hex };
    if (s.registry.toLowerCase() === registry.toLowerCase()) {
      if (!(await rpc<boolean>("evm_revert", [s.id]))) throw new Error(`evm_revert ${s.id} failed: restart and redeploy the fixture`);
      how = "reverted";
    }
  }
  const id = await rpc<Hex>("evm_snapshot");
  writeFileSync(file, JSON.stringify({ registry, id }) + "\n");
  return how;
}
