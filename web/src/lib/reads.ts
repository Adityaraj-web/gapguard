// Page data loaders (F10 plan §5). Each takes a reader `rd` that runs one Multicall3 aggregate3 at the refresh's
// pinned block (lib/chain.readAt bound to a Pinned), so every value returned shares that block. Several rounds are
// allowed (later rounds depend on earlier answers); all rounds use the same block. Pure apart from `rd`; unit tests
// pass a fake chain.
import type { Abi } from "viem";
import { BandRegistryAbi, GapguardMarketAbi, GapguardOracleAbi, MockUSDCAbi, OpeningCrossAbi } from "@/generated/abi";
import { DEPLOYMENT, WALLETS } from "@/generated/deployment";
import { SHADOW_ASSETS } from "@/generated/shadow_assets";
import { fromCall, type CallResult, type Read } from "./state";
import { displayWindow, type Window } from "./schedule";
import type { Call } from "./chain";
import type { ClaimRecord } from "./crossview";

export type Reader = (calls: readonly Call[]) => Promise<CallResult<unknown>[]>;
type Addr = `0x${string}`;

const K = DEPLOYMENT.contracts;
export const ADDR = {
  registry: K.BandRegistry.address as Addr,
  shadow: K.ShadowBandRegistry.address as Addr,
  oracle: K.GapguardOracle.address as Addr,
  market: K.GapguardMarket.address as Addr,
  cross: K.OpeningCross.address as Addr,
  usdc: K.MockUSDC.address as Addr,
};
export const STOCKS: { ticker: string; asset: Addr }[] = Object.entries(DEPLOYMENT.stocks).map(([ticker, a]) => ({
  ticker,
  asset: a as Addr,
}));

export const PHASE_NAME = ["OPEN", "FROZEN", "RESUMING"] as const;
export const BAND_MODE = ["NORMAL", "STRESS"] as const;
export const checkpointName = (c: number) => (c === 255 ? "fallback only" : (["freeze", "mid", "late", "resume"][c] ?? `#${c}`));
export const BID_STATUS: Record<number, string> = { 0: "none", 1: "active", 2: "withdrawn", 3: "claimed" };
export const MAX_WINDOWS = 16; // newest windows read per registry
export const MAX_BID_SCAN = 512; // newest bid ids read per refresh

const ROLE = new Map(Object.entries(WALLETS).map(([r, a]) => [a.toLowerCase(), r]));
export const tickerOf = (a: string) => STOCKS.find((s) => s.asset.toLowerCase() === a.toLowerCase())?.ticker ?? null;
export const roleOf = (a: string) => ROLE.get(a.toLowerCase()) ?? null;

const c = (address: Addr, abi: Abi, functionName: string, args?: readonly unknown[]): Call => ({ address, abi, functionName, args });

/** Ticks with at least one bid, highest first, from bitmapOf's two words (bit i of word w = tick 256w + i). */
export function ticksFromBitmap(w0: bigint, w1: bigint): number[] {
  const out: number[] = [];
  for (const [base, w] of [[256, w1], [0, w0]] as const)
    for (let i = 255; i >= 0; i--) if ((w >> BigInt(i)) & 1n) out.push(base + i);
  return out;
}

// ------------------------------------------------------------------ shared: registry windows

export interface Band {
  anchor: bigint;
  lo: bigint;
  hi: bigint;
  fallbackLo: bigint;
  updatedAt: bigint;
  mode: number;
  checkpoint: number;
  signalUsed: boolean;
}
const noBand = (b: Band) => (b.updatedAt === 0n ? "no band reported for this window" : null);

export async function loadWindows(rd: Reader, registry: Addr): Promise<Read<Window[]>> {
  const [n] = await rd([c(registry, BandRegistryAbi as Abi, "windowCount")]);
  if (n.status === "failure") return fromCall(n) as Read<Window[]>;
  const count = Number(n.result as bigint);
  const first = Math.max(0, count - MAX_WINDOWS);
  const idx = Array.from({ length: count - first }, (_, i) => first + i);
  const r = await rd(idx.map((i) => c(registry, BandRegistryAbi as Abi, "windowAtIndex", [BigInt(i)])));
  const ws: Window[] = [];
  for (const x of r) {
    if (x.status === "failure") return fromCall(x) as Read<Window[]>;
    const w = x.result as { closureId: bigint; freezeStart: bigint; resumeAt: bigint; crossEndsAt: bigint };
    ws.push({ closureId: w.closureId, freezeStart: Number(w.freezeStart), resumeAt: Number(w.resumeAt), crossEndsAt: Number(w.crossEndsAt) });
  }
  return { status: "ok", value: ws };
}

