// F10 step 4.1: the site's own write path (lib/bid.ts Writer) against the F07 local fixture on Anvil.
// Prerequisites, each run by hand with the owner's approval:
//   cre/scripts/local-fixture.sh start && cre/scripts/local-fixture.sh deploy
// The fixture writes cre/gapguard-workflow/config/demo.local.json (its fresh addresses and window 90000001, freeze at
// the top of the hour after next). This test warps into the freeze, delivers one band report as the MockForwarder
// (impersonated), then: mint, approve exactly, bid at the floor tick, tickBudget/bidOf, withdraw; WithdrawClosed after
// resumeAt; BiddingClosed from clearAt; and position.ts against the market's healthFactor/riskHealthFactor.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it, beforeAll } from "vitest";
import { createPublicClient, encodeAbiParameters, encodeFunctionData, http, parseAbiParameters, type Hex } from "viem";
import { generatePrivateKey, privateKeyToAccount } from "viem/accounts";
import { BandRegistryAbi, GapguardMarketAbi, GapguardOracleAbi, MockUSDCAbi, OpeningCrossAbi } from "@/generated/abi";
import { Writer, explainError, MINT_UNITS } from "@/lib/bid";
import { crossTerms, tickOptions } from "@/lib/crossview";
import { borrowCapacity, healthFactor, riskCf, type Coll } from "@/lib/position";
import { ANVIL, assertAnvil, assertLocal, keyProvider, now, resetToFixtureSnapshot, rpc, sendAs, warp } from "./local";

const FIXTURE = fileURLToPath(new URL("../../../cre/gapguard-workflow/config/demo.local.json", import.meta.url));
// MockForwarder on robinhood-testnet (cre/scripts/local-fixture.sh FWD; CRE CLI v1.42.0 supported-chains)
const SNAPSHOT = fileURLToPath(new URL("./.snapshot.json", import.meta.url)); // gitignored
const FWD = "0x0b93082D9b3C7C97fAcd250082899BAcf3af3885" as const;
const SEL = 2032988798112970440n; // robinhood-testnet chain selector (same source as the fixture)

type Fx = {
  registry: Hex; oracle: Hex; assets: { ticker: string; asset: Hex }[];
  keeper: { market: Hex; cross: Hex };
  _local: { usdc: Hex; users: Hex[]; freezeStart: number; resumeAt: number; crossEndsAt: number; closureId: number };
};

describe("guards (before anything is read or sent)", () => {
  it("this test and its helpers never read the environment, an env file or a configured RPC", () => {
    for (const f of ["bid.test.ts", "local.ts", "rehearsal.rehearse.ts"]) {
      const src = readFileSync(fileURLToPath(new URL(`./${f}`, import.meta.url)), "utf8");
      const code = src.replace(/^\s*\/\/.*$/gm, "");
      // built from pieces so this list does not match itself
      for (const bad of ["process" + ".env", "dot" + "env", "RH_TESTNET" + "_RPC_URL", "BASE" + "_RPC_URL", "PUBLIC" + "_RPC", "import" + ".meta.env"])
        expect(code.includes(bad), `${f} contains ${bad}`).toBe(false);
    }
  });
  it("only http://127.0.0.1:8545 is accepted", () => {
    expect(ANVIL).toBe("http://127.0.0.1:8545");
    expect(() => assertLocal("https://rpc.testnet.chain.robinhood.com")).toThrow(/refusing/);
    expect(() => assertLocal("http://localhost:8545")).toThrow(/refusing/);
    expect(() => assertLocal("http://127.0.0.1:8546")).toThrow(/refusing/);
    const acct = privateKeyToAccount(generatePrivateKey());
    expect(() => keyProvider(acct, "https://rpc.testnet.chain.robinhood.com")).toThrow(/refusing/);
  });
});

