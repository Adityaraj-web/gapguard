import { describe, expect, it } from "vitest";
import { decodeFunctionData } from "viem";
import { discoverWallets, ensureChain, type Eip1193 } from "@/lib/wallet";
import { Writer, projectRole, MINT_UNITS, WriteRefused } from "@/lib/bid";
import { OpeningCrossAbi, MockUSDCAbi } from "@/generated/abi";
import { DEPLOYMENT, WALLETS } from "@/generated/deployment";

const C = DEPLOYMENT.contracts;
const TSLA = DEPLOYMENT.stocks.TSLA as `0x${string}`;
const ME = "0x1111111111111111111111111111111111111111" as const; // a fresh address, not one of the 12

/** A recording EIP-1193 provider. `chain` can change between calls, like a user switching networks. */
function mockProvider(opts: { chain?: number; addRequired?: boolean; autoSwitchOnAdd?: boolean } = {}) {
  const calls: { method: string; params?: unknown }[] = [];
  const st = { chain: opts.chain ?? 46630, known: !opts.addRequired };
  const p: Eip1193 & { calls: typeof calls; st: typeof st } = {
    calls,
    st,
    async request({ method, params }) {
      calls.push({ method, params });
      switch (method) {
        case "eth_chainId":
          return `0x${st.chain.toString(16)}`;
        case "eth_accounts":
        case "eth_requestAccounts":
          return [ME];
        case "wallet_switchEthereumChain": {
          if (!st.known) throw Object.assign(new Error("Unrecognized chain ID"), { code: 4902 });
          st.chain = Number.parseInt((params as [{ chainId: string }])[0].chainId, 16);
          return null;
        }
        case "wallet_addEthereumChain":
          st.known = true;
          if (opts.autoSwitchOnAdd) st.chain = 46630; // Rabby may switch as part of adding
          return null;
        case "eth_sendTransaction":
          return "0x" + "ab".repeat(32);
        default:
          throw new Error(`unexpected ${method}`);
      }
    },
  };
  return p;
}

const sends = (p: ReturnType<typeof mockProvider>) => p.calls.filter((c) => c.method === "eth_sendTransaction");
const lastSendData = (p: ReturnType<typeof mockProvider>) =>
  ((sends(p).at(-1)!.params as [{ data: `0x${string}`; to: string }])[0]);

describe("A10: no write from any of the 12 project addresses", () => {
  it("the deployer address is refused, naming its role, and nothing is sent", async () => {
    const p = mockProvider();
    const w = new Writer(p, WALLETS.deployer);
    await expect(w.bid(TSLA, 36_500_000_000n, 10_000_000n)).rejects.toThrow(/deployer/);
    await expect(w.mint(18)).rejects.toThrow(WriteRefused);
    expect(sends(p)).toHaveLength(0);
  });
  it("every wallets-file address, any case", () => {
    expect(Object.keys(WALLETS)).toHaveLength(12);
    for (const [role, a] of Object.entries(WALLETS)) {
      expect(projectRole(a.toLowerCase())).toBe(role);
      expect(projectRole(a.toUpperCase().replace("0X", "0x"))).toBe(role);
    }
    expect(projectRole(ME)).toBeNull();
  });
});

describe("chain guard: eth_chainId read live right before every send", () => {
  it("refuses chain 1 with a clear message and sends nothing", async () => {
    const p = mockProvider({ chain: 1 });
    await expect(new Writer(p, ME).bid(TSLA, 36_500_000_000n, 10_000_000n)).rejects.toThrow(
      "This site writes only to Robinhood Chain testnet (46630). Your wallet is on chain 1; nothing was sent.",
    );
    expect(sends(p)).toHaveLength(0);
  });
  it("refuses 31337 too", async () => {
    const p = mockProvider({ chain: 31337 });
    await expect(new Writer(p, ME).approve(10_000_000n)).rejects.toThrow(/chain 31337/);
    expect(sends(p)).toHaveLength(0);
  });
  it("a switch between connect and send is caught (no cached chain id)", async () => {
    const p = mockProvider();
    const w = new Writer(p, ME);
    await w.approve(10_000_000n);
    expect(sends(p)).toHaveLength(1);
    p.st.chain = 8453; // the user switches to Base in the wallet
    await expect(w.bid(TSLA, 36_500_000_000n, 10_000_000n)).rejects.toThrow(/chain 8453/);
    expect(sends(p)).toHaveLength(1);
    // the live read came right before the refused send attempt
    expect(p.calls.at(-1)?.method).toBe("eth_chainId");
  });
});

