// Report bytes that F04 (BandRegistry) and F06 (CrossKeeper) decode, byte for byte (docs/specs/F07-plan.md §3.3–3.4).
// Envelope (ReportReceiver.sol:64-65): abi.encode(uint8 kind, uint64 chainSelector, uint64 scheduledAt, bytes payload)
//   0x00 kind · 0x20 chainSelector · 0x40 scheduledAt · 0x60 0x80 · 0x80 payload length · 0xA0 payload
// Kind 1 payload: abi.encode(BandUpdate[]) — 0x20, n, then 9 static words per update (Types.sol:155-165)
// Kind 2 payload: abi.encode(address asset, address[] users) — asset, 0x40, m, users
// Kind 3 payload: abi.encode(address asset, uint64 closureId) — 64 bytes
import { encodeAbiParameters, getAddress, type Address, type Hex } from "viem";

export const KIND_BAND = 1;
export const KIND_ENLIST = 2;
export const KIND_CLEAR = 3;
export const MIN_REPORT_LENGTH = 160; // ReportReceiver.MIN_REPORT_LENGTH
export const MAX_BAND_UPDATES = 16; // BandRegistry.MAX_BATCH
export const MAX_ENLIST_USERS = 32; // CrossKeeper.MAX_USERS
const U64 = (1n << 64n) - 1n;

export type BandUpdate = {
  asset: Address;
  closureId: bigint;
  anchor: bigint;
  lo: bigint;
  hi: bigint;
  fallbackLo: bigint;
  mode: number; // 0 NORMAL, 1 STRESS
  checkpoint: number; // 0 freeze, 1 mid, 2 late, 3 resume
  signalUsed: boolean;
};

export type Window = { closureId: number; freezeStart: number; resumeAt: number; crossEndsAt: number };

const BAND_UPDATE = {
  type: "tuple[]",
  components: [
    { name: "asset", type: "address" },
    { name: "closureId", type: "uint64" },
    { name: "anchor", type: "uint256" },
    { name: "lo", type: "uint256" },
    { name: "hi", type: "uint256" },
    { name: "fallbackLo", type: "uint256" },
    { name: "mode", type: "uint8" },
    { name: "checkpoint", type: "uint8" },
    { name: "signalUsed", type: "bool" },
  ],
} as const;

const WINDOWS = {
  type: "tuple[]",
  components: [
    { name: "closureId", type: "uint64" },
    { name: "freezeStart", type: "uint64" },
    { name: "resumeAt", type: "uint64" },
    { name: "crossEndsAt", type: "uint64" },
  ],
} as const;

function u64(x: bigint, what: string): bigint {
  if (x < 0n || x > U64) throw new Error(`${what} out of uint64 range: ${x}`);
  return x;
}

export function encodeEnvelope(kind: number, chainSelector: bigint, scheduledAt: bigint, payload: Hex): Hex {
  if (kind < 1 || kind > 3) throw new Error(`unknown kind ${kind}`);
  return encodeAbiParameters(
    [{ type: "uint8" }, { type: "uint64" }, { type: "uint64" }, { type: "bytes" }],
    [kind, u64(chainSelector, "chainSelector"), u64(scheduledAt, "scheduledAt"), payload],
  );
}

/** Kind 1. Rejects what BandRegistry would reject with BadBatchSize or BadBand (BandRegistry.sol:114-123). */
export function encodeBandReport(chainSelector: bigint, scheduledAt: bigint, updates: BandUpdate[]): Hex {
  if (updates.length === 0 || updates.length > MAX_BAND_UPDATES) throw new Error(`bad band batch size ${updates.length}`);
  for (const u of updates) {
    if (u.anchor === 0n || u.fallbackLo === 0n || u.lo === 0n || u.lo >= u.hi) throw new Error(`bad band for ${u.asset}`);
    if (u.mode !== 0 && u.mode !== 1) throw new Error(`bad mode ${u.mode}`);
    if (!Number.isInteger(u.checkpoint) || u.checkpoint < 0 || u.checkpoint > 3) throw new Error(`bad checkpoint ${u.checkpoint}`);
    u64(u.closureId, "closureId");
  }
  const payload = encodeAbiParameters([BAND_UPDATE], [updates.map((u) => ({ ...u, asset: getAddress(u.asset) }))]);
  return encodeEnvelope(KIND_BAND, chainSelector, scheduledAt, payload);
}

/** Kind 2 (CrossKeeper.sol:45): 1..32 users. */
export function encodeEnlistReport(chainSelector: bigint, scheduledAt: bigint, asset: Address, users: Address[]): Hex {
  if (users.length === 0 || users.length > MAX_ENLIST_USERS) throw new Error(`bad enlist batch size ${users.length}`);
  const payload = encodeAbiParameters([{ type: "address" }, { type: "address[]" }], [getAddress(asset), users.map((u) => getAddress(u))]);
  return encodeEnvelope(KIND_ENLIST, chainSelector, scheduledAt, payload);
}

/** Kind 3 (CrossKeeper.sol:50). closureId must be the on-chain current window's (C-8: the contract doesn't check it). */
export function encodeClearReport(chainSelector: bigint, scheduledAt: bigint, asset: Address, closureId: bigint): Hex {
  const payload = encodeAbiParameters([{ type: "address" }, { type: "uint64" }], [getAddress(asset), u64(closureId, "closureId")]);
  return encodeEnvelope(KIND_CLEAR, chainSelector, scheduledAt, payload);
}

/** abi.encode(Window[]) as F04's Schedule.load() would give BandRegistry.addWindows (T-S2). */
export function encodeWindows(ws: Window[]): Hex {
  return encodeAbiParameters(
    [WINDOWS],
    [ws.map((w) => ({ closureId: BigInt(w.closureId), freezeStart: BigInt(w.freezeStart), resumeAt: BigInt(w.resumeAt), crossEndsAt: BigInt(w.crossEndsAt) }))],
  );
}
