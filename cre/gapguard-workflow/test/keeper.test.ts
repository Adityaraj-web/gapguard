// Keeper handler (RESUMING): ENLIST (kind 2) and CLEAR (kind 3). T-K1 gates, candidates, order, batches, write cap;
// T-K2 closureId from the on-chain window (C-8); replay pre-checks; fail closed.
import { describe, expect, test } from "bun:test";
import { getAddress, type Address } from "viem";
import { PARAMS_JSON, PARAMS_SHA256 } from "../generated/params";
import { SCHEDULE } from "../generated/schedule";
import { OpeningCrossAbi } from "../generated/abi";
import type { BandParams } from "../lib/bandmath";
import { parseConfig, type Config } from "../lib/config";
import { encodeClearReport, encodeEnlistReport } from "../lib/report";
import { dispatch, execute, type Ctx } from "../handlers/dispatch";
import { FakeChain, Logs, MC3, WriterSpy, zeroOf } from "./fakes";

const SHIPPED = JSON.parse(PARAMS_JSON) as BandParams;
const SEL = 2032988798112970440n;
const RH = "robinhood-testnet";
const C = SCHEDULE.find((c) => c.id === "2026-12-04_2026-12-07")!;
const CID = BigInt(C.closureId);
const BUF = 600;
const CLEAR_AT = C.crossEndsAt - BUF;
const T_ENLIST = C.resumeAt + 300; // 01:05Z
const T_CLEAR = C.crossEndsAt - 480; // 01:52Z
const A = (n: number) => getAddress("0x" + n.toString(16).padStart(40, "0"));
const TSLA = getAddress("0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E");
const AMZN = getAddress("0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02");
const REG = A(0xe1), ORACLE = A(0xe2), MARKET = A(0xe3), CROSS = A(0xe4), KEEPER = A(0xe5), FEED_T = A(0xf1), FEED_A = A(0xf2);
const E18 = 10n ** 18n;
const crossOut = (OpeningCrossAbi as any).find((f: any) => f.name === "crossOf").outputs[0];

function cfg(over: Record<string, unknown> = {}): Config {
  return parseConfig({
    target: "demo", writeChain: RH, readChain: RH, readBlock: "latest", multicall3: MC3, schedule: "bundled",
    registry: REG, bandReceiver: REG, oracle: ORACLE,
    assets: [{ ticker: "TSLA", asset: TSLA }, { ticker: "AMZN", asset: AMZN }],
    gasLimit: { band: "5000000", enlist: "10000000", clear: "10000000" },
    keeper: { market: MARKET, cross: CROSS, keeper: KEEPER, maxBorrowers: 32, nEnlist: 20 },
    hip3Url: "https://api.hyperliquid.xyz/info", ...over,
  });
}

type U = { hf: bigint; debt: bigint; amt: Partial<Record<Address, bigint>>; lot?: Partial<Record<Address, Address>> };

function world(users: Record<Address, U>, o: { config?: Config } = {}) {
  const rh = new FakeChain();
  const win = { closureId: CID, freezeStart: BigInt(C.freezeStart), resumeAt: BigInt(C.resumeAt), crossEndsAt: BigInt(C.crossEndsAt) };
  const st = {
    window: [true, win] as any,
    last: { 2: 0n, 3: 0n } as Record<number, bigint>,
    updatedAt: { [FEED_T]: BigInt(C.resumeAt + 30), [FEED_A]: BigInt(C.resumeAt + 45) } as Record<string, bigint>,
    firstBand: { [TSLA]: true, [AMZN]: true } as Record<string, boolean>,
    cross: {} as Record<string, any>,
    borrowersFail: false,
    order: Object.keys(users) as Address[],
  };
  rh.registry(REG, {
    currentWindow: () => st.window,
    lastScheduledAt: () => 0n,
    firstBandFor: (asset: Address) => ({ anchor: 1n, lo: 1n, hi: 2n, fallbackLo: 1n, updatedAt: st.firstBand[asset] ? BigInt(C.freezeStart + 300) : 0n, mode: 0, checkpoint: 0, signalUsed: false }),
  });
  rh.keeper(KEEPER, { lastScheduledAt: (k: number) => st.last[k] ?? 0n });
  rh.oracle(ORACLE, { feedOf: (a: Address) => (a === TSLA ? FEED_T : FEED_A) });
  for (const f of [FEED_T, FEED_A]) rh.feed(f, { latestRoundData: () => [9n, 40_000_000_000n, st.updatedAt[f]!, st.updatedAt[f]!, 9n], decimals: () => 8 });
  rh.cross(CROSS, {
    settleBuffer: () => BigInt(BUF),
    crossOf: (asset: Address, id: bigint) => ({ ...zeroOf(crossOut), ...(id === CID ? st.cross[asset] ?? {} : {}) }),
  });
  rh.market(MARKET, {
    borrowers: () => { if (st.borrowersFail) throw new Error("revert"); return st.order; },
    healthFactor: (u: Address) => users[u]!.hf,
    positionOf: (u: Address) => {
      const as = Object.keys(users[u]!.amt) as Address[];
      return { debt: users[u]!.debt, pending: 0n, surplus: 0n, assets: as, amounts: as.map((a) => users[u]!.amt[a]!) };
    },
    lotOf: (u: Address, a: Address) => ({ venue: users[u]!.lot?.[a] ?? "0x0000000000000000000000000000000000000000", closureId: 0n, repay: 0n, seized: 0n, protocolFee: 0n }),
  });
  const logs = new Logs();
  const ctx: Ctx = { cfg: o.config ?? cfg(), params: SHIPPED, paramsSha: PARAMS_SHA256, expectedParamsSha: PARAMS_SHA256, schedule: SCHEDULE, readers: { [RH]: rh }, hip3: null, log: logs.log };
  return { rh, st, logs, ctx };
}