// ------------------------------------------------------------------ /weekend

export interface Quote {
  phase: number;
  price: bigint;
  borrowPrice: bigint;
  liquidationPrice: bigint;
  riskLevel: number;
  closureId: bigint;
  bandUpdatedAt: bigint;
  stale: boolean;
}

export interface WeekendData {
  windows: Read<Window[]>;
  shown: { window: Window; current: boolean } | null;
  maxBandAge: Read<bigint>;
  settleBuffer: Read<bigint>;
  assets: { ticker: string; asset: Addr; band: Read<Band>; firstBand: Read<Band>; quote: Read<Quote> }[];
  shadow: {
    windows: Read<Window[]>;
    shown: { window: Window; current: boolean } | null;
    next: Window | null;
    bands: { ticker: string; asset: Addr; band: Read<Band> }[];
  };
}

function shownOf(ws: Read<Window[]>, t: number): { window: Window; current: boolean } | null {
  if (ws.status !== "ok") return null;
  const d = displayWindow(ws.value, t);
  return d ? { window: ws.value[d.index], current: d.current } : null;
}

export async function loadWeekend(rd: Reader, t: number): Promise<WeekendData> {
  const [windows, sw] = await Promise.all([loadWindows(rd, ADDR.registry), loadWindows(rd, ADDR.shadow)]);
  const shown = shownOf(windows, t);
  const sshown = shownOf(sw, t);
  const snext = sw.status === "ok" ? (sw.value.find((w) => w.freezeStart > t) ?? null) : null;
  const sWin = sshown?.current ? sshown.window : snext;

  const calls: Call[] = [c(ADDR.registry, BandRegistryAbi as Abi, "maxBandAge"), c(ADDR.cross, OpeningCrossAbi as Abi, "settleBuffer")];
  for (const s of STOCKS) {
    calls.push(c(ADDR.oracle, GapguardOracleAbi as Abi, "quote", [s.asset]));
    if (shown) {
      calls.push(c(ADDR.registry, BandRegistryAbi as Abi, "bandFor", [s.asset, shown.window.closureId]));
      calls.push(c(ADDR.registry, BandRegistryAbi as Abi, "firstBandFor", [s.asset, shown.window.closureId]));
    }
  }
  if (sWin) for (const s of SHADOW_ASSETS) calls.push(c(ADDR.shadow, BandRegistryAbi as Abi, "bandFor", [s.asset, sWin.closureId]));
  const r = await rd(calls);
  let i = 0;
  const maxBandAge = fromCall(r[i++] as CallResult<bigint>);
  const settleBuffer = fromCall(r[i++] as CallResult<bigint>);
  const noWindow: Read<Band> = { status: "absent", reason: "no demo window to show" };
  const assets = STOCKS.map((s) => {
    const quote = fromCall(r[i++] as CallResult<Quote>);
    const band = shown ? fromCall(r[i++] as CallResult<Band>, noBand) : noWindow;
    const firstBand = shown ? fromCall(r[i++] as CallResult<Band>, noBand) : noWindow;
    return { ...s, quote, band, firstBand };
  });
  const bands = SHADOW_ASSETS.map((s) => ({
    ticker: s.ticker,
    asset: s.asset as Addr,
    band: sWin ? fromCall(r[i++] as CallResult<Band>, noBand) : ({ status: "absent", reason: "no shadow window scheduled" } as Read<Band>),
  }));
  return { windows, shown, maxBandAge, settleBuffer, assets, shadow: { windows: sw, shown: sshown, next: snext, bands } };
}

// ------------------------------------------------------------------ /market

export interface CollateralConfig {
  listed: boolean;
  decimals: number;
  collateralFactor: number;
  maxLiquidationBonus: number;
  liquidationFee: number;
}
export interface Position {
  debt: bigint;
  pending: bigint;
  surplus: bigint;
  assets: readonly Addr[];
  amounts: readonly bigint[];
}

export interface MarketData {
  totals: Record<"totalSupplied" | "totalWithdrawn" | "totalDebt" | "totalPending" | "badDebt" | "totalSurplus" | "availableLiquidity", Read<bigint>>;
  usdc: { symbol: Read<string>; decimals: Read<number> };
  stressCfMultiplierBps: Read<bigint>;
  assets: { ticker: string; asset: Addr; config: Read<CollateralConfig>; quote: Read<Quote> }[];
  borrowers: Read<{ address: Addr; role: string | null; position: Read<Position>; hf: Read<bigint>; riskHf: Read<bigint> }[]>;
}

