// Band handler (FROZEN): report contents, reads, Q3/Q4 signal and mode rules, DEX widening, fail-closed paths
// (T-F1), replay pre-check (T-F2), shadow never writes (T-S4), DEX price golden (T-D1).
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { getAddress, type Address, type Hex } from "viem";
import { compute, modeFor, type BandParams } from "../lib/bandmath";
import { encodeBandReport, type BandUpdate } from "../lib/report";
import { SCHEDULE } from "../generated/schedule";
import { PARAMS_JSON, PARAMS_SHA256 } from "../generated/params";
import { VECTORS_JSON } from "../generated/vectors";
import { parseConfig, type Config } from "../lib/config";
import { sqrtPriceToD } from "../lib/dex";
import { lastCompletedClose } from "../lib/hip3";
import { dispatch, execute, type Ctx } from "../handlers/dispatch";
import { FakeChain, Logs, MC3, WriterSpy, candles } from "./fakes";

const SHIPPED = JSON.parse(PARAMS_JSON) as BandParams;
const SYNTH = JSON.parse(VECTORS_JSON).synthetic_params as BandParams;
const SEL = 2032988798112970440n;
const C = SCHEDULE.find((c) => c.id === "2026-12-04_2026-12-07")!;
const AT = C.freezeStart + 300; // the :05 slot after the freeze
const TSLA = getAddress("0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E");
const AMZN = getAddress("0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02");
const REG = getAddress("0x00000000000000000000000000000000000000E1");
const ORACLE = getAddress("0x00000000000000000000000000000000000000E2");
const FEED_T = getAddress("0x00000000000000000000000000000000000000F1");
const FEED_A = getAddress("0x00000000000000000000000000000000000000F2");
const P_T = 40_588_400_000n;
const P_A = 25_590_000_000n;
const RH = "robinhood-testnet";
const BASE = "ethereum-mainnet-base-1";

const win = () => ({ closureId: BigInt(C.closureId), freezeStart: BigInt(C.freezeStart), resumeAt: BigInt(C.resumeAt), crossEndsAt: BigInt(C.crossEndsAt) });
const round = (answer: bigint, updatedAt: number) => [7n, answer, BigInt(updatedAt), BigInt(updatedAt), 7n];

function demoCfg(over: Partial<Config> = {}): Config {
  return parseConfig({
    target: "demo", writeChain: RH, readChain: RH, readBlock: "latest", multicall3: MC3, schedule: "bundled",
    registry: REG, bandReceiver: REG, oracle: ORACLE,
    assets: [{ ticker: "TSLA", asset: TSLA }, { ticker: "AMZN", asset: AMZN }],
    gasLimit: { band: "5000000", enlist: "10000000", clear: "10000000" }, keeper: null,
    hip3Url: "https://api.hyperliquid.xyz/info", ...over,
  });
}

type Setup = { rh: FakeChain; logs: Logs; ctx: Ctx; feeds: Record<string, any>; regImpl: Record<string, any> };

function demo(opts: { params?: BandParams; paramsSha?: string; cfg?: Config; hip3?: Ctx["hip3"] } = {}): Setup {
  const rh = new FakeChain();
  const regImpl: Record<string, any> = { currentWindow: () => [true, win()], lastScheduledAt: () => 0n };
  const feeds: Record<string, any> = {
    [FEED_T]: { latestRoundData: () => round(P_T, C.freezeStart - 3600), decimals: () => 8 },
    [FEED_A]: { latestRoundData: () => round(P_A, C.freezeStart - 60), decimals: () => 8 },
  };
  rh.registry(REG, regImpl).oracle(ORACLE, { feedOf: (a: Address) => (a.toLowerCase() === TSLA.toLowerCase() ? FEED_T : FEED_A) });
  rh.feed(FEED_T, new Proxy({}, { get: (_t, k) => feeds[FEED_T][k as string] }));
  rh.feed(FEED_A, new Proxy({}, { get: (_t, k) => feeds[FEED_A][k as string] }));
  const logs = new Logs();
  const ctx: Ctx = {
    cfg: opts.cfg ?? demoCfg(), params: opts.params ?? SHIPPED, paramsSha: opts.paramsSha ?? PARAMS_SHA256, expectedParamsSha: PARAMS_SHA256,
    schedule: SCHEDULE, readers: { [RH]: rh }, hip3: opts.hip3 ?? null, log: logs.log,
  };
  return { rh, logs, ctx, feeds, regImpl };
}