const bad = (n: number, amt: Partial<Record<Address, bigint>> = { [TSLA]: 10n ** 8n }): U => ({ hf: E18 - BigInt(n), debt: 1000n, amt });
const sorted = (xs: Address[]) => [...xs].sort((a, b) => (a.toLowerCase() < b.toLowerCase() ? -1 : 1));

describe("ENLIST (kind 2)", () => {
  const u1 = A(0x30), u2 = A(0x10), u3 = A(0x20);
  test("candidates per asset, ascending by address; one report per (asset, batch); receiver CrossKeeper", () => {
    const w = world({
      [u1]: bad(1, { [TSLA]: 5n, [AMZN]: 7n }),
      [u2]: bad(2),
      [u3]: bad(3, { [AMZN]: 9n }),
    });
    const plans = dispatch(w.ctx, T_ENLIST);
    expect(plans.map((p) => p.kind)).toEqual([2, 2]);
    expect(plans.every((p) => p.receiver === KEEPER && p.gasLimit === "10000000")).toBe(true);
    expect(plans[0]!.hex).toBe(encodeEnlistReport(SEL, BigInt(T_ENLIST), TSLA, [u2, u1]));
    expect(plans[1]!.hex).toBe(encodeEnlistReport(SEL, BigInt(T_ENLIST), AMZN, [u3, u1]));
  });
  test("filters: healthy, no debt, no collateral in the asset, already enlisted", () => {
    const w = world({
      [A(1)]: { hf: E18, debt: 5n, amt: { [TSLA]: 1n } },
      [A(2)]: { hf: E18 - 1n, debt: 0n, amt: { [TSLA]: 1n } },
      [A(3)]: { hf: E18 - 1n, debt: 5n, amt: { [AMZN]: 1n } },
      [A(4)]: { hf: E18 - 1n, debt: 5n, amt: { [TSLA]: 1n }, lot: { [TSLA]: CROSS } },
      [A(5)]: { hf: E18 - 1n, debt: 5n, amt: { [TSLA]: 0n } },
      [A(6)]: bad(1),
    });
    const plans = dispatch(w.ctx, T_ENLIST);
    expect(plans.length).toBe(2);
    expect(plans[0]!.hex).toBe(encodeEnlistReport(SEL, BigInt(T_ENLIST), TSLA, [A(6)]));
    expect(plans[1]!.hex).toBe(encodeEnlistReport(SEL, BigInt(T_ENLIST), AMZN, [A(3)]));
  });
  test("batches of nEnlist (20): 41 users → 20, 20, 1 in address order", () => {
    const us: Record<Address, U> = {};
    for (let i = 41; i >= 1; i--) us[A(0x100 + i)] = bad(i);
    const w = world(us, { config: cfg({ keeper: { market: MARKET, cross: CROSS, keeper: KEEPER, maxBorrowers: 42, nEnlist: 20 }, assets: [{ ticker: "TSLA", asset: TSLA }] }) });
    const plans = dispatch(w.ctx, T_ENLIST);
    const all = sorted(Object.keys(us) as Address[]);
    expect(plans.map((p) => p.hex)).toEqual([0, 20, 40].map((i) => encodeEnlistReport(SEL, BigInt(T_ENLIST), TSLA, all.slice(i, i + 20))));
    expect(w.rh.calls).toBeLessThanOrEqual(15);
  });
  test("write cap: at most 10 reports per run, the rest logged", () => {
    const us: Record<Address, U> = {};
    for (let i = 1; i <= 24; i++) us[A(0x200 + i)] = bad(i, { [TSLA]: 1n, [AMZN]: 1n });
    const w = world(us, { config: cfg({ keeper: { market: MARKET, cross: CROSS, keeper: KEEPER, maxBorrowers: 32, nEnlist: 2 } }) });
    const plans = dispatch(w.ctx, T_ENLIST);
    expect(plans.length).toBe(10);
    expect(w.logs.has(/write cap/)).toBe(true);
  });
  test("maxBorrowers caps the users read (overflow logged)", () => {
    const us: Record<Address, U> = {};
    for (let i = 1; i <= 5; i++) us[A(0x300 + i)] = bad(i);
    const w = world(us, { config: cfg({ keeper: { market: MARKET, cross: CROSS, keeper: KEEPER, maxBorrowers: 3, nEnlist: 20 } }) });
    const plans = dispatch(w.ctx, T_ENLIST);
    expect(plans[0]!.hex).toBe(encodeEnlistReport(SEL, BigInt(T_ENLIST), TSLA, sorted([A(0x301), A(0x302), A(0x303)])));
    expect(w.logs.has(/maxBorrowers/)).toBe(true);
  });
  test("reopen gate: feed updatedAt < resumeAt → no ENLIST for that asset", () => {
    const w = world({ [A(7)]: bad(1, { [TSLA]: 1n, [AMZN]: 1n }) });
    w.st.updatedAt[FEED_T] = BigInt(C.resumeAt - 1);
    const plans = dispatch(w.ctx, T_ENLIST);
    expect(plans.map((p) => p.hex)).toEqual([encodeEnlistReport(SEL, BigInt(T_ENLIST), AMZN, [A(7)])]);
    expect(w.logs.has(/TSLA.*waiting for reopen/)).toBe(true);
  });
  test("no band this closure and cross not opened → no ENLIST (would revert NoBand)", () => {
    const w = world({ [A(7)]: bad(1, { [TSLA]: 1n, [AMZN]: 1n }) });
    w.st.firstBand[TSLA] = false;
    const plans = dispatch(w.ctx, T_ENLIST);
    expect(plans.map((p) => p.hex)).toEqual([encodeEnlistReport(SEL, BigInt(T_ENLIST), AMZN, [A(7)])]);
    expect(w.logs.has(/TSLA.*no band/)).toBe(true);
  });
  test("enlist window [resumeAt, clearAt): at clearAt − 1 yes, at clearAt no", () => {
    const w = world({ [A(7)]: bad(1) });
    expect(dispatch(w.ctx, CLEAR_AT - 1).map((p) => p.kind)).toEqual([2]);
    expect(dispatch(world({ [A(7)]: bad(1) }).ctx, CLEAR_AT).filter((p) => p.kind === 2)).toEqual([]);
  });
  test("an opened cross's own clearAt wins over settleBuffer", () => {
    const w = world({ [A(7)]: bad(1) });
    w.st.cross[TSLA] = { opened: true, clearAt: BigInt(T_ENLIST) };
    expect(dispatch(w.ctx, T_ENLIST).filter((p) => p.kind === 2)).toEqual([]);
  });
  test("replay: lastScheduledAt(2) > at → skip; = at → send", () => {
    const w = world({ [A(7)]: bad(1) });
    w.st.last[2] = BigInt(T_ENLIST + 1);
    expect(dispatch(w.ctx, T_ENLIST)).toEqual([]);
    w.st.last[2] = BigInt(T_ENLIST);
    expect(dispatch(w.ctx, T_ENLIST).length).toBe(1);
  });
  test("borrowers() fails → no report", () => {
    const w = world({ [A(7)]: bad(1) });
    w.st.borrowersFail = true;
    expect(dispatch(w.ctx, T_ENLIST)).toEqual([]);
  });
});