describe("bid integration on the local fixture (Anvil)", () => {
  let fx: Fx;
  const pc = createPublicClient({ transport: http(ANVIL) });
  const acct = privateKeyToAccount(generatePrivateKey()); // run-time key, never stored
  const provider = keyProvider(acct);
  let w: Writer;
  let TSLA: Hex;
  let dec: number;

  const usdcBal = () => pc.readContract({ address: fx._local.usdc, abi: MockUSDCAbi, functionName: "balanceOf", args: [acct.address] }) as Promise<bigint>;
  const allowance = () => pc.readContract({ address: fx._local.usdc, abi: MockUSDCAbi, functionName: "allowance", args: [acct.address, fx.keeper.cross] }) as Promise<bigint>;
  const cross = (fn: string, args: unknown[] = []) => pc.readContract({ address: fx.keeper.cross, abi: OpeningCrossAbi, functionName: fn, args } as never) as Promise<any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const market = (fn: string, args: unknown[] = []) => pc.readContract({ address: fx.keeper.market, abi: GapguardMarketAbi, functionName: fn, args } as never) as Promise<any>; // eslint-disable-line @typescript-eslint/no-explicit-any
  const refusal = async (p: Promise<unknown>) => {
    try {
      await p;
    } catch (e) {
      return explainError(e);
    }
    throw new Error("expected the write to fail");
  };

  beforeAll(async () => {
    expect(await assertAnvil()).toBe(46630); // the fork of 46630
    fx = JSON.parse(readFileSync(FIXTURE, "utf8")) as Fx;
    const how = await resetToFixtureSnapshot(SNAPSHOT, fx.registry);
    console.log(`[bid test] fork state: ${how === "reverted" ? "reverted to the post-deploy snapshot" : "fresh fixture, snapshot taken"}`);
    expect(await now()).toBeLessThan(fx._local.freezeStart);
    TSLA = fx.assets.find((a) => a.ticker === "TSLA")!.asset;
    dec = Number(await pc.readContract({ address: fx._local.usdc, abi: MockUSDCAbi, functionName: "decimals" }));
    await rpc("anvil_setBalance", [acct.address, "0xDE0B6B3A7640000"]); // 1 test ETH on the local fork only
    w = new Writer(provider, acct.address, { usdc: fx._local.usdc, cross: fx.keeper.cross });
  });

  it("position.ts equals the market's healthFactor and riskHealthFactor for every fixture borrower (before the freeze)", async () => {
    await checkPositions();
  });

  it("before the window's first band: bid refuses with NoBand (and before the freeze, NoWindow)", async () => {
    expect(await now()).toBeLessThan(fx._local.freezeStart);
    await w.mint(dec);
    expect(await usdcBal()).toBe(MINT_UNITS * 10n ** BigInt(dec));
    const msg = await refusal(w.bid(TSLA, 1n, 10n ** BigInt(dec + 1)));
    expect(msg).toMatch(/\((NoWindow|NoBand)\)$/);
    await warp(fx._local.freezeStart + 30);
    expect(await refusal(w.bid(TSLA, 1n, 10n ** BigInt(dec + 1)))).toMatch(/\(NoBand\)$/);
  });

  it("one band report delivered as the forwarder (checkpoint freeze, NORMAL)", async () => {
    const cid = BigInt(fx._local.closureId);
    const t = await now();
    const updates = await Promise.all(
      fx.assets.map(async (a) => {
        const q = (await pc.readContract({ address: fx.oracle, abi: GapguardOracleAbi, functionName: "quote", args: [a.asset] })) as { price: bigint };
        const anchor = q.price;
        return { asset: a.asset, closureId: cid, anchor, lo: (anchor * 95n) / 100n, hi: (anchor * 105n) / 100n, fallbackLo: (anchor * 90n) / 100n, mode: 0, checkpoint: 0, signalUsed: false };
      }),
    );
    const payload = encodeAbiParameters(
      parseAbiParameters("(address asset,uint64 closureId,uint256 anchor,uint256 lo,uint256 hi,uint256 fallbackLo,uint8 mode,uint8 checkpoint,bool signalUsed)[]"),
      [updates],
    );
    const report = encodeAbiParameters(parseAbiParameters("uint8,uint64,uint64,bytes"), [1, SEL, BigInt(t), payload]);
    await sendAs(FWD, fx.registry, encodeFunctionData({ abi: BandRegistryAbi, functionName: "onReport", args: [`0x${"00".repeat(64)}`, report] }));
    const fb = (await pc.readContract({ address: fx.registry, abi: BandRegistryAbi, functionName: "firstBandFor", args: [TSLA, cid] })) as { updatedAt: bigint; lo: bigint };
    expect(fb.updatedAt).toBeGreaterThan(0n);
    expect(fb.lo).toBe(updates.find((u) => u.asset === TSLA)!.lo);
  });

  let bidId: bigint;
  let crossId: Hex;
  let budget: bigint;
  let floor: bigint;

  it("approve exactly, bid at the floor tick the site offers; the cross opens at the site's floor; tickBudget and bidOf", async () => {
    const cid = BigInt(fx._local.closureId);
    const firstBand = await pc.readContract({ address: fx.registry, abi: BandRegistryAbi, functionName: "firstBandFor", args: [TSLA, cid] });
    const config = await market("collateralConfig", [TSLA]);
    const tickBps = (await cross("tickBps")) as bigint;
    const terms = crossTerms({ cross: null, firstBand: firstBand as never, config, tickBps, usdcDecimals: dec })!;
    expect(terms.source).toBe("first band");
    const opts = tickOptions(terms, 3);
    floor = opts[0].price;
    expect(opts[0].tick).toBe(0);
    budget = (await cross("minBidBudget")) as bigint;

    const before = await usdcBal();
    await w.approve(budget);
    expect(await allowance()).toBe(budget); // exactly the budget, never unlimited
    const next = (await cross("nextBidId")) as bigint;
    await w.bid(TSLA, floor, budget);
    bidId = next;

    const c = await cross("crossOf", [TSLA, cid]);
    expect(c.opened).toBe(true);
    expect(c.floor).toBe(terms.floor); // the site's first-band floor = what OpeningCross._open fixed
    expect(c.tickSize).toBe(terms.tickSize);
    crossId = (await cross("crossIdOf", [cid, TSLA])) as Hex;
    expect(await cross("tickBudget", [crossId, 0n])).toBe(budget);
    expect(await cross("tickBidCount", [crossId, 0n])).toBe(1n);
    const b = await cross("bidOf", [bidId]);
    expect(b.bidder.toLowerCase()).toBe(acct.address.toLowerCase());
    expect(Number(b.status)).toBe(1); // ACTIVE
    expect(Number(b.tick)).toBe(0);
    expect(b.budget).toBe(budget);
    expect(b.crossId).toBe(crossId);
    expect(await allowance()).toBe(0n);
    expect(await usdcBal()).toBe(before - budget);
  });

  it("withdraw while frozen: status WITHDRAWN, budget refunded, the tick empties", async () => {
    const before = await usdcBal();
    await w.withdraw(bidId);
    expect(Number((await cross("bidOf", [bidId])).status)).toBe(2); // WITHDRAWN
    expect(await usdcBal()).toBe(before + budget);
    expect(await cross("tickBudget", [crossId, 0n])).toBe(0n);
    expect(await cross("tickBidCount", [crossId, 0n])).toBe(0n);
    expect(await refusal(w.withdraw(bidId))).toMatch(/\(BadBidStatus\)$/);
  });

  it("WithdrawClosed after resumeAt", async () => {
    await w.approve(budget);
    const id = (await cross("nextBidId")) as bigint;
    await w.bid(TSLA, floor, budget);
    await warp(fx._local.resumeAt + 1);
    expect(await refusal(w.withdraw(id))).toMatch(/^Withdrawals closed at resumeAt.*\(WithdrawClosed\)$/);
  });

  it("BiddingClosed from clearAt", async () => {
    const c = await cross("crossOf", [TSLA, BigInt(fx._local.closureId)]);
    await w.approve(budget);
    await warp(Number(c.clearAt));
    expect(await refusal(w.bid(TSLA, floor, budget))).toMatch(/^Bidding is closed.*\(BiddingClosed\)$/);
  });

  it("position.ts still equals the market after the band (risk level from the oracle)", async () => {
    await checkPositions();
  });

  it("wrong-chain and project-wallet refusals still hold on the fork (nothing sent)", async () => {
    const sentBefore = provider.sent.length;
    const { WALLETS } = await import("@/generated/deployment");
    const deployer = new Writer(provider, WALLETS.deployer as Hex, { usdc: fx._local.usdc, cross: fx.keeper.cross });
    expect(await refusal(deployer.mint(dec))).toMatch(/deployer/);
    expect(provider.sent.length).toBe(sentBefore);
  });

  async function checkPositions() {
    const mult = Number(await market("stressCfMultiplierBps"));
    for (const u of fx._local.users) {
      const p = await market("positionOf", [u]);
      const colls: Coll[] = [];
      const liq: Coll[] = [];
      for (let i = 0; i < p.assets.length; i++) {
        if (p.amounts[i] === 0n) continue;
        const cfg = await market("collateralConfig", [p.assets[i]]);
        const q = (await pc.readContract({ address: fx.oracle, abi: GapguardOracleAbi, functionName: "quote", args: [p.assets[i]] })) as {
          borrowPrice: bigint; liquidationPrice: bigint; riskLevel: number;
        };
        colls.push({ amount: p.amounts[i], price: q.borrowPrice, decimals: Number(cfg.decimals), cf: riskCf(Number(cfg.collateralFactor), Number(q.riskLevel), mult) });
        liq.push({ amount: p.amounts[i], price: q.liquidationPrice, decimals: Number(cfg.decimals), cf: Number(cfg.collateralFactor) });
      }
      expect(healthFactor(colls, p.debt + p.pending)).toBe(await market("riskHealthFactor", [u]));
      expect(healthFactor(liq, p.debt)).toBe(await market("healthFactor", [u]));
      expect(borrowCapacity(colls, p.debt, p.pending)).toBeGreaterThanOrEqual(0n);
    }
  }
});
