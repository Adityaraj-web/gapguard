// Band handler (FROZEN, docs/specs/F07-plan.md §3.3): one kind-1 report with the F03 band of every asset whose
// inputs are complete and valid; an asset with a bad input is omitted (its band goes stale → PAUSED, F04).
import { decodeFunctionResult, encodeFunctionData, zeroAddress, type Address, type Hex } from "viem";
import { AggregatorV3InterfaceAbi, BandRegistryAbi, GapguardOracleAbi } from "../generated/abi";
import { ClPoolSlot0Abi } from "../lib/abi";
import { compute, MAX_SAFE_PRICE, modeFor } from "../lib/bandmath";
import { Budget, multicall, type Sub } from "../lib/chain";
import { selectorOf } from "../lib/chains";
import { sqrtPriceFromSlot0, sqrtPriceToD } from "../lib/dex";
import { signal } from "../lib/hip3";
import { encodeBandReport, KIND_BAND, type BandUpdate } from "../lib/report";
import { checkpointAt, CHECKPOINT_INDEX, type Closure } from "../lib/schedule";
import { readerOf, type Ctx, type Planned } from "./dispatch";

export const fn = (abi: any, functionName: string, args: unknown[] = []): Hex => encodeFunctionData({ abi, functionName, args } as any);
export const dec = (abi: any, functionName: string, data: Hex): any => decodeFunctionResult({ abi, functionName, data } as any);

/** Checks the on-chain window equals the bundled closure, and returns lastScheduledAt(kind) of `receiver`. */
export function checkWindow(ctx: Ctx, c: Closure, receiver: Address, kind: number, budget: Budget): bigint {
  const { cfg } = ctx;
  const reg = cfg.registry!;
  const lastAbi = BandRegistryAbi; // ReportReceiver.lastScheduledAt is the same function on every receiver
  const res = multicall(readerOf(ctx, cfg.writeChain), cfg.multicall3,
    [{ target: reg, data: fn(BandRegistryAbi, "currentWindow") }, { target: receiver, data: fn(lastAbi, "lastScheduledAt", [kind]) }],
    cfg.readBlock, budget);
  if (!res[0]!.ok || !res[1]!.ok) throw new Error("on-chain window or lastScheduledAt read failed");
  assertWindow(res[0]!.data, c);
  return dec(lastAbi, "lastScheduledAt", res[1]!.data) as bigint;
}

/** Decodes BandRegistry.currentWindow() and throws unless it equals the bundled closure (D-015, C-8). */
export function assertWindow(data: Hex, c: Closure): void {
  const [found, w] = dec(BandRegistryAbi, "currentWindow", data);
  const same = found && Number(w.closureId) === c.closureId && Number(w.freezeStart) === c.freezeStart &&
    Number(w.resumeAt) === c.resumeAt && Number(w.crossEndsAt) === c.crossEndsAt;
  if (!same) throw new Error(`on-chain window ${found ? `${w.closureId} ${w.freezeStart} ${w.resumeAt} ${w.crossEndsAt}` : "not found"} ≠ bundled ${c.id}`);
}

