// F10 step 4.2 (A1): the outside bid of the option-A rehearsal, from a run-time key through the site's lib/bid.ts.
// Runs beside `uv run gg demo run --dry-run --scenario 2025-04-04` on the Anvil fork (owner-approved, by hand):
//   npm run rehearse:anvil      (start it first; it waits for the runner)
// It waits until bid1's freeze bid on the TSLA cross of a window scheduled after it started shows WITHDRAWN (runbook
// §7 step 7: Demo.s.sol:42-47 takes bid1's id from the simulation, so an earlier outside bid would break the runner),
// then bids TSLA one tick above the floor, keeps the bid through the mid-checkpoint band, and withdraws it before
// resumeAt. Addresses come from deployments/local-fork.json (the dry run's deployment, gitignored).
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { createPublicClient, getAddress, http, keccak256, slice, toBytes, type Hex } from "viem";
import { generatePrivateKey, privateKeyToAccount } from "viem/accounts";
import { BandRegistryAbi, MockUSDCAbi, OpeningCrossAbi } from "@/generated/abi";
import { Writer, MINT_UNITS } from "@/lib/bid";
import { crossTerms, tickOptions } from "@/lib/crossview";
import { ANVIL, assertAnvil, keyProvider, now, rpc } from "./local";

const DEP = fileURLToPath(new URL("../../../deployments/local-fork.json", import.meta.url));
// py/src/gapguard/demo/runner.py dry_wallets(): keccak("gapguard-f09-dryrun/<role>")[-20:]
const dryWallet = (role: string) => getAddress(slice(keccak256(toBytes(`gapguard-f09-dryrun/${role}`)), 12));
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const WAIT_MS = 45 * 60_000;

describe("option-A rehearsal: outside TSLA bid during the freeze, withdrawn before resumeAt", () => {
  it("bids after bid1's freeze bid is withdrawn, withdraws before resumeAt", { timeout: WAIT_MS + 120_000 }, async () => {
    expect(await assertAnvil()).toBe(46630);
    const pc = createPublicClient({ transport: http(ANVIL) });
    const bid1 = dryWallet("bid1");
    const log = (s: string) => console.log(`[rehearsal ${new Date().toISOString()} chain t=${s}`);

    // wait for a fresh deployment file and a window scheduled after we started
    const startedAt = await now();
    let dep: { contracts: Record<string, { address: Hex }>; stocks: Record<string, Hex> } | null = null;
    let cid = 0n;
    let crossId: Hex = "0x";
    let resumeAt = 0;
    const deadline = Date.now() + WAIT_MS;
    let seen = 0n;
    for (;;) {
      if (Date.now() > deadline) throw new Error("timed out waiting for bid1's withdrawn freeze bid");
      try {
        dep = JSON.parse(readFileSync(DEP, "utf8"));
        const reg = dep!.contracts.BandRegistry.address;
        const cw = (await pc.readContract({ address: reg, abi: BandRegistryAbi, functionName: "currentWindow" })) as readonly [boolean, { closureId: bigint; freezeStart: bigint; resumeAt: bigint }];
        if (cw[0] && Number(cw[1].freezeStart) > startedAt && (await now()) >= Number(cw[1].freezeStart)) {
          const cross = dep!.contracts.OpeningCross.address;
          const tsla = dep!.stocks.TSLA;
          cid = cw[1].closureId;
          resumeAt = Number(cw[1].resumeAt);
          crossId = (await pc.readContract({ address: cross, abi: OpeningCrossAbi, functionName: "crossIdOf", args: [cid, tsla] })) as Hex;
          const n = (await pc.readContract({ address: cross, abi: OpeningCrossAbi, functionName: "nextBidId" })) as bigint;
          for (let i = seen + 1n; i < n; i++) {
            const b = (await pc.readContract({ address: cross, abi: OpeningCrossAbi, functionName: "bidOf", args: [i] })) as { crossId: Hex; bidder: Hex; status: number };
            if (b.crossId === crossId && getAddress(b.bidder) === bid1 && Number(b.status) === 2) {
              log(`${await now()}] bid1's freeze bid #${i} is WITHDRAWN on TSLA cross of window ${cid}`);
              seen = -1n;
              break;
            }
          }
          if (seen === -1n) break;
        }
      } catch {
        /* the dry run has not deployed or scheduled yet */
      }
      await sleep(250);
    }
    const c = dep!.contracts;
    const tsla = dep!.stocks.TSLA;
    const usdc = c.MockUSDC.address;
    const crossAddr = c.OpeningCross.address;

    const acct = privateKeyToAccount(generatePrivateKey()); // run-time key, never stored
    await rpc("anvil_setBalance", [acct.address, "0xDE0B6B3A7640000"]); // local fork only
    const w = new Writer(keyProvider(acct), acct.address, { usdc, cross: crossAddr });
    const dec = Number(await pc.readContract({ address: usdc, abi: MockUSDCAbi, functionName: "decimals" }));
    const cs = (await pc.readContract({ address: crossAddr, abi: OpeningCrossAbi, functionName: "crossOf", args: [tsla, cid] })) as never;
    const terms = crossTerms({ cross: cs, firstBand: null, config: null, tickBps: null, usdcDecimals: dec })!;
    expect(terms.source).toBe("cross");
    const opt = tickOptions(terms, 3)[1]; // floor + 1 tick
    const budget = (await pc.readContract({ address: crossAddr, abi: OpeningCrossAbi, functionName: "minBidBudget" })) as bigint;

    await w.mint(dec);
    expect((await pc.readContract({ address: usdc, abi: MockUSDCAbi, functionName: "balanceOf", args: [acct.address] })) as bigint).toBe(MINT_UNITS * 10n ** BigInt(dec));
    await w.approve(budget);
    const id = (await pc.readContract({ address: crossAddr, abi: OpeningCrossAbi, functionName: "nextBidId" })) as bigint;
    const hBid = await w.bid(tsla, opt.price, budget);
    const b = (await pc.readContract({ address: crossAddr, abi: OpeningCrossAbi, functionName: "bidOf", args: [id] })) as { status: number; tick: number; budget: bigint };
    expect(Number(b.status)).toBe(1);
    expect(Number(b.tick)).toBe(1);
    expect(b.budget).toBe(budget);
    const tb = (await pc.readContract({ address: crossAddr, abi: OpeningCrossAbi, functionName: "tickBudget", args: [crossId, 1n] })) as bigint;
    expect(tb).toBeGreaterThanOrEqual(budget);
    const tBid = await now();
    expect(tBid).toBeLessThan(resumeAt);
    log(`${tBid}] outside bid #${id} TSLA tick 1 price ${opt.price} budget ${budget} tx ${hBid}`);

    // keep it in the book until the mid-checkpoint band lands (or until 5 min of chain time before resumeAt)
    const reg = c.BandRegistry.address;
    for (;;) {
      const band = (await pc.readContract({ address: reg, abi: BandRegistryAbi, functionName: "bandFor", args: [tsla, cid] })) as { checkpoint: number };
      if (Number(band.checkpoint) >= 1 || (await now()) >= resumeAt - 300) break;
      await sleep(250);
    }
    const hW = await w.withdraw(id);
    const tW = await now();
    const bw = (await pc.readContract({ address: crossAddr, abi: OpeningCrossAbi, functionName: "bidOf", args: [id] })) as { status: number };
    expect(Number(bw.status)).toBe(2);
    expect(tW).toBeLessThan(resumeAt);
    log(`${tW}] outside bid #${id} WITHDRAWN tx ${hW}; resumeAt ${resumeAt} (${resumeAt - tW} s later)`);
  });
});
