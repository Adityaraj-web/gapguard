// Workflow config (config/<target>.json): addresses and limits only. No keys, no RPC URLs (those live in
// cre/project.yaml as ${VAR} and in cre/.env). An invalid config throws, so the workflow sends nothing.
import { getAddress, isAddress, type Address } from "viem";
import type { BlockTag } from "./chain";
import type { Closure } from "./schedule";
import { CHAIN_SELECTORS } from "./chains";

export type AssetCfg = {
  ticker: string; // F03 sigma key (AAPL … TSLA); unknown tickers use sigma.default
  asset: Address; // the receiver's asset key (46630 token for demo; Base c-token for shadow)
  feed: Address | null; // price source when no oracle is configured (shadow: the Coinbase source on Base)
  pool: Address | null; // DEX pool for widening (shadow only, D-011)
  hlCoin: string | null; // HIP-3 coin, e.g. xyz:TSLA (fetched only if the checkpoint uses the signal)
};

export type KeeperCfg = {
  market: Address;
  cross: Address;
  keeper: Address; // CrossKeeper (receiver of kinds 2 and 3)
  maxBorrowers: number;
  nEnlist: number; // users per ENLIST report, from KeeperReportGas (≤ 32)
};

export type Config = {
  target: "demo" | "shadow" | "local";
  writeChain: string; // chain of the receivers; its selector goes into every envelope
  readChain: string; // chain of the price feeds and pools
  readBlock: BlockTag;
  multicall3: Address;
  schedule: "bundled" | Closure[];
  registry: Address | null; // BandRegistry on writeChain: window cross-check and replay pre-check
  bandReceiver: Address | null; // null: the band report is logged, never written (shadow until F09)
  oracle: Address | null; // GapguardOracle on readChain (feedOf); null: use assets[].feed
  assets: AssetCfg[];
  gasLimit: { band: string; enlist: string; clear: string };
  keeper: KeeperCfg | null;
  hip3Url: string;
};

export const MAX_USER_SUBCALLS = 128;
const CRE_TX_GAS_LIMIT = 10_000_000n; // ChainWrite.EVM.TransactionGasLimit (cre workflow limits export)

function fail(msg: string): never {
  throw new Error(`config: ${msg}`);
}

function addr(v: unknown, what: string): Address {
  if (typeof v !== "string" || !isAddress(v, { strict: false })) fail(`${what} is not an address`);
  return getAddress(v);
}

function addrOrNull(v: unknown, what: string): Address | null {
  return v === null || v === undefined ? null : addr(v, what);
}

function int(v: unknown, what: string, lo: number, hi: number): number {
  if (typeof v !== "number" || !Number.isInteger(v) || v < lo || v > hi) fail(`${what} must be an integer in [${lo}, ${hi}]`);
  return v;
}

function gas(v: unknown, what: string): string {
  if (typeof v !== "string" || !/^[0-9]+$/.test(v)) fail(`${what} must be a decimal string`);
  const g = BigInt(v);
  if (g <= 0n || g > CRE_TX_GAS_LIMIT) fail(`${what} must be in (0, ${CRE_TX_GAS_LIMIT}]`);
  return v;
}

function closures(v: unknown): Closure[] {
  if (!Array.isArray(v) || v.length === 0) fail("schedule must be \"bundled\" or a non-empty closure list");
  return v.map((c: any, i: number) => {
    const n = (k: string) => int(c?.[k], `schedule[${i}].${k}`, 0, Number.MAX_SAFE_INTEGER);
    const out: Closure = {
      id: typeof c?.id === "string" ? c.id : fail(`schedule[${i}].id`),
      closureId: n("closureId"), freezeStart: n("freezeStart"), resumeAt: n("resumeAt"), crossEndsAt: n("crossEndsAt"), hlCloseAt: n("hlCloseAt"),
      checkpoints: Array.isArray(c?.checkpoints)
        ? c.checkpoints.map((k: any) => ({ name: typeof k?.name === "string" ? k.name : fail("checkpoint name"), t: int(k?.t, "checkpoint t", 0, Number.MAX_SAFE_INTEGER) }))
        : fail(`schedule[${i}].checkpoints`),
    };
    if (!(out.freezeStart < out.resumeAt && out.resumeAt < out.crossEndsAt)) fail(`schedule[${i}] times out of order`);
    return out;
  });
}