const TOTALS = ["totalSupplied", "totalWithdrawn", "totalDebt", "totalPending", "badDebt", "totalSurplus", "availableLiquidity"] as const;

export async function loadMarket(rd: Reader): Promise<MarketData> {
  const m = GapguardMarketAbi as Abi;
  const head = [
    ...TOTALS.map((f) => c(ADDR.market, m, f)),
    c(ADDR.usdc, MockUSDCAbi as Abi, "symbol"),
    c(ADDR.usdc, MockUSDCAbi as Abi, "decimals"),
    c(ADDR.market, m, "stressCfMultiplierBps"),
    c(ADDR.market, m, "borrowers"),
    ...STOCKS.flatMap((s) => [c(ADDR.market, m, "collateralConfig", [s.asset]), c(ADDR.oracle, GapguardOracleAbi as Abi, "quote", [s.asset])]),
  ];
  const r = await rd(head);
  let i = 0;
  const totals = Object.fromEntries(TOTALS.map((f) => [f, fromCall(r[i++] as CallResult<bigint>)])) as MarketData["totals"];
  const symbol = fromCall(r[i++] as CallResult<string>);
  const decimals = fromCall(r[i++] as CallResult<number>);
  const stressCfMultiplierBps = fromCall(r[i++] as CallResult<bigint>);
  const bl = fromCall(r[i++] as CallResult<readonly Addr[]>, (v) => (v.length ? null : "no borrowers on the market"));
  const assets = STOCKS.map((s) => ({
    ...s,
    config: fromCall(r[i++] as CallResult<CollateralConfig>),
    quote: fromCall(r[i++] as CallResult<Quote>),
  }));
  if (bl.status !== "ok") return { totals, usdc: { symbol, decimals }, stressCfMultiplierBps, assets, borrowers: bl as Read<never> };
  const per = await rd(bl.value.flatMap((a) => [c(ADDR.market, m, "positionOf", [a]), c(ADDR.market, m, "healthFactor", [a]), c(ADDR.market, m, "riskHealthFactor", [a])]));
  const borrowers = bl.value.map((a, j) => ({
    address: a,
    role: roleOf(a),
    position: fromCall(per[3 * j] as CallResult<Position>),
    hf: fromCall(per[3 * j + 1] as CallResult<bigint>),
    riskHf: fromCall(per[3 * j + 2] as CallResult<bigint>),
  }));
  return { totals, usdc: { symbol, decimals }, stressCfMultiplierBps, assets, borrowers: { status: "ok", value: borrowers } };
}

// ------------------------------------------------------------------ /cross

export interface CrossResult {
  mode: number;
  price: bigint;
  fullFrom: bigint;
  proTick: bigint;
  supply: bigint;
  qAbove: bigint;
  aAbove: bigint;
  qTick: bigint;
  rTick: bigint;
  bTick: bigint;
  sold: bigint;
  raised: bigint;
}
export interface CrossState {
  opened: boolean;
  asset: Addr;
  closureId: bigint;
  resumeAt: bigint;
  clearAt: bigint;
  crossEndsAt: bigint;
  anchor: bigint;
  lo: bigint;
  maxBonus: bigint;
  floor: bigint;
  tickSize: bigint;
  k: bigint;
  maxBids: bigint;
  maxLots: bigint;
  minBidBudget: bigint;
  activeBids: bigint;
  unclaimedBids: bigint;
  supply: bigint;
  unsettledLots: bigint;
  oraclePrice: bigint;
  reserve: bigint;
  result: CrossResult;
  claimedCollateral: bigint;
  claimedSpent: bigint;
  paidToLots: bigint;
  returnedToLots: bigint;
  swept: boolean;
}
export interface Lot {
  user: Addr;
  repay: bigint;
  seized: bigint;
  cumSeized: bigint;
  settled: boolean;
}
export interface Bid {
  id: bigint;
  crossId: `0x${string}`;
  bidder: Addr;
  tick: number;
  status: number;
  budget: bigint;
}

export interface CrossAsset {
  ticker: string;
  asset: Addr;
  crossId: `0x${string}`;
  cross: Read<CrossState>;
  firstBand: Read<Band>;
  listed: Read<boolean>; // registry.isAsset && market.collateralConfig.listed
  config: Read<CollateralConfig>;
  reopened: Read<{ ok: boolean; updatedAt: bigint }>;
  oracle: Read<Quote>;
  ticks: Read<{ tick: number; budget: Read<bigint>; count: Read<bigint> }[]>;
  lots: Read<{ lot: Read<Lot>; preview: Read<{ sold: bigint; proceeds: bigint; returned: bigint }> }[]>;
  bids: { bid: Bid; preview: Read<{ collateral: bigint; spent: bigint; refund: bigint }> }[];
  /** After a clear: the Claimed records of this cross's claimed bids (set by the /cross loader; absent before). */
  claims?: Read<Map<bigint, ClaimRecord>>;
}

