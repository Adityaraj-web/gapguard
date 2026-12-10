// Dispatch by phase (D-015): the time `at` comes from the trigger (cron: scheduledExecutionTime; HTTP: an explicit
// `at`, Q6), the phase from the bundled schedule; OPEN → nothing, FROZEN → band, RESUMING → keeper.
// Fail closed: any error ends the run with no report (F04's staleness rule then pauses borrowing).
import type { Address, Hex } from "viem";
import type { BandParams } from "../lib/bandmath";
import type { ChainReader } from "../lib/chain";
import type { Config } from "../lib/config";
import type { CandleFetch } from "../lib/hip3";
import { phaseAt, type Closure } from "../lib/schedule";
import { planBand } from "./band";
import { planKeeper } from "./keeper";

export type Writer = { write(receiver: Address, hex: Hex, gasLimit: string): { ok: boolean; detail: string } };

export type Ctx = {
  cfg: Config;
  params: BandParams;
  paramsSha: string; // sha256 of the bundled params text, computed at run time
  expectedParamsSha: string; // generated/params.ts PARAMS_SHA256 (= band_vectors.json params_sha256, test T-Y1)
  schedule: readonly Closure[]; // the bundled schedule (generated/schedule.ts)
  readers: Record<string, ChainReader>;
  hip3: CandleFetch | null;
  log: (s: string) => void;
};

export type Planned = { kind: number; receiver: Address | null; hex: Hex; gasLimit: string; summary: string };

export const LOG_CHUNK = 900; // LogLineLimit is 1 kb

export function scheduleOf(ctx: Ctx): readonly Closure[] {
  return ctx.cfg.schedule === "bundled" ? ctx.schedule : ctx.cfg.schedule;
}

export function readerOf(ctx: Ctx, chain: string): ChainReader {
  const r = ctx.readers[chain];
  if (!r) throw new Error(`no reader for ${chain}`);
  return r;
}

export function dispatch(ctx: Ctx, at: number): Planned[] {
  try {
    if (!Number.isSafeInteger(at) || at <= 0) throw new Error(`bad time ${at}`);
    if (ctx.paramsSha !== ctx.expectedParamsSha) {
      ctx.log(`params sha256 mismatch (${ctx.paramsSha} ≠ ${ctx.expectedParamsSha}): no report`);
      return [];
    }
    const { phase, closure } = phaseAt(scheduleOf(ctx), at);
    ctx.log(`at ${at} target ${ctx.cfg.target} phase ${phase}${closure ? ` closure ${closure.id}` : ""}`);
    if (phase === "OPEN" || closure === null) return [];
    if (phase === "FROZEN") return planBand(ctx, at, closure);
    if (ctx.cfg.keeper === null) {
      ctx.log("RESUMING: keeper not configured for this target: nothing to do");
      return [];
    }
    return planKeeper(ctx, at, closure);
  } catch (e) {
    ctx.log(`fail closed: ${e instanceof Error ? e.message : String(e)}: no report`);
    return [];
  }
}

/** Sends each planned report to its receiver; a report without a receiver is only logged (shadow, Q2). */
export function execute(ctx: Ctx, plans: Planned[], writer: Writer): { sent: number; logged: number } {
  let sent = 0;
  let logged = 0;
  for (const p of plans) {
    ctx.log(`report kind ${p.kind}: ${p.summary}`);
    const body = p.hex;
    const n = Math.ceil(body.length / LOG_CHUNK);
    for (let i = 0; i < n; i++) ctx.log(`report hex [${i + 1}/${n}] ${body.slice(i * LOG_CHUNK, (i + 1) * LOG_CHUNK)}`);
    if (p.receiver === null) {
      ctx.log(`kind ${p.kind}: no receiver configured: not sent`);
      logged++;
      continue;
    }
    const r = writer.write(p.receiver, p.hex, p.gasLimit);
    ctx.log(`kind ${p.kind} → ${p.receiver} gasLimit ${p.gasLimit}: ${r.ok ? "ok" : "FAILED"} ${r.detail}`);
    if (r.ok) sent++;
  }
  return { sent, logged };
}
