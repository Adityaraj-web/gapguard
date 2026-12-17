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

export class Writer {
  constructor(
    private readonly provider: Eip1193,
    private readonly account: `0x${string}`,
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
    return this.write(USDC, MockUSDCAbi, "mint", [this.account, MINT_UNITS * 10n ** BigInt(decimals)]);
  }

  /** Approve exactly `amount` (the bid budget) to the OpeningCross; never unlimited. */
  async approve(amount: bigint): Promise<Hash> {
    if (amount <= 0n) throw new WriteRefused("Approve needs a positive amount (the bid budget).");
    if (amount === maxUint256) throw new WriteRefused("The site never approves an unlimited amount.");
    return this.write(USDC, MockUSDCAbi, "approve", [CROSS, amount]);
  }

  bid(asset: `0x${string}`, maxPrice: bigint, budget: bigint): Promise<Hash> {
    return this.write(CROSS, OpeningCrossAbi, "bid", [asset, maxPrice, budget]);
  }

  withdraw(bidId: bigint): Promise<Hash> {
    return this.write(CROSS, OpeningCrossAbi, "withdraw", [bidId]);
  }
}