export interface CrossData {
  windows: Read<Window[]>;
  shown: { window: Window; current: boolean } | null;
  settleBuffer: Read<bigint>;
  tickBps: Read<bigint>;
  minBidBudget: Read<bigint>;
  usdc: { symbol: Read<string>; decimals: Read<number> };
  nextBidId: Read<bigint>;
  bidsScanned: { from: bigint; to: bigint } | null;
  assets: CrossAsset[];
}

export async function loadCross(rd: Reader, t: number, crossIdOf: (cid: bigint, a: Addr) => `0x${string}`): Promise<CrossData> {
  const x = OpeningCrossAbi as Abi;
  const windows = await loadWindows(rd, ADDR.registry);
  const shown = shownOf(windows, t);
  const r1 = await rd([
    c(ADDR.cross, x, "settleBuffer"),
    c(ADDR.cross, x, "tickBps"),
    c(ADDR.cross, x, "minBidBudget"),
    c(ADDR.usdc, MockUSDCAbi as Abi, "symbol"),
    c(ADDR.usdc, MockUSDCAbi as Abi, "decimals"),
    c(ADDR.cross, x, "nextBidId"),
    ...STOCKS.map((s) => c(ADDR.oracle, GapguardOracleAbi as Abi, "quote", [s.asset])),
    ...(shown
      ? STOCKS.flatMap((s) => {
          const id = crossIdOf(shown.window.closureId, s.asset);
          return [
            c(ADDR.cross, x, "crossOf", [s.asset, shown.window.closureId]),
            c(ADDR.cross, x, "bitmapOf", [id]),
            c(ADDR.cross, x, "lotCount", [s.asset, shown.window.closureId]),
            c(ADDR.cross, x, "reopened", [s.asset, BigInt(shown.window.resumeAt)]),
            c(ADDR.registry, BandRegistryAbi as Abi, "firstBandFor", [s.asset, shown.window.closureId]),
            c(ADDR.registry, BandRegistryAbi as Abi, "isAsset", [s.asset]),
            c(ADDR.market, GapguardMarketAbi as Abi, "collateralConfig", [s.asset]),
          ];
        })
      : []),
  ]);
  let i = 0;
  const settleBuffer = fromCall(r1[i++] as CallResult<bigint>);
  const tickBps = fromCall(r1[i++] as CallResult<bigint>);
  const minBidBudget = fromCall(r1[i++] as CallResult<bigint>);
  const usdc = { symbol: fromCall(r1[i++] as CallResult<string>), decimals: fromCall(r1[i++] as CallResult<number>) };
  const nextBidId = fromCall(r1[i++] as CallResult<bigint>);
  const quotes = STOCKS.map(() => fromCall(r1[i++] as CallResult<Quote>));
  const base: Omit<CrossData, "assets"> = { windows, shown, settleBuffer, tickBps, minBidBudget, usdc, nextBidId, bidsScanned: null };
  if (!shown) {
    const none = { status: "absent", reason: "no demo window to show" } as const;
    return {
      ...base,
      assets: STOCKS.map((s, j) => ({ ...s, crossId: "0x" as `0x${string}`, cross: none, firstBand: none, listed: none, config: none, reopened: none, oracle: quotes[j], ticks: none, lots: none, bids: [] })),
    };
  }
  const cid = shown.window.closureId;
  const pre = STOCKS.map((s, j) => {
    const cross = fromCall(r1[i++] as CallResult<CrossState>, (v) => (v.opened ? null : "cross not opened (no bid and no lot yet)"));
    const bm = fromCall(r1[i++] as CallResult<readonly [bigint, bigint]>);
    const lc = fromCall(r1[i++] as CallResult<bigint>);
    const ro = r1[i++] as CallResult<readonly [boolean, bigint]>;
    const reopened: Read<{ ok: boolean; updatedAt: bigint }> =
      ro.status === "success" ? { status: "ok", value: { ok: ro.result[0], updatedAt: ro.result[1] } } : (fromCall(ro) as never);
    const firstBand = fromCall(r1[i++] as CallResult<Band>, noBand);
    const isAsset = r1[i++] as CallResult<boolean>;
    const cfg = r1[i++] as CallResult<CollateralConfig>;
    const listed: Read<boolean> =
      isAsset.status === "failure" ? fromCall(isAsset) : cfg.status === "failure" ? (fromCall(cfg) as never) : { status: "ok", value: isAsset.result && cfg.result.listed };
    return { ...s, crossId: crossIdOf(cid, s.asset), cross, bm, lc, reopened, firstBand, listed, config: fromCall(cfg), oracle: quotes[j] };
  });

  // round 2: ticks, lots, bids (newest ≤ MAX_BID_SCAN ids)
  const calls: Call[] = [];
  const plan = pre.map((p) => {
    const ticks = p.bm.status === "ok" ? ticksFromBitmap(p.bm.value[0], p.bm.value[1]) : [];
    const nLots = p.lc.status === "ok" ? Number(p.lc.value) : 0;
    for (const tk of ticks) calls.push(c(ADDR.cross, x, "tickBudget", [p.crossId, BigInt(tk)]), c(ADDR.cross, x, "tickBidCount", [p.crossId, BigInt(tk)]));
    for (let l = 0; l < nLots; l++) calls.push(c(ADDR.cross, x, "lotAt", [p.asset, cid, BigInt(l)]), c(ADDR.cross, x, "previewLot", [p.asset, cid, BigInt(l)]));
    return { ticks, nLots };
  });
  let scan: { from: bigint; to: bigint } | null = null;
  if (nextBidId.status === "ok" && nextBidId.value > 1n) {
    const to = nextBidId.value - 1n; // ids start at 1
    const from = to - BigInt(MAX_BID_SCAN) + 1n > 1n ? to - BigInt(MAX_BID_SCAN) + 1n : 1n;
    scan = { from, to };
    for (let id = from; id <= to; id++) calls.push(c(ADDR.cross, x, "bidOf", [id]));
  }
  const r2 = await rd(calls);
  let k = 0;
  const assets: CrossAsset[] = pre.map((p, j) => {
    const ticks: CrossAsset["ticks"] =
      p.bm.status === "ok"
        ? { status: "ok", value: plan[j].ticks.map((tk) => ({ tick: tk, budget: fromCall(r2[k++] as CallResult<bigint>), count: fromCall(r2[k++] as CallResult<bigint>) })) }
        : (p.bm as Read<never>);
    const lots: CrossAsset["lots"] =
      p.lc.status === "ok"
        ? {
            status: "ok",
            value: Array.from({ length: plan[j].nLots }, () => {
              const lot = fromCall(r2[k++] as CallResult<Lot>);
              const pv = r2[k++] as CallResult<readonly [bigint, bigint, bigint]>;
              const preview: Read<{ sold: bigint; proceeds: bigint; returned: bigint }> =
                pv.status === "success" ? { status: "ok", value: { sold: pv.result[0], proceeds: pv.result[1], returned: pv.result[2] } } : (fromCall(pv) as never);
              return { lot, preview };
            }),
          }
        : (p.lc as Read<never>);
    return { ticker: p.ticker, asset: p.asset, crossId: p.crossId, cross: p.cross, firstBand: p.firstBand, listed: p.listed, config: p.config, reopened: p.reopened, oracle: p.oracle, ticks, lots, bids: [] };
  });
  const byCross = new Map(assets.map((a) => [a.crossId.toLowerCase(), a]));
  const mine: { a: CrossAsset; bid: Bid }[] = [];
  if (scan)
    for (let id = scan.from; id <= scan.to; id++) {
      const b = r2[k++];
      if (b.status !== "success") continue;
      const v = b.result as { crossId: `0x${string}`; bidder: Addr; tick: number; status: number; budget: bigint };
      const a = byCross.get(v.crossId.toLowerCase());
      if (a) mine.push({ a, bid: { id, crossId: v.crossId, bidder: v.bidder, tick: Number(v.tick), status: Number(v.status), budget: v.budget } });
    }
  // round 3: previewClaim for this window's bids
  if (mine.length) {
    const r3 = await rd(mine.map((m) => c(ADDR.cross, x, "previewClaim", [m.bid.id])));
    mine.forEach((m, j) => {
      const pv = r3[j] as CallResult<readonly [bigint, bigint, bigint]>;
      m.a.bids.push({
        bid: m.bid,
        preview: pv.status === "success" ? { status: "ok", value: { collateral: pv.result[0], spent: pv.result[1], refund: pv.result[2] } } : (fromCall(pv) as never),
      });
    });
  }
  return { ...base, bidsScanned: scan, assets };
}
