// The site's only write path (D-017, owner answers Q3–Q4, A10): bid, plus the supporting writes approve (exact
// amount), withdraw and mint (100 test tokens per click). Every write first refuses (WriteRefused) when
//   - the account is one of the 12 project addresses in deployments/wallets.robinhood-testnet.json (A10), or
//   - the wallet's chain, read live with eth_chainId right before the send, is not 46630.
// viem's own chain assertion (chain: robinhoodTestnet) runs as well.
import { createWalletClient, custom, maxUint256, type Hash } from "viem";
import { robinhoodTestnet, CHAIN_ID } from "@/config/chain";
import { DEPLOYMENT, WALLETS } from "@/generated/deployment";
import { MockUSDCAbi, OpeningCrossAbi } from "@/generated/abi";
import { liveChainId, type Eip1193 } from "./wallet";

export class WriteRefused extends Error {}

export const MINT_UNITS = 100n; // whole tokens per click
const USDC = DEPLOYMENT.contracts.MockUSDC.address as `0x${string}`;
const CROSS = DEPLOYMENT.contracts.OpeningCross.address as `0x${string}`;

const ROLE_BY_ADDR = new Map(Object.entries(WALLETS).map(([role, a]) => [a.toLowerCase(), role]));

/** The project role of an address (A10), or null. */
export const projectRole = (a: string): string | null => ROLE_BY_ADDR.get(a.toLowerCase()) ?? null;

/** Where the writes go. The site always uses the testnet deployment (the default); only the opt-in Anvil tests pass
 *  the addresses of a local deployment (the fixture's or the F09 dry run's), on a fork that also reports chain 46630. */
export interface Targets {
  usdc: `0x${string}`;
  cross: `0x${string}`;
}
export const TESTNET_TARGETS: Targets = { usdc: USDC, cross: CROSS };

export class Writer {
  constructor(
    private readonly provider: Eip1193,
    private readonly account: `0x${string}`,
    private readonly to: Targets = TESTNET_TARGETS,
  ) {}

  private async guard(): Promise<void> {
    const role = projectRole(this.account);
    if (role)
      throw new WriteRefused(
        `This address is the project's "${role}" wallet (deployments/wallets.robinhood-testnet.json). The site never ` +
          "writes from a project wallet; use a separate testnet-only account. Nothing was sent.",
      );
    const id = await liveChainId(this.provider);
    if (id !== CHAIN_ID)
      throw new WriteRefused(
        `This site writes only to Robinhood Chain testnet (46630). Your wallet is on chain ${id}; nothing was sent.`,
      );
  }

  private async write(address: `0x${string}`, abi: typeof MockUSDCAbi | typeof OpeningCrossAbi, functionName: string, args: unknown[]): Promise<Hash> {
    await this.guard();
    const wc = createWalletClient({ account: this.account, chain: robinhoodTestnet, transport: custom(this.provider) });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return wc.writeContract({ address, abi, functionName, args } as any);
  }

  /** Mint 100 test tokens to the connected account (MockUSDC: open mint, test token only). */
  mint(decimals: number): Promise<Hash> {
    return this.write(this.to.usdc, MockUSDCAbi, "mint", [this.account, MINT_UNITS * 10n ** BigInt(decimals)]);
  }

  /** Approve exactly `amount` (the bid budget) to the OpeningCross; never unlimited. */
  async approve(amount: bigint): Promise<Hash> {
    if (amount <= 0n) throw new WriteRefused("Approve needs a positive amount (the bid budget).");
    if (amount === maxUint256) throw new WriteRefused("The site never approves an unlimited amount.");
    return this.write(this.to.usdc, MockUSDCAbi, "approve", [this.to.cross, amount]);
  }

  bid(asset: `0x${string}`, maxPrice: bigint, budget: bigint): Promise<Hash> {
    return this.write(this.to.cross, OpeningCrossAbi, "bid", [asset, maxPrice, budget]);
  }

  withdraw(bidId: bigint): Promise<Hash> {
    return this.write(this.to.cross, OpeningCrossAbi, "withdraw", [bidId]);
  }
}

// ------------------------------------------------------------------ errors in plain words

const PLAIN: Record<string, string> = {
  BiddingClosed: "Bidding is closed: the cross stopped taking bids at clearAt.",
  NoBand: "This window has no band yet; the cross opens with the window's first band.",
  NoWindow: "No demo window is running, so no cross is accepting bids.",
  NotAsset: "This asset is not listed for the opening cross.",
  BudgetTooSmall: "The budget is below the cross's minimum bid.",
  BidCapReached: "This cross has reached its maximum number of bids.",
  WithdrawClosed: "Withdrawals closed at resumeAt; the bid now waits for the clear.",
  BadBidStatus: "That bid is no longer active (already withdrawn or claimed).",
  NotBidder: "Only the address that placed the bid can withdraw it.",
  BelowFloor: "The price is below the cross's floor.",
  OffTick: "The price is not on a tick (floor + a whole number of ticks).",
  ERC20InsufficientAllowance: "The approval is smaller than the budget; approve the exact budget first.",
  ERC20InsufficientBalance: "The wallet holds less test USDC than the budget; mint test tokens first.",
};

/** One plain sentence for a failed write: our own refusals as written, a wallet rejection, a decoded revert. */
export function explainError(e: unknown): string {
  if (e instanceof WriteRefused) return e.message;
  const x = e as { code?: number; shortMessage?: string; message?: string; walk?: (f: (e: unknown) => boolean) => unknown };
  if (x?.code === 4001 || /user rejected|user denied/i.test(x?.message ?? "") || /user rejected/i.test(x?.shortMessage ?? ""))
    return "You rejected the request in your wallet; nothing was sent.";
  const inner = x?.walk?.((i) => typeof (i as { data?: { errorName?: string } })?.data?.errorName === "string") as
    | { data: { errorName: string; args?: unknown[] } }
    | null
    | undefined;
  if (inner) {
    const n = inner.data.errorName;
    return PLAIN[n] ? `${PLAIN[n]} (${n})` : `The contract reverted with ${n}.`;
  }
  return x?.shortMessage ?? x?.message ?? String(e);
}
