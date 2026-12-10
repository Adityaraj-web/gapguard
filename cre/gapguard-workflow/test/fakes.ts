// Test doubles: an in-memory EVM (eth_call only, Multicall3 aggregate3 included) built from the same ABIs the
// workflow uses, a HIP-3 candle source, a writer spy and a log sink. No network.
import { decodeFunctionData, encodeFunctionResult, type Abi, type Address, type Hex } from "viem";
import { Multicall3Abi, ClPoolSlot0Abi } from "../lib/abi";
import { BandRegistryAbi, GapguardOracleAbi, AggregatorV3InterfaceAbi, GapguardMarketAbi, OpeningCrossAbi, CrossKeeperAbi } from "../generated/abi";
import type { ChainReader, BlockTag } from "../lib/chain";
import type { Candle } from "../lib/hip3";
import type { Writer } from "../handlers/dispatch";

export const MC3 = "0xcA11bde05977b3631167028862bE2a173976CA11" as Address;

type Impl = Record<string, (...args: any[]) => any>;

export class FakeChain implements ChainReader {
  private contracts = new Map<string, { abi: Abi; impl: Impl }>();
  calls = 0;
  blocks: BlockTag[] = [];
  failAll = false;

  constructor() {
    this.contracts.set(MC3.toLowerCase(), { abi: Multicall3Abi as Abi, impl: {} });
  }

  add(addr: Address, abi: Abi, impl: Impl) {
    this.contracts.set(addr.toLowerCase(), { abi, impl });
    return this;
  }

  registry(addr: Address, impl: Impl) { return this.add(addr, BandRegistryAbi as Abi, impl); }
  oracle(addr: Address, impl: Impl) { return this.add(addr, GapguardOracleAbi as Abi, impl); }
  feed(addr: Address, impl: Impl) { return this.add(addr, AggregatorV3InterfaceAbi as Abi, impl); }
  pool(addr: Address, impl: Impl) { return this.add(addr, ClPoolSlot0Abi as Abi, impl); }
  market(addr: Address, impl: Impl) { return this.add(addr, GapguardMarketAbi as Abi, impl); }
  cross(addr: Address, impl: Impl) { return this.add(addr, OpeningCrossAbi as Abi, impl); }
  keeper(addr: Address, impl: Impl) { return this.add(addr, CrossKeeperAbi as Abi, impl); }

  private exec(to: Address, data: Hex): Hex {
    const c = this.contracts.get(to.toLowerCase());
    if (!c) throw new Error(`no contract at ${to}`);
    const { functionName, args } = decodeFunctionData({ abi: c.abi, data });
    const f = c.impl[functionName];
    if (!f) throw new Error(`${to}.${functionName} not implemented`);
    const out = f(...(args ?? []));
    return encodeFunctionResult({ abi: c.abi, functionName, result: out } as any);
  }

  call(to: Address, data: Hex, block: BlockTag): Hex {
    this.calls++;
    this.blocks.push(block);
    if (this.failAll) throw new Error("rpc down");
    if (to.toLowerCase() === MC3.toLowerCase()) {
      const { args } = decodeFunctionData({ abi: Multicall3Abi, data });
      const res = (args![0] as readonly { target: Address; allowFailure: boolean; callData: Hex }[]).map((s) => {
        try {
          return { success: true, returnData: this.exec(s.target, s.callData) };
        } catch {
          if (!s.allowFailure) throw new Error("multicall subcall failed");
          return { success: false, returnData: "0x" as Hex };
        }
      });
      return encodeFunctionResult({ abi: Multicall3Abi, functionName: "aggregate3", result: res });
    }
    return this.exec(to, data);
  }
}

export class WriterSpy implements Writer {
  writes: { receiver: Address; hex: Hex; gasLimit: string }[] = [];
  write(receiver: Address, hex: Hex, gasLimit: string) {
    this.writes.push({ receiver, hex, gasLimit });
    return { ok: true, detail: "spy" };
  }
}

export class Logs {
  lines: string[] = [];
  log = (s: string) => {
    this.lines.push(s);
  };
  has(re: RegExp) {
    return this.lines.some((l) => re.test(l));
  }
}

/** 5-minute candles with close c at open times t (ms). */
export function candles(points: [number, string][]): Candle[] {
  return points.map(([tSec, c]) => ({ t: tSec * 1000, c }));
}

/** A zero value for an ABI output parameter (tuples as objects), so fakes only set the fields a test cares about. */
export function zeroOf(p: any): any {
  if (p.type.endsWith("]")) return [];
  if (p.type === "tuple") return Object.fromEntries(p.components.map((c: any) => [c.name, zeroOf(c)]));
  if (p.type === "bool") return false;
  if (p.type === "address") return "0x0000000000000000000000000000000000000000";
  if (p.type.startsWith("uint") || p.type.startsWith("int")) return 0n;
  if (p.type.startsWith("bytes")) return "0x";
  return "";
}