function expected(params: BandParams, at: number, k: string, idx: number, anchors: [Address, string, bigint][]): Hex {
  const us: BandUpdate[] = anchors.map(([asset, tk, P]) => {
    const b = compute(params, { P, ticker: tk, checkpoint: k, mode: "normal", r: null, signalAgeMin: null, D: null });
    return { asset, closureId: BigInt(C.closureId), anchor: P, lo: b.lo, hi: b.hi, fallbackLo: b.fallbackLo, mode: modeFor(params, k, b.reason), checkpoint: idx, signalUsed: false };
  });
  return encodeBandReport(SEL, BigInt(at), us);
}

describe("band report (demo)", () => {
  test("FROZEN at freeze+5 min: one kind-1 report for TSLA and AMZN, bytes = encoder(F03 compute)", () => {
    const s = demo();
    const plans = dispatch(s.ctx, AT);
    expect(plans.length).toBe(1);
    expect(plans[0]!.kind).toBe(1);
    expect(plans[0]!.receiver).toBe(REG);
    expect(plans[0]!.gasLimit).toBe("5000000");
    expect(plans[0]!.hex).toBe(expected(SHIPPED, AT, "freeze", 0, [[TSLA, "TSLA", P_T], [AMZN, "AMZN", P_A]]));
  });
  test("reads: ≤ 15 calls, all at the configured block tag", () => {
    const s = demo();
    dispatch(s.ctx, AT);
    expect(s.rh.calls).toBeLessThanOrEqual(15);
    expect(s.rh.calls).toBe(3);
    expect(new Set(s.rh.blocks)).toEqual(new Set(["latest"]));
  });
  test("checkpoint index follows the schedule: mid → 1, late → 2, resume (00:59Z) → 3", () => {
    for (const [name, idx] of [["mid", 1], ["late", 2], ["resume", 3]] as const) {
      const t = C.checkpoints.find((k) => k.name === name)!.t;
      const s = demo();
      const plans = dispatch(s.ctx, t);
      expect(plans[0]!.hex).toBe(expected(SHIPPED, t, name, idx, [[TSLA, "TSLA", P_T], [AMZN, "AMZN", P_A]]));
    }
  });
  test("Q3: shipped params never fetch HIP-3", () => {
    let n = 0;
    const s = demo({ hip3: () => { n++; return []; } });
    dispatch(s.ctx, AT);
    expect(n).toBe(0);
  });
});

describe("signal path (synthetic params, use_signal=true)", () => {
  const cfg = () => demoCfg({ assets: [{ ticker: "TSLA", asset: TSLA, hlCoin: "xyz:TSLA" }] });
  test("HIP-3 r from completed 5m candles: signalUsed, mode 0", () => {
    const close = C.hlCloseAt - 300; // candle [15:55, 16:00) ET closes at HL_close
    const now = AT - 600; // candle [at−10 min, at−5 min) closes at at−5 min; the one opening at `at` is incomplete
    const s = demo({
      params: SYNTH, paramsSha: PARAMS_SHA256, cfg: cfg(),
      hip3: (_coin, start, end) => (start <= close && close < end ? candles([[close, "400.0"]]) : candles([[now, "404.0"], [AT, "999"]])),
    });
    const plans = dispatch(s.ctx, AT);
    const r = 404.0 / 400.0 - 1;
    const b = compute(SYNTH, { P: P_T, ticker: "TSLA", checkpoint: "freeze", mode: "normal", r, signalAgeMin: 5, D: null });
    expect(b.kind).toBe("signal");
    const u: BandUpdate = { asset: TSLA, closureId: BigInt(C.closureId), anchor: P_T, lo: b.lo, hi: b.hi, fallbackLo: b.fallbackLo, mode: 0, checkpoint: 0, signalUsed: true };
    expect(plans[0]!.hex).toBe(encodeBandReport(SEL, BigInt(AT), [u]));
  });
  test("HIP-3 down → F03 no_signal fallback band, mode 1 (Q3/Q4)", () => {
    const s = demo({ params: SYNTH, cfg: cfg(), hip3: () => { throw new Error("hip3 down"); } });
    const plans = dispatch(s.ctx, AT);
    const b = compute(SYNTH, { P: P_T, ticker: "TSLA", checkpoint: "freeze", mode: "normal", r: null, signalAgeMin: null, D: null });
    expect(b.reason).toBe("no_signal");
    const u: BandUpdate = { asset: TSLA, closureId: BigInt(C.closureId), anchor: P_T, lo: b.lo, hi: b.hi, fallbackLo: b.fallbackLo, mode: 1, checkpoint: 0, signalUsed: false };
    expect(plans[0]!.hex).toBe(encodeBandReport(SEL, BigInt(AT), [u]));
    expect(s.logs.has(/hip3/i)).toBe(true);
  });
});