describe("writes on 46630: exact calldata", () => {
  it("approve the exact bid amount to OpeningCross, never unlimited", async () => {
    const p = mockProvider();
    await new Writer(p, ME).approve(12_345_678n);
    const tx = lastSendData(p);
    expect(tx.to.toLowerCase()).toBe(C.MockUSDC.address.toLowerCase());
    const d = decodeFunctionData({ abi: MockUSDCAbi, data: tx.data });
    expect(d.functionName).toBe("approve");
    expect(d.args).toEqual([C.OpeningCross.address, 12_345_678n]);
  });
  it("approve refuses 0 and anything that is not the bid amount's size (no max uint)", async () => {
    const w = new Writer(mockProvider(), ME);
    await expect(w.approve(0n)).rejects.toThrow(WriteRefused);
    await expect(w.approve((1n << 256n) - 1n)).rejects.toThrow(/unlimited/);
  });
  it("bid(asset, maxPrice, budget) to OpeningCross", async () => {
    const p = mockProvider();
    await new Writer(p, ME).bid(TSLA, 36_600_000_000n, 10_000_000n);
    const d = decodeFunctionData({ abi: OpeningCrossAbi, data: lastSendData(p).data });
    expect(d.functionName).toBe("bid");
    expect(d.args).toEqual([TSLA, 36_600_000_000n, 10_000_000n]);
  });
  it("withdraw(bidId)", async () => {
    const p = mockProvider();
    await new Writer(p, ME).withdraw(7n);
    const d = decodeFunctionData({ abi: OpeningCrossAbi, data: lastSendData(p).data });
    expect([d.functionName, d.args]).toEqual(["withdraw", [7n]]);
  });
  it("mint: 100 tokens per click to the connected address only", async () => {
    const p = mockProvider();
    await new Writer(p, ME).mint(6);
    const d = decodeFunctionData({ abi: MockUSDCAbi, data: lastSendData(p).data });
    expect([d.functionName, d.args]).toEqual(["mint", [ME, 100_000_000n]]);
    expect(MINT_UNITS).toBe(100n);
  });
});

describe("ensureChain: switch, else add then switch (Rabby may add as a custom network)", () => {
  it("known chain: one switch", async () => {
    const p = mockProvider({ chain: 1 });
    expect(await ensureChain(p)).toBe(46630);
    expect(p.calls.map((c) => c.method)).toEqual(["wallet_switchEthereumChain", "eth_chainId"]);
  });
  it("unknown chain (4902): add with the public RPC, then switch, then confirm live", async () => {
    const p = mockProvider({ chain: 1, addRequired: true });
    expect(await ensureChain(p)).toBe(46630);
    const m = p.calls.map((c) => c.method);
    expect(m).toEqual(["wallet_switchEthereumChain", "wallet_addEthereumChain", "eth_chainId", "wallet_switchEthereumChain", "eth_chainId"]);
    const add = (p.calls[1].params as [{ rpcUrls: string[]; chainId: string }])[0];
    expect(add.chainId).toBe("0xb626");
    expect(add.rpcUrls).toEqual(["https://rpc.testnet.chain.robinhood.com"]);
  });
  it("Rabby-style add that already switches: no second switch", async () => {
    const p = mockProvider({ chain: 1, addRequired: true, autoSwitchOnAdd: true });
    expect(await ensureChain(p)).toBe(46630);
    expect(p.calls.map((c) => c.method)).toEqual(["wallet_switchEthereumChain", "wallet_addEthereumChain", "eth_chainId"]);
  });
});

