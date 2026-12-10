// Gapguard CRE workflow (F07, docs/specs/F07-plan.md). One workflow, three triggers:
//   0: cron "0 5 * * * *"  (band; enlist after the reopen)      1: cron "0 52 * * * *" (CLEAR slot, Q5)
//   2: HTTP {"at": <unix s>} (manual run, Q6) or {"mode": "selftest"} (F03 vectors inside WASM, T-B4)
// Time comes only from the trigger (cron scheduledExecutionTime or the HTTP `at`), never from a clock.
// SDK APIs: @chainlink/cre-sdk 1.25.0 dist/sdk/cre/index.d.ts (EVMClient, HTTPClient), utils/capabilities/blockchain/
// evm/evm-helpers.d.ts (encodeCallMsg, LATEST_BLOCK_NUMBER, LAST_FINALIZED_BLOCK_NUMBER, prepareReportRequest).
import {
  bytesToBase64, bytesToHex, consensusIdenticalAggregation, CronCapability, EVMClient, encodeCallMsg, handler,
  HTTPCapability, HTTPClient, LAST_FINALIZED_BLOCK_NUMBER, LATEST_BLOCK_NUMBER, ok, prepareReportRequest, Runner, text,
  type CronPayload, type HTTPPayload, type HTTPSendRequester, type Runtime,
} from "@chainlink/cre-sdk";
import { sha256, stringToBytes, zeroAddress, type Address, type Hex } from "viem";
import { PARAMS_JSON, PARAMS_SHA256 } from "./generated/params";
import { SCHEDULE } from "./generated/schedule";
import type { BandParams } from "./lib/bandmath";
import type { ChainReader } from "./lib/chain";
import { CHAIN_SELECTORS, selectorOf } from "./lib/chains";
import { parseConfig, type Config } from "./lib/config";
import { candleRequestBody, type Candle, type CandleFetch } from "./lib/hip3";
import { dispatch, execute, type Ctx, type Writer } from "./handlers/dispatch";
import { runSelftest } from "./handlers/selftest";

type RawConfig = Record<string, unknown>;

function chainsOf(cfg: Config): string[] {
  return [...new Set([cfg.writeChain, cfg.readChain])];
}

function evmReader(runtime: Runtime<RawConfig>, chain: string): ChainReader {
  const evm = new EVMClient(selectorOf(chain));
  return {
    call(to: Address, data: Hex, block) {
      const r = evm
        .callContract(runtime, {
          call: encodeCallMsg({ from: zeroAddress, to, data }),
          blockNumber: block === "latest" ? LATEST_BLOCK_NUMBER : LAST_FINALIZED_BLOCK_NUMBER,
        })
        .result();
      return bytesToHex(r.data);
    },
  };
}

function hip3Fetch(runtime: Runtime<RawConfig>, url: string): CandleFetch {
  const http = new HTTPClient();
  const get = (s: HTTPSendRequester, args: { url: string; body: string }): string => {
    const r = s
      .sendRequest({ url: args.url, method: "POST", headers: { "Content-Type": "application/json" }, body: bytesToBase64(new TextEncoder().encode(args.body)) })
      .result();
    if (!ok(r)) throw new Error(`hip3 HTTP ${r.statusCode}`);
    const rows = JSON.parse(text(r)) as { t: number; c: string }[];
    // only the fields the workflow uses, so every node reports identical bytes for completed candles
    return JSON.stringify(rows.map((x) => [x.t, x.c]));
  };
  return (coin, startSec, endSec): Candle[] => {
    const s = http.sendRequest(runtime, get, consensusIdenticalAggregation<string>())({ url, body: candleRequestBody(coin, startSec, endSec) }).result();
    return (JSON.parse(s) as [number, string][]).map(([t, c]) => ({ t, c }));
  };
}

function evmWriter(runtime: Runtime<RawConfig>, chain: string): Writer {
  const evm = new EVMClient(selectorOf(chain));
  return {
    write(receiver, hex, gasLimit) {
      const report = runtime.report(prepareReportRequest(hex)).result();
      const w = evm.writeReport(runtime, { receiver, report, gasConfig: { gasLimit } }).result();
      const tx = w.txHash ? bytesToHex(w.txHash) : "none";
      return { ok: w.txStatus === 2, detail: `txStatus ${w.txStatus} receiverStatus ${w.receiverContractExecutionStatus ?? "-"} tx ${tx}${w.errorMessage ? ` error ${w.errorMessage}` : ""}` };
    },
  };
}

function run(runtime: Runtime<RawConfig>, at: number): string {
  const log = (s: string) => runtime.log(s);
  const cfg = parseConfig(runtime.config);
  for (const ch of chainsOf(cfg)) {
    const sdk = (EVMClient as unknown as { SUPPORTED_CHAIN_SELECTORS: Record<string, bigint> }).SUPPORTED_CHAIN_SELECTORS[ch];
    if (sdk !== CHAIN_SELECTORS[ch]) throw new Error(`chain selector of ${ch} differs from the SDK's`);
  }
  const ctx: Ctx = {
    cfg,
    params: JSON.parse(PARAMS_JSON) as BandParams,
    paramsSha: sha256(stringToBytes(PARAMS_JSON)).slice(2),
    expectedParamsSha: PARAMS_SHA256,
    schedule: SCHEDULE,
    readers: Object.fromEntries(chainsOf(cfg).map((ch) => [ch, evmReader(runtime, ch)])),
    hip3: hip3Fetch(runtime, cfg.hip3Url),
    log,
  };
  log(`gapguard ${cfg.target}: params ${PARAMS_SHA256.slice(0, 12)}… schedule ${SCHEDULE.length} closures`);
  const plans = dispatch(ctx, at);
  const out = execute(ctx, plans, evmWriter(runtime, cfg.writeChain));
  return `at ${at}: ${plans.length} report(s), sent ${out.sent}, logged ${out.logged}`;
}

const onCron = (runtime: Runtime<RawConfig>, payload: CronPayload): string => {
  const t = payload.scheduledExecutionTime;
  if (!t) throw new Error("cron payload without scheduledExecutionTime");
  return run(runtime, Number(t.seconds));
};

const onHttp = (runtime: Runtime<RawConfig>, payload: HTTPPayload): string => {
  const req = JSON.parse(new TextDecoder().decode(payload.input)) as { at?: unknown; mode?: unknown };
  if (req.mode === "selftest") return runSelftest((s) => runtime.log(s));
  if (typeof req.at !== "number" || !Number.isSafeInteger(req.at) || req.at <= 0) throw new Error('HTTP payload must be {"at": <unix seconds>} or {"mode": "selftest"}');
  return run(runtime, req.at);
};

export const initWorkflow = (config: RawConfig) => {
  parseConfig(config); // an invalid config stops the workflow before any trigger runs
  const cron = new CronCapability();
  return [
    handler(cron.trigger({ schedule: "0 5 * * * *" }), onCron),
    handler(cron.trigger({ schedule: "0 52 * * * *" }), onCron),
    handler(new HTTPCapability().trigger({}), onHttp),
  ];
};

export async function main() {
  const runner = await Runner.newRunner<RawConfig>();
  await runner.run(initWorkflow);
}