describe("T-F1 fail closed", () => {
  const none = (s: Setup, re: RegExp) => {
    expect(dispatch(s.ctx, AT)).toEqual([]);
    expect(s.logs.has(re)).toBe(true);
  };
  test("on-chain window missing → no report", () => {
    const s = demo();
    s.regImpl.currentWindow = () => [false, { closureId: 0n, freezeStart: 0n, resumeAt: 0n, crossEndsAt: 0n }];
    none(s, /window/i);
  });
  test("on-chain window differs from the bundled schedule → no report", () => {
    const s = demo();
    s.regImpl.currentWindow = () => [true, { ...win(), resumeAt: win().resumeAt + 60n }];
    none(s, /window/i);
  });
  test("RPC down → no report", () => {
    const s = demo();
    s.rh.failAll = true;
    none(s, /rpc down|read failed/i);
  });
  test("params sha mismatch → no report", () => {
    const s = demo({ paramsSha: "00".repeat(32) });
    none(s, /params/i);
  });
  test("schedule does not cover the time → nothing", () => {
    const s = demo();
    expect(dispatch(s.ctx, C.freezeStart - 1)).toEqual([]);
  });
  const omitOne = (mut: (s: Setup) => void, re: RegExp) => {
    const s = demo();
    mut(s);
    const plans = dispatch(s.ctx, AT);
    expect(plans.length).toBe(1);
    expect(plans[0]!.hex).toBe(expected(SHIPPED, AT, "freeze", 0, [[AMZN, "AMZN", P_A]]));
    expect(s.logs.has(re)).toBe(true);
  };
  test("anchor answer ≤ 0 → asset omitted", () => omitOne((s) => { s.feeds[FEED_T].latestRoundData = () => round(0n, C.freezeStart - 1); }, /TSLA.*answer/));
  test("decimals ≠ 8 → asset omitted", () => omitOne((s) => { s.feeds[FEED_T].decimals = () => 18; }, /TSLA.*decimals/));
  test("feed updated inside the freeze → asset omitted", () => omitOne((s) => { s.feeds[FEED_T].latestRoundData = () => round(P_T, C.freezeStart); }, /TSLA.*not frozen/));
  test("P above 2^53 → asset omitted", () => omitOne((s) => { s.feeds[FEED_T].latestRoundData = () => round(1n << 60n, C.freezeStart - 1); }, /TSLA.*2\^53/));
  test("feed read reverts → asset omitted", () => omitOne((s) => { s.feeds[FEED_T].latestRoundData = () => { throw new Error("revert"); }; }, /TSLA.*read failed/));
  test("every asset omitted → no report", () => {
    const s = demo();
    s.feeds[FEED_T].decimals = () => 6;
    s.feeds[FEED_A].decimals = () => 6;
    none(s, /no band/i);
  });
});

describe("T-F2 replay pre-check (band)", () => {
  test("lastScheduledAt(1) ≥ at → skip; < at → send", () => {
    for (const [last, n] of [[AT, 0], [AT + 1, 0], [AT - 1, 1]] as const) {
      const s = demo();
      s.regImpl.lastScheduledAt = () => BigInt(last);
      expect(dispatch(s.ctx, AT).length).toBe(n);
    }
  });
});

