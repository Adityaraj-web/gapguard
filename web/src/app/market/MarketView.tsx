"use client";
import { usePoll } from "@/hooks/usePoll";
import { Addr, Freshness, LiveSources, PageTitle, R, Skeleton, type LiveSource } from "@/components/Live";
import { Fn } from "@/components/Num";
import { Masthead } from "@/components/note/Masthead";
import { ADDR } from "@/lib/reads";
import { loadMarket, STOCKS, tickerOf, type MarketData, type Quote, type CollateralConfig } from "@/lib/reads";
import { borrowCapacity, healthFactor, riskCf, RISK_NAME, type Coll } from "@/lib/position";
import { bps1, fixed, hf4, isLiquidatable, HF_NO_DEBT, tokenAmt, tokenExact } from "@/lib/format";
import type { Read } from "@/lib/state";

const load = (rd: Parameters<typeof loadMarket>[0]) => loadMarket(rd);

// Footnotes: a section's numbers come from the contract its heading's marker names, at the page's block; a column
// read elsewhere carries its own marker.
const SRC = { market: 1, oracle: 2, roles: 3 } as const;
const SOURCES: LiveSource[] = [
  { n: SRC.market, name: "Positions and totals", contract: "GapguardMarket", address: ADDR.market, reads: "borrowers, positionOf, healthFactor, riskHealthFactor, the market totals, collateralConfig and stressCfMultiplierBps; the test USDC's symbol and decimals from MockUSDC" },
  { n: SRC.oracle, name: "Risk levels and prices", contract: "GapguardOracle", address: ADDR.oracle, reads: "quote(asset): risk level and borrow price (for what can still be borrowed)" },
  { n: SRC.roles, name: "Wallet roles", contract: "F09 demo wallets", file: "deployments/wallets.robinhood-testnet.json", reads: "the role name of each project address (b1…b6, tb, lender); public addresses only" },
];

type B = Extract<MarketData["borrowers"], { status: "ok" }>["value"][number];

function money(u: bigint, dec: number, sym: string) {
  return (
    <span className="num" title={`${fixed(u, dec, dec)} ${sym}`}>
      {fixed(u, dec, 2)}
      <span className="meta"> {sym}</span>
    </span>
  );
}

/** Collateral valued for new borrowing (borrowPrice, the risk level's CF), as GapguardMarket.riskHealthFactor does. */
function riskColls(b: B, d: MarketData): Coll[] | null {
  if (b.position.status !== "ok" || d.stressCfMultiplierBps.status !== "ok") return null;
  const out: Coll[] = [];
  const p = b.position.value;
  for (let i = 0; i < p.assets.length; i++) {
    if (p.amounts[i] === 0n) continue;
    const a = d.assets.find((x) => x.asset.toLowerCase() === p.assets[i].toLowerCase());
    if (!a || a.config.status !== "ok" || a.quote.status !== "ok") return null;
    out.push({
      amount: p.amounts[i],
      price: a.quote.value.borrowPrice,
      decimals: Number(a.config.value.decimals),
      cf: riskCf(Number(a.config.value.collateralFactor), Number(a.quote.value.riskLevel), Number(d.stressCfMultiplierBps.value)),
    });
  }
  return out;
}

function Hf({ r }: { r: Read<bigint> }) {
  return (
    <R
      r={r}
      f={(v) =>
        v === HF_NO_DEBT ? (
          <span className="muted">no debt</span>
        ) : (
          <span className="inline-flex items-center gap-2">
            {isLiquidatable(v) && <span className="pill neg">liquidatable</span>}
            <span className="num" title={fixed(v, 18, 18)}>{hf4(v)}</span>
          </span>
        )
      }
    />
  );
}

