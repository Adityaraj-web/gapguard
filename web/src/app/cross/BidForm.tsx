"use client";
// The site's one write path (D-017; Q3, Q4, A10). Wallet: EIP-6963 discovery, the visitor picks; chain checked live
// before every send (lib/bid). Writes: mint 100 test USDC, approve exactly the budget, bid, withdraw own active bids.
import { useCallback, useEffect, useMemo, useState } from "react";
import { formatUnits, parseUnits, type Hash } from "viem";
import { discoverWallets, ensureChain, liveChainId, requestAccount, type WalletOption } from "@/lib/wallet";
import { Writer, explainError, projectRole, MINT_UNITS } from "@/lib/bid";
import { publicClient } from "@/lib/chain";
import { ADDR, type CrossAsset, type CrossData } from "@/lib/reads";
import { tickOptions, type Terms } from "@/lib/crossview";
import { biddingState, withdrawOpen, type Window } from "@/lib/schedule";
import { MockUSDCAbi } from "@/generated/abi";
import { CHAIN_ID } from "@/config/chain";
import { TxHash, PRICE_SRC } from "@/components/Live";
import { Fn } from "@/components/Num";
import { SRC } from "./sources";
import { fixed, usd8, utc, duration } from "@/lib/format";
import type { Abi } from "viem";

interface WalletRead {
  eth: bigint;
  usdc: bigint;
  allowance: bigint;
  block: bigint;
}

type Tx = { label: string; hash?: Hash; state: "wallet" | "pending" | "ok" | "reverted" | "error"; message?: string };

async function readWallet(account: `0x${string}`): Promise<WalletRead> {
  const c = publicClient();
  const block = await c.getBlockNumber();
  const [eth, r] = await Promise.all([
    c.getBalance({ address: account, blockNumber: block }),
    c.multicall({
      allowFailure: false,
      blockNumber: block,
      contracts: [
        { address: ADDR.usdc, abi: MockUSDCAbi as Abi, functionName: "balanceOf", args: [account] },
        { address: ADDR.usdc, abi: MockUSDCAbi as Abi, functionName: "allowance", args: [account, ADDR.cross] },
      ],
    }),
  ]);
  return { eth, usdc: r[0] as bigint, allowance: r[1] as bigint, block };
}