describe("discoverWallets: EIP-6963 first, window.ethereum only if nothing is announced, never auto-pick", () => {
  function fakeWindow(announce: { uuid: string; name: string; rdns: string }[], ethereum?: Eip1193) {
    const et = new EventTarget() as EventTarget & { ethereum?: Eip1193 };
    et.ethereum = ethereum;
    et.addEventListener("eip6963:requestProvider", () => {
      for (const a of announce)
        et.dispatchEvent(Object.assign(new Event("eip6963:announceProvider"), {
          detail: { info: { ...a, icon: "data:," }, provider: mockProvider() },
        }));
    });
    return et;
  }
  it("two announced wallets → both listed; the injected window.ethereum is not added", async () => {
    const w = fakeWindow([{ uuid: "1", name: "Rabby Wallet", rdns: "io.rabby" }, { uuid: "2", name: "Other", rdns: "x.y" }],
      mockProvider());
    const opts = await discoverWallets(w, 10);
    expect(opts.map((o) => [o.name, o.source])).toEqual([["Rabby Wallet", "eip6963"], ["Other", "eip6963"]]);
  });
  it("duplicates by uuid are dropped", async () => {
    const w = fakeWindow([{ uuid: "1", name: "Rabby Wallet", rdns: "io.rabby" }, { uuid: "1", name: "Rabby Wallet", rdns: "io.rabby" }]);
    expect(await discoverWallets(w, 10)).toHaveLength(1);
  });
  it("nothing announced → window.ethereum fallback", async () => {
    const opts = await discoverWallets(fakeWindow([], mockProvider()), 10);
    expect(opts.map((o) => o.source)).toEqual(["window.ethereum"]);
  });
  it("nothing at all → empty list", async () => expect(await discoverWallets(fakeWindow([]), 10)).toEqual([]));
});

describe("Writer targets: the site writes only to the testnet deployment", () => {
  it("by default mint/approve go to MockUSDC, approve's spender and bid/withdraw are OpeningCross of deployments/robinhood-testnet.json", async () => {
    const { DEPLOYMENT } = await import("@/generated/deployment");
    const { decodeFunctionData } = await import("viem");
    const { MockUSDCAbi } = await import("@/generated/abi");
    const usdc = DEPLOYMENT.contracts.MockUSDC.address.toLowerCase();
    const cross = DEPLOYMENT.contracts.OpeningCross.address.toLowerCase();
    const p = mockProvider();
    const w = new Writer(p, "0x1111111111111111111111111111111111111111");
    await w.mint(6);
    expect(lastSendData(p).to.toLowerCase()).toBe(usdc);
    await w.approve(10_000_000n);
    expect(lastSendData(p).to.toLowerCase()).toBe(usdc);
    const ap = decodeFunctionData({ abi: MockUSDCAbi, data: lastSendData(p).data });
    expect(String((ap.args as readonly unknown[])[0]).toLowerCase()).toBe(cross);
    await w.bid(TSLA, 36_500_000_000n, 10_000_000n);
    expect(lastSendData(p).to.toLowerCase()).toBe(cross);
    await w.withdraw(7n);
    expect(lastSendData(p).to.toLowerCase()).toBe(cross);
  });
  it("no page or component passes targets (only test/anvil does)", async () => {
    const { readFileSync, readdirSync, statSync } = await import("node:fs");
    const { join } = await import("node:path");
    const walk = (d: string): string[] =>
      readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]));
    const uses = walk("src")
      .filter((f) => /\.tsx?$/.test(f))
      .flatMap((f) => [...readFileSync(f, "utf8").matchAll(/new Writer\(([^)]*)\)/g)].map((m) => m[1]));
    expect(uses.length).toBeGreaterThan(0);
    for (const args of uses) expect(args.split(",")).toHaveLength(2);
  });
});
