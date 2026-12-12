// Hand-written ABIs for contracts that are not in contracts/out (sources cited). The rest come from
// generated/abi.ts (scripts/sync.ts, contracts/out).
import { parseAbi } from "viem";

/** Multicall3 0xcA11bde05977b3631167028862bE2a173976CA11 (github.com/mds1/multicall3): code verified on Base
 *  (research/spike/config/addresses.json) and on 46630 (py/scripts/diag_rh_cre_reads.py, G8, 3,808 bytes). */
export const MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11";
export const Multicall3Abi = parseAbi([
  "struct Call3 { address target; bool allowFailure; bytes callData; }",
  "struct Result { bool success; bytes returnData; }",
  "function aggregate3(Call3[] calls) payable returns (Result[] returnData)",
]);

/** Aero (Slipstream) CL pool slot0 (ICLPoolState): six fields, no feeProtocol. The workflow decodes only the first
 *  word (sqrtPriceX96), as F02's gapguard.data.dex.slot0_raw does. */
export const ClPoolSlot0Abi = parseAbi([
  "function slot0() view returns (uint160 sqrtPriceX96, int24 tick, uint16 observationIndex, uint16 observationCardinality, uint16 observationCardinalityNext, bool unlocked)",
]);