export function BidForm({
  data,
  terms,
  t,
  windows,
  onSent,
}: {
  data: CrossData;
  terms: Record<string, Terms | null>;
  t: number; // chain time now (the read block's time carried forward on the visitor's clock)
  windows: Window[];
  onSent: () => void;
}) {
  const [wallets, setWallets] = useState<WalletOption[] | null>(null);
  const [wallet, setWallet] = useState<WalletOption | null>(null);
  const [account, setAccount] = useState<`0x${string}` | null>(null);
  const [chain, setChain] = useState<number | null>(null);
  const [wr, setWr] = useState<WalletRead | null>(null);
  const [wrError, setWrError] = useState<string | null>(null);
  const [assetIdx, setAssetIdx] = useState(0);
  const [tick, setTick] = useState(1);
  const [budgetText, setBudgetText] = useState("10");
  const [tx, setTx] = useState<Tx | null>(null);

  const dec = data.usdc.decimals.status === "ok" ? Number(data.usdc.decimals.value) : null;
  const sym = data.usdc.symbol.status === "ok" ? data.usdc.symbol.value : "gtUSDC";
  const a: CrossAsset | undefined = data.assets[assetIdx];
  const tm = a ? terms[a.ticker] : null;
  const settle = data.settleBuffer.status === "ok" ? Number(data.settleBuffer.value) : null;
  const role = account ? projectRole(account) : null;

  const budget = useMemo(() => {
    if (dec === null) return null;
    try {
      const v = parseUnits(budgetText.trim() || "0", dec);
      return v > 0n ? v : null;
    } catch {
      return null;
    }
  }, [budgetText, dec]);

  const refreshWallet = useCallback(async () => {
    if (!account) return;
    try {
      setWr(await readWallet(account));
      setWrError(null);
    } catch (e) {
      setWrError(explainError(e));
    }
  }, [account]);

  useEffect(() => {
    refreshWallet();
  }, [refreshWallet]);

  useEffect(() => {
    const p = wallet?.provider;
    if (!p?.on) return;
    const onChain = (id: unknown) => setChain(Number.parseInt(String(id), 16));
    const onAcc = (acc: unknown) => setAccount(((acc as string[])?.[0] as `0x${string}`) ?? null);
    p.on("chainChanged", onChain);
    p.on("accountsChanged", onAcc);
    return () => {
      p.removeListener?.("chainChanged", onChain);
      p.removeListener?.("accountsChanged", onAcc);
    };
  }, [wallet]);

  async function find() {
    setWallets(await discoverWallets(window as unknown as EventTarget & { ethereum?: WalletOption["provider"] }));
  }

  async function connect(w: WalletOption) {
    try {
      setWallet(w);
      setAccount(await requestAccount(w.provider));
      setChain(await liveChainId(w.provider));
      setTx(null);
    } catch (e) {
      setTx({ label: "Connect", state: "error", message: explainError(e) });
    }
  }

  async function switchChain() {
    if (!wallet) return;
    try {
      setChain(await ensureChain(wallet.provider));
    } catch (e) {
      setTx({ label: "Switch network", state: "error", message: explainError(e) });
    }
  }

  async function send(label: string, f: (w: Writer) => Promise<Hash>) {
    if (!wallet || !account) return;
    setTx({ label, state: "wallet" });
    try {
      const hash = await f(new Writer(wallet.provider, account));
      setTx({ label, hash, state: "pending" });
      const rc = await publicClient().waitForTransactionReceipt({ hash, timeout: 180_000 });
      setTx({ label, hash, state: rc.status === "success" ? "ok" : "reverted" });
      await refreshWallet();
      onSent();
    } catch (e) {
      setChain(await liveChainId(wallet.provider).catch(() => chain));
      setTx((prev) => ({ label, hash: prev?.hash, state: "error", message: explainError(e) }));
    }
  }

  const window_ = windows.find((w) => w.closureId === data.shown?.window.closureId) ?? null;
  const bidState =
    settle === null || !a
      ? { open: false, reason: "The cross's settle buffer could not be read." }
      : biddingState({
          windows,
          settleBuffer: settle,
          t,
          hasFirstBand: a.firstBand.status === "ok",
          listed: a.listed.status === "ok" && a.listed.value,
        });
  const closed = !bidState.open; // asset, price and budget are disabled while no cross accepts bids
  const minBid = data.minBidBudget.status === "ok" ? data.minBidBudget.value : null;
  const onChain = chain === CHAIN_ID;

  // wallet-side reasons (mint and approve need only these)
  const why: string | null = !account
    ? "Connect a wallet to bid."
    : role
      ? `This is the project's "${role}" wallet; the site never writes from a project address. Use a separate testnet-only account.`
      : !onChain
        ? `Your wallet is on chain ${chain}; this site writes only to Robinhood Chain testnet (46630).`
        : null;
  // the chain's reason comes first: on an idle testnet nothing accepts bids, whatever the wallet
  const bidWhy = !bidState.open
    ? bidState.reason
    : why ??
      (!tm
        ? "The cross's terms are not known yet."
        : budget === null
          ? "Enter a budget."
          : minBid !== null && budget < minBid
            ? `The minimum bid is ${fixed(minBid, dec ?? 6, 2)} ${sym}.`
            : wr && wr.usdc < budget
              ? `Your balance is ${fixed(wr.usdc, dec ?? 6, 2)} ${sym}; mint test tokens first.`
              : wr && wr.allowance < budget
                ? `Approve exactly ${fixed(budget, dec ?? 6, 2)} ${sym} first (approved now: ${fixed(wr.allowance, dec ?? 6, 2)}).`
                : null);

  const mine = account
    ? data.assets.flatMap((x) => x.bids.filter((b) => b.bid.bidder.toLowerCase() === account.toLowerCase()).map((b) => ({ x, b })))
    : [];
  const opts = tm ? tickOptions(tm, 41) : [];

  return (
    <section className="panel" aria-labelledby="bidform" data-fn={SRC.cross}>
      <div className="panel-h">
        <h2 id="bidform">
          Place a test bid
          <Fn n={SRC.cross} />
        </h2>
        <span className="meta">testnet only · test tokens with no value · your wallet signs every transaction</span>
      </div>

      {!wallet ? (
        <div className="mb-4 flex flex-wrap items-center gap-3">
          {wallets === null ? (
            <button type="button" className="btn" onClick={find}>
              Find browser wallets
            </button>
          ) : wallets.length === 0 ? (
            <p className="note">No browser wallet found. Install one (for example Rabby), then reload.</p>
          ) : (
            <>
              <span className="muted">Choose a wallet:</span>
              {wallets.map((w) => (
                <button key={w.id} type="button" className="btn" onClick={() => connect(w)}>
                  {w.icon && <img src={w.icon} alt="" width={16} height={16} className="mr-2" />}
                  {w.name}
                </button>
              ))}
            </>
          )}
        </div>
      ) : (
        <dl className="kv mb-4">
          <dt>Wallet</dt>
          <dd>{wallet.name}</dd>
          <dt>Account</dt>
          <dd className="num">{account ? `${account.slice(0, 6)}…${account.slice(-4)}` : "—"}{role ? <span className="pill neg ml-2">project wallet: {role}</span> : null}</dd>
          <dt>Network</dt>
          <dd>
            {onChain ? (
              <span className="num">Robinhood Chain testnet · {CHAIN_ID}</span>
            ) : (
              <span className="inline-flex items-center gap-2">
                <span className="pill warn">chain {chain ?? "?"}</span>
                <button type="button" className="btn small" onClick={switchChain}>
                  Switch to Robinhood testnet
                </button>
              </span>
            )}
          </dd>
          <dt>
            Balances
            <Fn n={SRC.usdc} />
          </dt>
          <dd className="num">
            {wr ? (
              <>
                {fixed(wr.eth, 18, 6)} ETH · {fixed(wr.usdc, dec ?? 6, 2)} {sym} · approved {fixed(wr.allowance, dec ?? 6, 2)}
                <span className="meta"> (block {wr.block.toString()})</span>
              </>
            ) : wrError ? (
              <span className="pill neg">{wrError}</span>
            ) : (
              "…"
            )}
          </dd>
        </dl>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <label className="lbl" htmlFor="bf-asset">Asset</label>
          <select id="bf-asset" className="field w-full" disabled={closed} value={assetIdx} onChange={(e) => setAssetIdx(Number(e.target.value))}>
            {data.assets.map((x, i) => (
              <option key={x.asset} value={i}>{x.ticker}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="lbl" htmlFor="bf-tick">
            Highest price you pay per token ({PRICE_SRC})
            <Fn n={SRC.registry} />
          </label>
          <select id="bf-tick" className="field w-full" value={tick} onChange={(e) => setTick(Number(e.target.value))} disabled={!tm || closed}>
            {tm ? (
              opts.map((o) => (
                <option key={o.tick} value={o.tick}>
                  {usd8(o.price)} · {o.tick === 0 ? "the floor" : `floor + ${o.tick} tick${o.tick === 1 ? "" : "s"}`}
                  {closed && data.shown ? ` · last window ${data.shown.window.closureId}` : ""}
                </option>
              ))
            ) : (
              <option>no terms yet</option>
            )}
          </select>
        </div>
        <div>
          <label className="lbl" htmlFor="bf-budget">Budget ({sym})</label>
          <input id="bf-budget" className="field w-full" disabled={closed} inputMode="decimal" value={budgetText} onChange={(e) => setBudgetText(e.target.value)} aria-describedby="bf-budget-h" />
          <p id="bf-budget-h" className="meta mt-1">
            {minBid !== null && dec !== null ? `at least ${fixed(minBid, dec, 2)} ${sym}` : ""}
          </p>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-3">
        <button type="button" className="btn" disabled={!!why || dec === null} onClick={() => send(`Mint ${MINT_UNITS} ${sym}`, (w) => w.mint(dec!))}>
          Mint {MINT_UNITS.toString()} {sym} (test token)
        </button>
        <button
          type="button"
          className="btn"
          disabled={!!why || budget === null || (wr !== null && wr.allowance >= (budget ?? 0n))}
          onClick={() => budget && send(`Approve ${formatUnits(budget, dec!)} ${sym}`, (w) => w.approve(budget))}
        >
          Approve exactly {budget !== null && dec !== null ? fixed(budget, dec, 2) : "—"} {sym}
        </button>
        <button
          type="button"
          className="btn primary"
          disabled={!!bidWhy}
          onClick={() => a && tm && budget && send(`Bid on ${a.ticker}`, (w) => w.bid(a.asset, tm.floor + BigInt(tick) * tm.tickSize, budget))}
        >
          Bid {budget !== null && dec !== null ? `${fixed(budget, dec, 2)} ${sym}` : ""} on {a?.ticker ?? "—"}
        </button>
      </div>
      {bidWhy && <p className="muted mt-3" role="status">{bidWhy}</p>}

      {tx && (
        <p className={`note mt-4 ${tx.state === "error" || tx.state === "reverted" ? "neg" : ""}`} role="status" aria-live="polite">
          {tx.label}:{" "}
          {tx.state === "wallet" && "waiting for your wallet…"}
          {tx.state === "pending" && "sent, waiting for the receipt…"}
          {tx.state === "ok" && "confirmed."}
          {tx.state === "reverted" && "reverted on chain."}
          {tx.state === "error" && tx.message}
          {tx.hash && (
            <>
              {" "}
              <TxHash hash={tx.hash} />
            </>
          )}
        </p>
      )}

      {account && (
        <div className="mt-5">
          <h3>Your bids in this window</h3>
          {mine.length === 0 ? (
            <p className="muted">None from this address.</p>
          ) : (
            <table className="tbl stack lead2">
              <thead>
                <tr>
                  <th>Bid</th>
                  <th>Asset</th>
                  <th className="r">Price (replayed USD)</th>
                  <th className="r">Budget ({sym})</th>
                  <th>Status</th>
                  <th className="r">Withdraw</th>
                </tr>
              </thead>
              <tbody>
                {mine.map(({ x, b }) => {
                  const tmx = terms[x.ticker];
                  const canW = b.bid.status === 1 && window_ !== null && withdrawOpen(window_, t);
                  return (
                    <tr key={b.bid.id.toString()}>
                      <td className="num">#{b.bid.id.toString()}</td>
                      <td>{x.ticker}</td>
                      <td data-label="Price" className="r num">{tmx ? usd8(tmx.floor + BigInt(b.bid.tick) * tmx.tickSize) : `tick ${b.bid.tick}`}</td>
                      <td data-label="Budget" className="r num">{dec !== null ? fixed(b.bid.budget, dec, 2) : b.bid.budget.toString()}</td>
                      <td>{["none", "active", "withdrawn", "claimed"][b.bid.status] ?? b.bid.status}</td>
                      <td className="r">
                        {b.bid.status !== 1 ? (
                          <span className="muted">—</span>
                        ) : canW ? (
                          <button type="button" className="btn small" disabled={!!why} onClick={() => send(`Withdraw bid #${b.bid.id}`, (w) => w.withdraw(b.bid.id))}>
                            Withdraw · {duration(window_!.resumeAt - t)} left
                          </button>
                        ) : (
                          <span className="muted">closed at resume {window_ ? utc(window_.resumeAt) : ""}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      )}
    </section>
  );
}