export function planBand(ctx: Ctx, at: number, c: Closure): Planned[] {
  const { cfg, params, log } = ctx;
  const k = checkpointAt(c, at);
  if (k === null) {
    log(`band: no checkpoint at ${at}`);
    return [];
  }
  const cp = params.checkpoints[k];
  if (!cp) throw new Error(`params have no checkpoint ${k}`);
  const budget = new Budget();

  if (cfg.registry !== null) {
    const last = checkWindow(ctx, c, cfg.bandReceiver ?? cfg.registry, KIND_BAND, budget);
    if (BigInt(at) <= last) {
      log(`band: lastScheduledAt(1) = ${last} ≥ ${at}: already sent for this time, skipped`);
      return [];
    }
  } else {
    log("band: no registry configured: on-chain window check skipped");
  }

  const rr = readerOf(ctx, cfg.readChain);
  const feeds: (Address | null)[] = cfg.assets.map((a) => a.feed);
  if (cfg.oracle !== null) {
    const res = multicall(rr, cfg.multicall3, cfg.assets.map((a) => ({ target: cfg.oracle!, data: fn(GapguardOracleAbi, "feedOf", [a.asset]) })), cfg.readBlock, budget);
    res.forEach((r, i) => {
      const f = r.ok ? (dec(GapguardOracleAbi, "feedOf", r.data) as Address) : null;
      feeds[i] = f && f !== zeroAddress ? f : null;
    });
  }

  const subs: Sub[] = [];
  const idx: { round: number; decimals: number; pool: number }[] = [];
  cfg.assets.forEach((a, i) => {
    const f = feeds[i];
    const e = { round: -1, decimals: -1, pool: -1 };
    if (f) {
      e.round = subs.push({ target: f, data: fn(AggregatorV3InterfaceAbi, "latestRoundData") }) - 1;
      e.decimals = subs.push({ target: f, data: fn(AggregatorV3InterfaceAbi, "decimals") }) - 1;
    }
    if (a.pool) e.pool = subs.push({ target: a.pool, data: fn(ClPoolSlot0Abi, "slot0") }) - 1;
    idx.push(e);
  });
  const res = subs.length ? multicall(rr, cfg.multicall3, subs, cfg.readBlock, budget) : [];

  const updates: BandUpdate[] = [];
  cfg.assets.forEach((a, i) => {
    const tk = a.ticker;
    const e = idx[i]!;
    const omit = (why: string) => log(`band: ${tk} omitted: ${why}`);
    if (e.round < 0) return omit("feedOf read failed or no feed configured");
    const rRound = res[e.round]!;
    const rDec = res[e.decimals]!;
    if (!rRound.ok || !rDec.ok) return omit("feed read failed");
    const [, answer, , updatedAt] = dec(AggregatorV3InterfaceAbi, "latestRoundData", rRound.data) as [bigint, bigint, bigint, bigint, bigint];
    const decimals = Number(dec(AggregatorV3InterfaceAbi, "decimals", rDec.data));
    if (decimals !== 8) return omit(`decimals ${decimals} ≠ 8`);
    if (answer <= 0n) return omit(`answer ${answer} ≤ 0`);
    if (updatedAt >= BigInt(c.freezeStart)) return omit(`feed updated at ${updatedAt} ≥ freezeStart ${c.freezeStart}: not frozen`);
    if (answer > MAX_SAFE_PRICE) return omit("anchor above 2^53");
    let D: bigint | null = null;
    if (a.pool) {
      const rp = res[e.pool]!;
      if (!rp.ok) return omit("pool slot0 read failed (Q9)");
      try {
        D = sqrtPriceToD(sqrtPriceFromSlot0(rp.data));
      } catch (err) {
        return omit(`pool slot0 invalid: ${(err as Error).message}`);
      }
      if (D > MAX_SAFE_PRICE) return omit("pool price above 2^53");
    }
    let r: number | null = null;
    let age: number | null = null;
    if (cp.use_signal) {
      if (ctx.hip3 && a.hlCoin) {
        try {
          ({ r, ageMin: age } = signal(ctx.hip3, a.hlCoin, c.hlCloseAt, at));
        } catch (err) {
          log(`band: ${tk} hip3 signal unavailable (${(err as Error).message}): F03 no_signal fallback`);
        }
      } else {
        log(`band: ${tk} hip3 not configured: F03 no_signal fallback`);
      }
    }
    const b = compute(params, { P: answer, ticker: tk, checkpoint: k, mode: "normal", r, signalAgeMin: age, D });
    if (b.lo <= 0n || b.lo >= b.hi || b.fallbackLo <= 0n) return omit(`invalid band lo ${b.lo} hi ${b.hi} fallbackLo ${b.fallbackLo}`);
    const mode = modeFor(params, k, b.reason);
    log(`band: ${tk} P ${answer} k ${k} lo ${b.lo} hi ${b.hi} fallbackLo ${b.fallbackLo} ${b.kind}/${b.reason} dex ${b.dex}${D !== null ? ` D ${D}` : ""} mode ${mode}`);
    updates.push({ asset: a.asset, closureId: BigInt(c.closureId), anchor: answer, lo: b.lo, hi: b.hi, fallbackLo: b.fallbackLo, mode, checkpoint: CHECKPOINT_INDEX[k]!, signalUsed: b.kind === "signal" });
  });

  log(`band: reads used ${budget.used}/${budget.limit}`);
  if (updates.length === 0) {
    log("band: no band: every asset omitted");
    return [];
  }
  const hex = encodeBandReport(selectorOf(cfg.writeChain), BigInt(at), updates);
  return [{ kind: KIND_BAND, receiver: cfg.bandReceiver, hex, gasLimit: cfg.gasLimit.band, summary: `${updates.length} band(s), closure ${c.closureId}, checkpoint ${k}` }];
}