describe("CLEAR (kind 3)", () => {
  test("opened and not cleared → one CLEAR per asset with the window's closureId (T-K2)", () => {
    const w = world({});
    w.st.cross[TSLA] = { opened: true, clearAt: BigInt(CLEAR_AT) };
    w.st.cross[AMZN] = { opened: true, clearAt: BigInt(CLEAR_AT) };
    const plans = dispatch(w.ctx, T_CLEAR);
    expect(plans.map((p) => [p.kind, p.receiver, p.gasLimit])).toEqual([[3, KEEPER, "10000000"], [3, KEEPER, "10000000"]]);
    expect(plans[0]!.hex).toBe(encodeClearReport(SEL, BigInt(T_CLEAR), TSLA, CID));
    expect(plans[1]!.hex).toBe(encodeClearReport(SEL, BigInt(T_CLEAR), AMZN, CID));
  });
  test("cleared with unsettled lots → settle-only CLEAR; cleared and settled → nothing; not opened → nothing", () => {
    const w = world({});
    w.st.cross[TSLA] = { opened: true, clearAt: BigInt(CLEAR_AT), result: { ...zeroOf(crossOut).result, mode: 3 }, unsettledLots: 4n };
    w.st.cross[AMZN] = { opened: true, clearAt: BigInt(CLEAR_AT), result: { ...zeroOf(crossOut).result, mode: 6 }, unsettledLots: 0n };
    expect(dispatch(w.ctx, T_CLEAR).map((p) => p.hex)).toEqual([encodeClearReport(SEL, BigInt(T_CLEAR), TSLA, CID)]);
    const w2 = world({});
    expect(dispatch(w2.ctx, T_CLEAR)).toEqual([]);
  });
  test("before clearAt → no CLEAR", () => {
    const w = world({});
    w.st.cross[TSLA] = { opened: true, clearAt: BigInt(CLEAR_AT) };
    expect(dispatch(w.ctx, CLEAR_AT - 1).filter((p) => p.kind === 3)).toEqual([]);
  });
  test("replay: lastScheduledAt(3) ≥ at → skip (identical bytes would revert ReplayedReport)", () => {
    const w = world({});
    w.st.cross[TSLA] = { opened: true, clearAt: BigInt(CLEAR_AT) };
    w.st.last[3] = BigInt(T_CLEAR);
    expect(dispatch(w.ctx, T_CLEAR)).toEqual([]);
    w.st.last[3] = BigInt(T_CLEAR - 1);
    expect(dispatch(w.ctx, T_CLEAR).length).toBe(1);
  });
  test("T-K2: on-chain window ≠ bundle → nothing of any kind", () => {
    const w = world({ [A(7)]: bad(1) });
    w.st.cross[TSLA] = { opened: true, clearAt: BigInt(CLEAR_AT) };
    w.st.window = [true, { ...w.st.window[1], closureId: CID + 1n }];
    expect(dispatch(w.ctx, T_CLEAR)).toEqual([]);
    expect(dispatch(w.ctx, T_ENLIST)).toEqual([]);
    expect(w.logs.has(/window/)).toBe(true);
  });
});