describe("shadow (Base reads, no receiver)", () => {
  const dex = JSON.parse(readFileSync(join(import.meta.dir, "fixtures", "dex_slot0.json"), "utf8"));
  const tslaPool = dex.pools.find((p: any) => p.ticker === "TSLA");
  // The committed shadow.json is wired to the 46630 ShadowBandRegistry since the F09 testnet deploy (E9). These tests
  // exercise the no-receiver path (Base reads only), so they use that config with the receiver taken out.
  const committedShadow = JSON.parse(readFileSync(join(import.meta.dir, "..", "config", "shadow.json"), "utf8"));
  const shadowCfg = { ...committedShadow, registry: null, bandReceiver: null };
  function shadow(anchor: bigint, slot0: () => any) {
    const cfg = parseConfig(shadowCfg);
    const base = new FakeChain();
    for (const a of cfg.assets) {
      base.feed(a.feed!, { latestRoundData: () => round(a.ticker === "TSLA" ? anchor : 10_000_000_000n, C.freezeStart - 120), decimals: () => 8 });
      base.pool(a.pool!, { slot0: a.ticker === "TSLA" ? slot0 : () => [79228162514264337593543950336n /* sqrtP = 2^96 → D = 10^10 (100 USD) */, 0, 0, 0, 0, true] });
    }
    const rh = new FakeChain();
    const logs = new Logs();
    const ctx: Ctx = { cfg, params: SHIPPED, paramsSha: PARAMS_SHA256, expectedParamsSha: PARAMS_SHA256, schedule: SCHEDULE, readers: { [BASE]: base, [RH]: rh }, hip3: null, log: logs.log };
    return { cfg, base, rh, logs, ctx };
  }
  test("committed shadow config: 7 assets, keeper off, receiver = the deployed ShadowBandRegistry (F09 E9)", () => {
    const cfg = parseConfig(committedShadow);
    expect(cfg.target).toBe("shadow");
    expect(cfg.assets.length).toBe(7);
    expect(cfg.keeper).toBeNull();
    const dep = JSON.parse(readFileSync(join(import.meta.dir, "..", "..", "..", "deployments", "robinhood-testnet.json"), "utf8"));
    const a = dep.contracts.ShadowBandRegistry.address.toLowerCase();
    expect(String(cfg.bandReceiver).toLowerCase()).toBe(a);
    expect(String(cfg.registry).toLowerCase()).toBe(a);
  });
  test("no-receiver shadow config parses with receiver and registry null", () => {
    const cfg = parseConfig(shadowCfg);
    expect(cfg.bandReceiver).toBeNull();
    expect(cfg.registry).toBeNull();
  });
  test("T-S4: plans a band report with no receiver; execute never calls the writer and logs the hex", () => {
    const sqrt = BigInt(tslaPool.sqrtPriceX96);
    const s = shadow(40_588_400_000n, () => [sqrt, 0, 0, 0, 0, true]);
    const plans = dispatch(s.ctx, AT);
    expect(plans.length).toBe(1);
    expect(plans[0]!.receiver).toBeNull();
    const w = new WriterSpy();
    const out = execute(s.ctx, plans, w);
    expect(w.writes.length).toBe(0);
    expect(out.sent).toBe(0);
    expect(s.logs.has(new RegExp(plans[0]!.hex.slice(0, 66)))).toBe(true);
    expect(s.base.calls).toBeLessThanOrEqual(15);
    expect(s.rh.calls).toBe(0); // no shadow registry yet: nothing on 46630 is read
  });
  test("DEX price only widens: D above hi → hi = ceil(D·1.005)", () => {
    const sqrt = BigInt(tslaPool.sqrtPriceX96);
    const D = BigInt(tslaPool.D);
    const P = 35_000_000_000n; // D (≈411.38) is far above this band's hi
    const s = shadow(P, () => [sqrt, 0, 0, 0, 0, true]);
    const plans = dispatch(s.ctx, AT);
    const b = compute(SHIPPED, { P, ticker: "TSLA", checkpoint: "freeze", mode: "normal", r: null, signalAgeMin: null, D });
    expect(b.dex).toBe("hi");
    expect(plans[0]!.hex.toLowerCase()).toContain(b.hi.toString(16).padStart(64, "0"));
  });
  test("Q9: pool read fails → that asset is omitted", () => {
    const s = shadow(40_588_400_000n, () => { throw new Error("revert"); });
    const plans = dispatch(s.ctx, AT);
    expect(plans.length).toBe(1);
    expect(plans[0]!.hex.toLowerCase()).not.toContain("b2000000000000000000001e800a7f5189430cd0");
    expect(s.logs.has(/TSLA.*pool/)).toBe(true);
  });
});

describe("T-D1 DEX price from slot0", () => {
  const dex = JSON.parse(readFileSync(join(import.meta.dir, "fixtures", "dex_slot0.json"), "utf8"));
  for (const p of dex.pools) {
    test(`${p.ticker}c at Base block ${dex.block}: D = ${p.D}`, () => {
      expect(p.token0IsUsdc).toBe(true);
      expect(sqrtPriceToD(BigInt(p.sqrtPriceX96), p.dec0, p.dec1)).toBe(BigInt(p.D));
    });
  }
  test("zero sqrtPrice is refused", () => expect(() => sqrtPriceToD(0n, 6, 8)).toThrow());
});

describe("HIP-3 candle selection", () => {
  test("last completed 5m candle whose close time ≤ target", () => {
    const cs = candles([[1000 * 300, "1"], [1001 * 300, "2"], [1002 * 300, "3"]]);
    expect(lastCompletedClose(cs, 1002 * 300)).toEqual({ close: 2, closeTime: 1002 * 300 });
    expect(lastCompletedClose(cs, 1002 * 300 - 1)).toEqual({ close: 1, closeTime: 1001 * 300 });
    expect(lastCompletedClose(cs, 1000 * 300)).toBeNull();
  });
});