function Borrowers({ d }: { d: MarketData }) {
  const dec = d.usdc.decimals.status === "ok" ? Number(d.usdc.decimals.value) : 6;
  const sym = d.usdc.symbol.status === "ok" ? d.usdc.symbol.value : "gtUSDC";
  return (
    <section className="panel" aria-labelledby="borrowers" data-fn={SRC.market}>
      <div className="panel-h">
        <h2 id="borrowers">
          Positions, closest to liquidation first
          <Fn n={SRC.market} />
        </h2>
        <span className="meta">from GapguardMarket.borrowers(); health factors rounded down to 4 decimals</span>
      </div>
      <R
        r={d.borrowers}
        f={(bs) => {
          const key = (b: B) => (b.hf.status === "ok" ? b.hf.value : HF_NO_DEBT);
          const rows = [...bs].sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
          return (
            <div className="scroll-x">
              <table className="tbl stack wide-860">
                <thead>
                  <tr>
                    <th>
                      Borrower
                      <Fn n={SRC.roles} />
                    </th>
                    <th className="r">Collateral</th>
                    <th className="r">Debt</th>
                    <th className="r">Pending debt</th>
                    <th className="r">Surplus</th>
                    <th className="r">Health factor</th>
                    <th className="r">Risk HF (new loans)</th>
                    <th className="r">
                      Can still borrow
                      <Fn n={SRC.oracle} />
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((b) => {
                    const colls = riskColls(b, d);
                    const p = b.position.status === "ok" ? b.position.value : null;
                    const cap = colls && p ? borrowCapacity(colls, p.debt, p.pending) : null;
                    const mine = colls && p ? healthFactor(colls, p.debt + p.pending) : null;
                    const agrees = mine === null || b.riskHf.status !== "ok" || mine === b.riskHf.value;
                    return (
                      <tr key={b.address}>
                        <td><Addr a={b.address} label={b.role} /></td>
                        <td data-label="Collateral" className="r">
                          <R
                            r={b.position}
                            f={(v) => {
                              const parts = v.assets.map((a, i) => ({ a, q: v.amounts[i] })).filter((x) => x.q > 0n);
                              return parts.length ? (
                                parts.map((x) => (
                                  <div key={x.a} className="num" title={tokenExact(x.q)}>
                                    {tokenAmt(x.q, tickerOf(x.a) ?? "?")}
                                  </div>
                                ))
                              ) : (
                                <span className="muted">none</span>
                              );
                            }}
                          />
                        </td>
                        <td data-label="Debt" className="r"><R r={b.position} f={(v) => money(v.debt, dec, sym)} /></td>
                        <td data-label="Pending" className="r"><R r={b.position} f={(v) => money(v.pending, dec, sym)} /></td>
                        <td data-label="Surplus" className="r"><R r={b.position} f={(v) => money(v.surplus, dec, sym)} /></td>
                        <td data-label="HF" className="r"><Hf r={b.hf} /></td>
                        <td data-label="Risk HF" className="r">
                          <Hf r={b.riskHf} />
                          {!agrees && <div className="pill warn mt-1" title={`site: ${mine}`}>site maths differs</div>}
                        </td>
                        <td data-label="Can still borrow" className="r">{cap === null ? <span className="muted">—</span> : money(cap, dec, sym)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          );
        }}
      />
      <p className="meta mt-3">
        Health factor values collateral at the oracle&apos;s liquidation price with full collateral factors; a position
        below 1.0000 can be liquidated. Risk HF and &quot;can still borrow&quot; value it at the borrow price with the
        risk level&apos;s collateral factor, and count pending debt.
      </p>
    </section>
  );
}

const TOTAL_LABEL: Record<keyof MarketData["totals"], string> = {
  totalSupplied: "Supplied",
  totalWithdrawn: "Withdrawn",
  availableLiquidity: "Available to lend",
  totalDebt: "Debt",
  totalPending: "Pending debt",
  totalSurplus: "Borrowers' surplus",
  badDebt: "Bad debt",
};

function Totals({ d }: { d: MarketData }) {
  const dec = d.usdc.decimals.status === "ok" ? Number(d.usdc.decimals.value) : 6;
  const sym = d.usdc.symbol.status === "ok" ? d.usdc.symbol.value : "gtUSDC";
  const order: (keyof MarketData["totals"])[] = ["totalSupplied", "availableLiquidity", "totalDebt", "totalPending", "totalSurplus", "badDebt", "totalWithdrawn"];
  return (
    <section className="panel" aria-labelledby="totals" data-fn={SRC.market}>
      <div className="panel-h">
        <h2 id="totals">
          Market totals
          <Fn n={SRC.market} />
        </h2>
        <span className="meta">{sym} is a test token (Gapguard Test USDC), not dollars</span>
      </div>
      <dl className="kv">
        {order.map((k) => (
          <div key={k} className="contents">
            <dt>{TOTAL_LABEL[k]}</dt>
            <dd><R r={d.totals[k]} f={(v) => money(v, dec, sym)} /></dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Assets({ d }: { d: MarketData }) {
  return (
    <section className="panel" aria-labelledby="assets" data-fn={SRC.market}>
      <div className="panel-h">
        <h2 id="assets">
          Collateral
          <Fn n={SRC.market} />
        </h2>
        <R r={d.stressCfMultiplierBps} f={(v) => <span className="meta">STRESS multiplies the CF by {bps1(Number(v))}</span>} />
      </div>
      <table className="tbl stack">
        <thead>
          <tr>
            <th>Asset</th>
            <th>
              Risk level
              <Fn n={SRC.oracle} />
            </th>
            <th className="r">Collateral factor</th>
            <th className="r">Max bonus</th>
            <th className="r">Liq. fee</th>
          </tr>
        </thead>
        <tbody>
          {d.assets.map((a) => (
            <tr key={a.asset}>
              <td style={{ fontWeight: 600 }}>{a.ticker}</td>
              <td data-label="Risk level"><R r={a.quote} f={(q: Quote) => (q.riskLevel === 0 ? "NORMAL" : <span className="pill warn">{RISK_NAME[q.riskLevel]}</span>)} /></td>
              <td data-label="CF" className="r"><R r={a.config} f={(c: CollateralConfig) => <span className="num">{bps1(Number(c.collateralFactor))}</span>} /></td>
              <td data-label="Max bonus" className="r"><R r={a.config} f={(c: CollateralConfig) => <span className="num">{bps1(Number(c.maxLiquidationBonus) - 10_000)}</span>} /></td>
              <td data-label="Liq. fee" className="r"><R r={a.config} f={(c: CollateralConfig) => <span className="num">{bps1(Number(c.liquidationFee))}</span>} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export function MarketView() {
  const s = usePoll(load, null);
  const d = s.last?.data;
  let sub = "Reading GapguardMarket on Robinhood Chain testnet…";
  if (d && d.borrowers.status === "ok") {
    const n = d.borrowers.value.length;
    const liq = d.borrowers.value.filter((b) => b.hf.status === "ok" && isLiquidatable(b.hf.value)).length;
    sub = `${n} borrower${n === 1 ? "" : "s"} on the demo market; ${liq === 0 ? "none is" : `${liq} ${liq === 1 ? "is" : "are"}`} below a health factor of 1 at the oracle's liquidation price.`;
  } else if (d) sub = "The borrower list could not be read.";
  return (
    <>
      <Masthead current="/market/" />
      <main className="column wide">
        <PageTitle title="Market" sub={sub}>
          <Freshness s={s} refresh={s.refresh} polling={false} />
        </PageTitle>
        {!d ? (
          <section className="panel">
            <Skeleton w={600} h={160} />
          </section>
        ) : (
          <>
            <Borrowers d={d} />
            <Totals d={d} />
            <Assets d={d} />
          </>
        )}
        <p className="meta mt-6">Collateral tokens: {STOCKS.map((s) => s.ticker).join(", ")} (faucet test tokens). Loans in the market&apos;s test USDC.</p>
        <LiveSources items={SOURCES} block={s.last ? BigInt(s.last.block) : null} />
      </main>
    </>
  );
}
