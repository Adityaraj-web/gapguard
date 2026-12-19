// claimedEvents: the actual Claimed records for a cross's claimed bids, read as logs from the block at clearAt to
// the pinned head (fake client; no network).
import { describe, expect, it } from "vitest";
import type { PublicClient } from "viem";
import { claimedEvents, CLAIMED_EVENT } from "@/lib/chain";

const CROSS = "0xDD4aae0ad3B885DcfCf71CC133948B94Bb868120" as const;
function fake(logs: unknown[], seen: { args?: unknown; from?: bigint; to?: bigint }) {
  return {
    getBlock: async ({ blockNumber }: { blockNumber: bigint }) => ({ timestamp: 1_000_000n + blockNumber / 4n }), // 4 blocks/s
    getLogs: async (q: { args: unknown; fromBlock: bigint; toBlock: bigint; event: unknown; address: string }) => {
      expect(q.event).toBe(CLAIMED_EVENT);
      expect(q.address).toBe(CROSS);
      Object.assign(seen, { args: q.args, from: q.fromBlock, to: q.toBlock });
      return logs;
    },
  } as unknown as PublicClient;
}

describe("claimedEvents", () => {
  it("no claimed bids: no read at all", async () => {
    const c = { getLogs: () => { throw new Error("must not read"); } } as unknown as PublicClient;
    expect((await claimedEvents(CROSS, [], 1_000_100, { block: 1000n, blockTime: 1_000_250 }, c)).size).toBe(0);
  });
  it("maps each Claimed log to its bid id, with amounts, tx and block; range from clearAt to the pinned head", async () => {
    const seen: { args?: unknown; from?: bigint; to?: bigint } = {};
    const logs = [
      { args: { bidId: 9n, bidder: "0xD78c", collateral: 1064961610233482096n, spent: 348587797n, refund: 104799n }, transactionHash: "0xdc9a", blockNumber: 166434503n },
    ];
    const m = await claimedEvents(CROSS, [9n, 10n], 1_000_200, { block: 1000n, blockTime: 1_000_250 }, fake(logs, seen));
    expect(seen.args).toEqual({ bidId: [9n, 10n] });
    expect(seen.to).toBe(1000n);
    expect(seen.from! <= 800n).toBe(true); // at or before clearAt (block 800 at 4 blocks/s)
    expect(m.get(9n)).toEqual({ collateral: 1064961610233482096n, spent: 348587797n, refund: 104799n, txHash: "0xdc9a", blockNumber: 166434503n });
    expect(m.has(10n)).toBe(false); // not found → the page says so (bidOutcome), never zeros
  });
});