export function parseConfig(raw: unknown): Config {
  const c = raw as any;
  if (!c || typeof c !== "object") fail("not an object");
  if (!["demo", "shadow", "local"].includes(c.target)) fail("target must be demo, shadow or local");
  for (const k of ["writeChain", "readChain"]) if (!(c[k] in CHAIN_SELECTORS)) fail(`${k} unknown: ${c[k]}`);
  if (c.readBlock !== "latest" && c.readBlock !== "finalized") fail("readBlock must be latest or finalized");
  if (!Array.isArray(c.assets) || c.assets.length === 0 || c.assets.length > 16) fail("assets must hold 1..16 entries");
  const assets: AssetCfg[] = c.assets.map((a: any, i: number) => ({
    ticker: typeof a?.ticker === "string" && a.ticker ? a.ticker : fail(`assets[${i}].ticker`),
    asset: addr(a?.asset, `assets[${i}].asset`),
    feed: addrOrNull(a?.feed, `assets[${i}].feed`),
    pool: addrOrNull(a?.pool, `assets[${i}].pool`),
    hlCoin: a?.hlCoin === undefined || a?.hlCoin === null ? null : typeof a.hlCoin === "string" ? a.hlCoin : fail(`assets[${i}].hlCoin`),
  }));
  const k = c.keeper;
  const keeper: KeeperCfg | null =
    k === null || k === undefined
      ? null
      : {
          market: addr(k.market, "keeper.market"),
          cross: addr(k.cross, "keeper.cross"),
          keeper: addr(k.keeper, "keeper.keeper"),
          maxBorrowers: int(k.maxBorrowers, "keeper.maxBorrowers", 1, 256),
          nEnlist: int(k.nEnlist, "keeper.nEnlist", 1, 32),
        };
  const cfg: Config = {
    target: c.target,
    writeChain: c.writeChain,
    readChain: c.readChain,
    readBlock: c.readBlock,
    multicall3: addr(c.multicall3, "multicall3"),
    schedule: c.schedule === "bundled" ? "bundled" : closures(c.schedule),
    registry: addrOrNull(c.registry, "registry"),
    bandReceiver: addrOrNull(c.bandReceiver, "bandReceiver"),
    oracle: addrOrNull(c.oracle, "oracle"),
    assets,
    gasLimit: { band: gas(c.gasLimit?.band, "gasLimit.band"), enlist: gas(c.gasLimit?.enlist, "gasLimit.enlist"), clear: gas(c.gasLimit?.clear, "gasLimit.clear") },
    keeper,
    hip3Url: typeof c.hip3Url === "string" && c.hip3Url.startsWith("https://") ? c.hip3Url : fail("hip3Url must be https"),
  };
  if (cfg.target === "shadow" && cfg.keeper !== null) fail("shadow runs the band handler only (keeper must be null)");
  if (cfg.bandReceiver !== null && cfg.registry === null) fail("a band receiver needs the registry for the window check");
  if (cfg.keeper !== null && cfg.registry === null) fail("the keeper needs the registry for the window check");
  // user reads: (2 + assets) sub-calls per borrower; ≤ 128 sub-calls is ≤ 7 Multicall3 calls (+2 head reads) of 15
  if (cfg.keeper !== null && cfg.keeper.maxBorrowers * (2 + cfg.assets.length) > MAX_USER_SUBCALLS)
    fail(`keeper.maxBorrowers × (2 + assets) must be ≤ ${MAX_USER_SUBCALLS} (read budget)`);
  if (cfg.keeper !== null && (cfg.oracle === null || cfg.readChain !== cfg.writeChain)) fail("the keeper needs the oracle on the write chain (reopen gate)");
  return cfg;
}
