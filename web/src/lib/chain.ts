// Chain reads (F10 plan §5): every refresh pins one block (the latest at its start) and reads everything through
// Multicall3 aggregate3 (allowFailure) at that block, so a card's values share one "read at block N" label.
// Public RPC only (config/chain.ts). Event history only for BandUpdated, bounded by the shown window's blocks.
import { createPublicClient, encodeAbiParameters, http, keccak256, parseAbiItem, type Abi, type PublicClient } from "viem";
import { PUBLIC_RPC, robinhoodTestnet } from "@/config/chain";
import type { CallResult } from "./state";
import type { Window } from "./schedule";
import type { ClaimRecord } from "./crossview";

let client: PublicClient | null = null;
export function publicClient(): PublicClient {
  client ??= createPublicClient({
    chain: robinhoodTestnet,
    transport: http(PUBLIC_RPC, { timeout: 20_000, retryCount: 1, retryDelay: 1_500 }),
  }) as PublicClient;
  return client;
}

export interface Call {
  address: `0x${string}`;
  abi: Abi;
  functionName: string;
  args?: readonly unknown[];
}

export interface Pinned {
  block: bigint;
  blockTime: number;
}

/** The block every read of one refresh uses. */
export async function pin(c: PublicClient = publicClient()): Promise<Pinned> {
  const b = await c.getBlock({ blockTag: "latest" });
  return { block: b.number, blockTime: Number(b.timestamp) };
}

/** One aggregate3 at the pinned block; one result per call, failures kept per call. */
export async function readAt(p: Pinned, calls: readonly Call[], c: PublicClient = publicClient()): Promise<CallResult<unknown>[]> {
  if (!calls.length) return [];
  const r = await c.multicall({
    contracts: calls as never,
    allowFailure: true,
    blockNumber: p.block,
    batchSize: 0,
  });
  return (r as { status: "success" | "failure"; result?: unknown; error?: unknown }[]).map((x) =>
    x.status === "success" ? { status: "success", result: x.result } : { status: "failure", error: x.error },
  );
}

/** OpeningCross.crossIdOf(closureId, asset) = keccak256(abi.encode(uint64, address)), computed locally. */
export const crossIdOf = (closureId: bigint, asset: `0x${string}`): `0x${string}` =>
  keccak256(encodeAbiParameters([{ type: "uint64" }, { type: "address" }], [closureId, asset]));

export const toWindow = (w: { closureId: bigint; freezeStart: bigint; resumeAt: bigint; crossEndsAt: bigint }): Window => ({
  closureId: w.closureId,
  freezeStart: Number(w.freezeStart),
  resumeAt: Number(w.resumeAt),
  crossEndsAt: Number(w.crossEndsAt),
});

// ---------------------------------------------------------------- block at a time (for bounded event history)

const blockCache = new Map<number, bigint>();

/** A block at or a little before time `t` (≤ 120 s early): estimate from the block rate, then ≤ 4 probes. */
export async function blockAtOrBefore(t: number, head: Pinned, c: PublicClient = publicClient()): Promise<bigint> {
  const hit = blockCache.get(t);
  if (hit !== undefined) return hit;
  if (t >= head.blockTime) return head.block;
  const ref = await c.getBlock({ blockNumber: head.block > 20_000n ? head.block - 20_000n : 0n });
  const rate = Math.max(0.1, 20_000 / Math.max(1, head.blockTime - Number(ref.timestamp)));
  let est = head.block - BigInt(Math.ceil((head.blockTime - t) * rate));
  for (let i = 0; i < 4; i++) {
    if (est < 0n) est = 0n;
    const b = await c.getBlock({ blockNumber: est });
    const err = Number(b.timestamp) - t;
    if (err <= 0 && err >= -120) break;
    est -= BigInt(Math.ceil((err + 60) * rate));
  }
  blockCache.set(t, est);
  return est;
}

export const CLAIMED_EVENT = parseAbiItem(
  "event Claimed(uint256 indexed bidId, address indexed bidder, uint256 collateral, uint256 spent, uint256 refund)",
);

/** The Claimed record of each given bid (OpeningCross), from the block at the cross's clearAt to the pinned head.
 *  A bid missing from the map was not found in that range; the page says so rather than showing zeros. */
export async function claimedEvents(
  cross: `0x${string}`,
  bidIds: bigint[],
  clearAt: number,
  head: Pinned,
  c: PublicClient = publicClient(),
): Promise<Map<bigint, ClaimRecord>> {
  const out = new Map<bigint, ClaimRecord>();
  if (bidIds.length === 0) return out;
  const from = await blockAtOrBefore(clearAt, head, c);
  const logs = await c.getLogs({ address: cross, event: CLAIMED_EVENT, args: { bidId: bidIds }, fromBlock: from, toBlock: head.block });
  for (const l of logs) {
    const a = l.args as { bidId: bigint; collateral: bigint; spent: bigint; refund: bigint };
    out.set(a.bidId, { collateral: a.collateral, spent: a.spent, refund: a.refund, txHash: l.transactionHash!, blockNumber: l.blockNumber! });
  }
  return out;
}

export const BAND_UPDATED = parseAbiItem(
  "event BandUpdated(address indexed asset, uint64 indexed closureId, uint256 anchor, uint256 lo, uint256 hi, uint256 fallbackLo, uint8 mode, uint8 checkpoint, bool signalUsed)",
);

export interface BandEvent {
  asset: `0x${string}`;
  closureId: bigint;
  anchor: bigint;
  lo: bigint;
  hi: bigint;
  fallbackLo: bigint;
  mode: number;
  checkpoint: number;
  signalUsed: boolean;
  blockNumber: bigint;
  txHash: `0x${string}`;
}

/** BandUpdated for one window, from the block at its freeze to its end (or the pinned head). */
export async function bandHistory(registry: `0x${string}`, w: Window, head: Pinned, c: PublicClient = publicClient()) {
  const from = await blockAtOrBefore(w.freezeStart, head, c);
  const to = w.crossEndsAt <= head.blockTime ? await blockAtOrBefore(w.crossEndsAt + 120, head, c) : head.block;
  const logs = await c.getLogs({ address: registry, event: BAND_UPDATED, args: { closureId: w.closureId }, fromBlock: from, toBlock: to });
  return {
    fromBlock: from,
    toBlock: to,
    events: logs.map((l) => ({ ...(l.args as Omit<BandEvent, "blockNumber" | "txHash">), blockNumber: l.blockNumber!, txHash: l.transactionHash! })),
  };
}