describe("keeper misc", () => {
  test("RPC down → nothing", () => {
    const w = world({ [A(7)]: bad(1) });
    w.rh.failAll = true;
    expect(dispatch(w.ctx, T_ENLIST)).toEqual([]);
  });
  test("keeper reads use the configured block tag and stay within 15 calls", () => {
    const w = world({ [A(7)]: bad(1) });
    dispatch(w.ctx, T_ENLIST);
    expect(new Set(w.rh.blocks)).toEqual(new Set(["latest"]));
    expect(w.rh.calls).toBeLessThanOrEqual(15);
  });
  test("execute writes each kind-2/3 report to CrossKeeper with its gasLimit", () => {
    const w = world({ [A(7)]: bad(1) });
    const spy = new WriterSpy();
    const out = execute(w.ctx, dispatch(w.ctx, T_ENLIST), spy);
    expect(out.sent).toBe(1);
    expect(spy.writes[0]!.receiver).toBe(KEEPER);
    expect(spy.writes[0]!.gasLimit).toBe("10000000");
  });
  test("config: keeper needs oracle and the same read/write chain", () => {
    expect(() => cfg({ oracle: null })).toThrow();
    expect(() => cfg({ readChain: "ethereum-mainnet-base-1" })).toThrow();
  });
  test("config: maxBorrowers × (2 + assets) ≤ 128 keeps user reads ≤ 7 calls; 32 users × 2 assets fits", () => {
    const k = (n: number) => ({ keeper: { market: MARKET, cross: CROSS, keeper: KEEPER, maxBorrowers: n, nEnlist: 20 } });
    expect(() => cfg(k(33))).toThrow();
    const us: Record<Address, U> = {};
    for (let i = 1; i <= 32; i++) us[A(0x400 + i)] = bad(i, { [TSLA]: 1n, [AMZN]: 1n });
    const w = world(us, { config: cfg(k(32)) });
    expect(dispatch(w.ctx, T_ENLIST).length).toBe(4);
    expect(w.rh.calls).toBeLessThanOrEqual(9);
  });
});
