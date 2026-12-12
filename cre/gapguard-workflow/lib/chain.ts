// Chain reads: one eth_call per capability call, batched through Multicall3 aggregate3, with the CRE read budget
// (ChainRead.CallLimit 15 and PayloadSizeLimit 5 kb per `cre workflow limits export`, CLI v1.42.0) enforced here.
import { decodeFunctionResult, encodeFunctionData, type Address, type Hex } from "viem";
import { Multicall3Abi } from "./abi";

export type BlockTag = "latest" | "finalized";

export interface ChainReader {
  /** One eth_call; throws on any transport or execution error. */
  call(to: Address, data: Hex, block: BlockTag): Hex;
}

export const READ_LIMIT = 15;
export const MAX_CALLDATA_BYTES = 4_800; // under the 5 kb request payload limit

export class Budget {
  used = 0;
  constructor(readonly limit = READ_LIMIT) {}
  spend() {
    this.used++;
    if (this.used > this.limit) throw new Error(`read budget exceeded (${this.limit} calls per run)`);
  }
}

export type Sub = { target: Address; data: Hex };
export type SubResult = { ok: true; data: Hex } | { ok: false; data: null };

const sizeOf = (h: Hex) => (h.length - 2) / 2;

/** Runs `subs` through aggregate3 (allowFailure true) in as few calls as fit the payload limit, in order. */
export function multicall(reader: ChainReader, mc3: Address, subs: Sub[], block: BlockTag, budget: Budget): SubResult[] {
  const out: SubResult[] = [];
  let i = 0;
  while (i < subs.length) {
    let j = i + 1;
    let data = encode(subs.slice(i, j));
    while (j < subs.length) {
      const next = encode(subs.slice(i, j + 1));
      if (sizeOf(next) > MAX_CALLDATA_BYTES) break;
      data = next;
      j++;
    }
    if (sizeOf(data) > MAX_CALLDATA_BYTES) throw new Error("single sub-call exceeds the read payload limit");
    budget.spend();
    const ret = reader.call(mc3, data, block);
    const res = decodeFunctionResult({ abi: Multicall3Abi, functionName: "aggregate3", data: ret });
    if (res.length !== j - i) throw new Error("multicall result count mismatch");
    for (const r of res) out.push(r.success ? { ok: true, data: r.returnData } : { ok: false, data: null });
    i = j;
  }
  return out;
}

function encode(subs: Sub[]): Hex {
  return encodeFunctionData({
    abi: Multicall3Abi,
    functionName: "aggregate3",
    args: [subs.map((s) => ({ target: s.target, allowFailure: true, callData: s.data }))],
  });
}
