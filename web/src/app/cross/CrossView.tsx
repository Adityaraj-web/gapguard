"use client";
import { Fragment, useMemo } from "react";
import { usePoll, useNow } from "@/hooks/usePoll";
import { Addr, Freshness, LiveSources, PageTitle, R, Skeleton, TxHash, PRICE_SRC, type LiveSource } from "@/components/Live";
import { Fn } from "@/components/Num";
import { Masthead } from "@/components/note/Masthead";
import { ADDR, loadCross, roleOf, type CrossAsset, type CrossData, type Reader } from "@/lib/reads";
import { claimedEvents, crossIdOf, type Pinned } from "@/lib/chain";
import { bidOutcome, booksLine, crossTerms, ladderWords, previewClear, type Terms } from "@/lib/crossview";
import { MODE, MODE_NAME, NONE, tickPrice, type Result } from "@/lib/cross";
import { clearAtOf, type Window } from "@/lib/schedule";
import { fixed, tokenAmt, tokenExact, usd8, usd8Exact, utc, duration } from "@/lib/format";
import { BidForm } from "./BidForm";
import { SRC } from "./sources";

// After a clear, claimed bids get their actual amounts from the Claimed event (previewClaim is 0/0/0 once claimed).
async function load(rd: Reader, p: Pinned): Promise<CrossData> {
  const d = await loadCross(rd, p.blockTime, crossIdOf);
  await Promise.all(
    d.assets.map(async (a) => {
      const c = a.cross.status === "ok" ? a.cross.value : null;
      const claimed = a.bids.filter((b) => b.bid.status === 3).map((b) => b.bid.id);
      if (!c || c.result.mode === MODE.NONE || claimed.length === 0) return;
      try {
        a.claims = { status: "ok", value: await claimedEvents(ADDR.cross, claimed, Number(c.clearAt), p) };
      } catch (e) {
        a.claims = { status: "failed", error: `Claimed events read failed: ${e instanceof Error ? e.message.split("\n")[0] : String(e)}` };
      }
    }),
  );
  return d;
}

// Footnotes: a section's numbers come from the contract its heading's marker names, at the page's block; a value read
// elsewhere (the floor, the preview's reserve, the roles, the wallet's balances) carries its own marker.
const SOURCES: LiveSource[] = [
  { n: SRC.cross, name: "The crosses, bids and lots", contract: "OpeningCross", address: ADDR.cross, reads: "crossOf, bitmapOf, tickBudget and tickBidCount (the book), lotCount, lotAt and previewLot, bidOf over the newest 512 bids and previewClaim, reopened, settleBuffer, tickBps and minBidBudget; Claimed events for claimed bids" },
  { n: SRC.registry, name: "The floor and the window", contract: "BandRegistry", address: ADDR.registry, reads: "the windows, firstBandFor (the floor is fixed from the window's first band) and isAsset" },
  { n: SRC.oracle, name: "The reserve in the preview", contract: "GapguardOracle", address: ADDR.oracle, reads: "quote(asset): the liquidation price once the feed has reopened" },
  { n: SRC.market, name: "The liquidation bonus in the reserve", contract: "GapguardMarket", address: ADDR.market, reads: "collateralConfig(asset): max liquidation bonus and decimals" },
  { n: SRC.usdc, name: "Your wallet", contract: "MockUSDC (Gapguard Test USDC)", address: ADDR.usdc, at: "the block shown beside your balances", reads: "balanceOf and allowance for the connected account; the ETH balance from the node" },
  { n: SRC.roles, name: "Wallet roles", contract: "F09 demo wallets", file: "deployments/wallets.robinhood-testnet.json", reads: "the role name of each project address; public addresses only" },
];

const MODE_PAST: Record<number, string> = {
  [MODE.PRO_RATA]: "The marginal tick filled pro rata",
  [MODE.BETWEEN]: "Demand above a tick bought everything",
  [MODE.EXACT]: "All demand at or above the reserve filled",
  [MODE.UNDER]: "Demand was short; everything bid filled at the reserve",
};

const MODE_WORDS: Record<number, string> = {
  [MODE.NO_SUPPLY]: "nothing to sell (no lots)",
  [MODE.NO_DEMAND]: "no bid at or above the reserve",
  [MODE.PRO_RATA]: "the marginal tick fills pro rata",
  [MODE.BETWEEN]: "demand above a tick buys everything",
  [MODE.EXACT]: "all demand at or above the reserve fills",
  [MODE.UNDER]: "demand is short; everything bid fills at the reserve",
  [MODE.EXPIRED]: "expired without a clear",
  [MODE.NOT_REOPENED]: "the feed had not reopened",
};

function termsOf(a: CrossAsset, d: CrossData): Terms | null {
  const dec = d.usdc.decimals.status === "ok" ? Number(d.usdc.decimals.value) : null;
  if (dec === null) return null;
  try {
    return crossTerms({
      cross: a.cross.status === "ok" ? a.cross.value : null,
      firstBand: a.firstBand.status === "ok" ? a.firstBand.value : null,
      config: a.config.status === "ok" ? a.config.value : null,
      tickBps: d.tickBps.status === "ok" ? d.tickBps.value : null,
      usdcDecimals: dec,
    });
  } catch {
    return null;
  }
}

function fillOf(r: Result, tick: number): "full" | "partial" | "out" {
  if (r.mode === MODE.PRO_RATA && r.proTick !== NONE && BigInt(tick) === r.proTick) return "partial";
  const fills = r.mode === MODE.PRO_RATA || r.mode === MODE.BETWEEN || r.mode === MODE.EXACT || r.mode === MODE.UNDER;
  return fills && tick >= r.fullFrom ? "full" : "out";
}

function Ladder({ a, tm, r, cleared, dec, sym }: { a: CrossAsset; tm: Terms; r: Result | null; cleared: boolean; dec: number; sym: string }) {
  const words = ladderWords(cleared);
  if (a.ticks.status !== "ok") return <R r={a.ticks} f={() => null} />;
  const rows = a.ticks.value;
  if (rows.length === 0) return <p className="note">No bids in the book.</p>;
  const max = rows.reduce((m, x) => (x.budget.status === "ok" && x.budget.value > m ? x.budget.value : m), 1n);
  return (
    <table className="tbl stack" aria-label={`${a.ticker} order book by price tick`}>
      <thead>
        <tr>
          <th className="r">Price (replayed USD)</th>
          <th style={{ width: "45%" }}>Budget at this price</th>
          <th className="r">Bids</th>
          {r && <th>{words.header}</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((x) => {
          const f = r ? fillOf(r, x.tick) : "out";
          const w = x.budget.status === "ok" ? Number((x.budget.value * 1000n) / max) / 10 : 0;
          return (
            <tr key={x.tick}>
              <td className="r num" title={usd8Exact(tickPrice(tm.floor, tm.tickSize, x.tick))}>
                {usd8(tickPrice(tm.floor, tm.tickSize, x.tick))}
                <div className="meta">{x.tick === 0 ? "floor" : `+${x.tick} ticks`}</div>
              </td>
              <td data-label="Budget">
                <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                  <span
                    aria-hidden="true"
                    style={{
                      display: "inline-block",
                      height: 10,
                      width: `${Math.max(1, w)}%`,
                      background: r && f === "full" ? "var(--ink)" : r && f === "partial" ? "var(--ink-2)" : "var(--ui)",
                    }}
                  />
                  <span className="num" style={{ whiteSpace: "nowrap" }}>
                    <R r={x.budget} f={(v) => <>{fixed(v, dec, 2)}<span className="meta"> {sym}</span></>} />
                  </span>
                </div>
              </td>
              <td data-label="Bids" className="r num"><R r={x.count} f={(v) => v.toString()} /></td>
              {r && <td data-label={words.header} className="muted">{words[f]}</td>}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const mapClaim = (m: NonNullable<CrossAsset["claims"]>, id: bigint) =>
  m.status === "ok" ? ({ status: "ok", value: m.value.get(id) } as const) : m;

function Outcome({ o, sold, usdc }: { o: ReturnType<typeof bidOutcome>; sold: (q: bigint) => string; usdc: (u: bigint) => string }) {
  if (o.kind === "none" || o.kind === "withdrawn") return <span className="muted">—</span>;
  if (o.kind === "failed")
    return (
      <span className="pill neg" title={o.error}>
        {o.error.startsWith("claimed on chain") ? "claimed · amounts not found" : "read failed"}
      </span>
    );
  const v = o.value;
  const what = `${v.collateral > 0n ? `filled ${sold(v.collateral)}` : "not filled"} · spent ${usdc(v.spent)} · refunded ${usdc(v.refund)}`;
  if (o.kind === "claimable") return <span className="num">{what} · <span className="muted">to claim (previewClaim on the cleared result)</span></span>;
  return (
    <span className="num">
      {what} · claimed in <TxHash hash={o.value.txHash} />
    </span>
  );
}

function clearedSentence(c: { result: Result; reserve: bigint; oraclePrice: bigint }, sold: (q: bigint) => string, money: (u: bigint) => string): string {
  const r = c.result;
  const m = MODE_NAME[r.mode];
  if (r.mode === MODE.NO_SUPPLY) return `Cleared ${m}: no position was enlisted at reopen, so there was nothing to sell.`;
  if (r.mode === MODE.EXPIRED) return `${m}: the cross ended without a clear.`;
  if (r.mode === MODE.NOT_REOPENED) return `${m}: the feed had not reopened by the clear, so nothing was sold (${sold(r.supply)} enlisted).`;
  if (r.mode === MODE.NO_DEMAND)
    return `Cleared ${m}: no bid at or above the reserve ${usd8(c.reserve)} (${PRICE_SRC}); ${sold(r.supply)} went back to the market for the fallback path.`;
  return `Cleared ${m} at ${usd8(r.price)}: sold ${sold(r.sold)} of ${sold(r.supply)} and raised ${money(r.raised)}; reserve ${usd8(c.reserve)} from the oracle price ${usd8(c.oraclePrice)} (${PRICE_SRC}). ${MODE_PAST[r.mode] ?? ""}.`;
}

function AssetCross({ a, d, tm, t, live }: { a: CrossAsset; d: CrossData; tm: Terms | null; t: number; live: boolean }) {
  const dec = d.usdc.decimals.status === "ok" ? Number(d.usdc.decimals.value) : 6;
  const sym = d.usdc.symbol.status === "ok" ? d.usdc.symbol.value : "gtUSDC";
  const c = a.cross.status === "ok" ? a.cross.value : null;
  const cleared = c !== null && c.result.mode !== MODE.NONE;
  const lots = a.lots.status === "ok" ? a.lots.value : [];
  const preview = useMemo(() => {
    if (!tm || cleared || !live || c === null || a.ticks.status !== "ok") return null;
    const ticks = a.ticks.value.flatMap((x) => (x.budget.status === "ok" ? [{ tick: x.tick, budget: x.budget.value }] : []));
    const seized = lots.flatMap((l) => (l.lot.status === "ok" ? [l.lot.value.seized] : []));
    const reopened = a.reopened.status === "ok" && a.reopened.value.ok;
    const liq = a.oracle.status === "ok" ? a.oracle.value.liquidationPrice : 0n;
    try {
      return previewClear({ terms: tm, usdcDecimals: dec, ticks, lots: seized, reopened, liquidationPrice: liq });
    } catch {
      return null;
    }
  }, [tm, cleared, live, c, a, lots, dec]);
  const r: Result | null = cleared ? (c!.result as unknown as Result) : preview ? preview.solved.result : null;
  const sold = (q: bigint) => tokenAmt(q, a.ticker, tm?.collateralDecimals ?? 18);

  return (
    <section className="panel" aria-labelledby={`x-${a.ticker}`} data-fn={SRC.cross}>
      <div className="panel-h">
        <h2 id={`x-${a.ticker}`}>
          {a.ticker} cross
          <Fn n={SRC.cross} />
        </h2>
        {a.cross.status === "ok" ? (
          cleared ? <span className="pill">cleared · {MODE_NAME[c!.result.mode]}</span> : <span className="pill pos">opened</span>
        ) : (
          <R r={a.cross} f={() => null} />
        )}
      </div>

      <dl className="kv mb-4">
        <dt>
          Floor (replayed USD){tm?.source === "first band" ? ", fixed when the cross opens" : ""}
          <Fn n={SRC.registry} />
        </dt>
        <dd>{tm ? <span title={usd8Exact(tm.floor)}>{usd8(tm.floor)}</span> : <span className="muted">no band yet</span>}</dd>
        <dt>Tick (USD)</dt>
        <dd>{tm ? usd8(tm.tickSize) : <span className="muted">—</span>}</dd>
        <dt>Supply (enlisted collateral)</dt>
        <dd>{c ? <span title={tokenExact(c.supply)}>{sold(c.supply)}</span> : <span className="muted">—</span>}</dd>
        <dt>Bids · min budget</dt>
        <dd>{c ? <span className="num">{booksLine(c, cleared)} · min {fixed(c.minBidBudget, dec, 2)} {sym}</span> : <span className="muted">—</span>}</dd>
        <dt>Feed reopened</dt>
        <dd><R r={a.reopened} f={(v) => (v.ok ? `yes, at ${utc(Number(v.updatedAt))}` : "not yet")} /></dd>
      </dl>

      {cleared ? (
        <p className="note mb-4">{clearedSentence(c! as never, sold, (u) => `${fixed(u, dec, 2)} ${sym}`)}</p>
      ) : preview && r ? (
        <p className="note mb-4">
          {r.mode === MODE.NO_SUPPLY ? (
            "If it cleared now: nothing to sell yet. Lots appear when positions are enlisted after the feed reopens."
          ) : r.mode === MODE.NO_DEMAND ? (
            `If it cleared now: no bid at or above the ${preview.reserveKnown ? `reserve ${usd8(preview.solved.reserve)} (${PRICE_SRC})` : "floor"}, so nothing would sell.`
          ) : (
            <>
              If it cleared now: {MODE_NAME[r.mode]} at <strong style={{ fontWeight: 600 }}>{usd8(r.price)}</strong> ({PRICE_SRC}), selling {sold(r.sold)} of{" "}
              {sold(r.supply)} for {fixed(r.raised, dec, 2)} {sym}. {MODE_WORDS[r.mode] ?? ""}.{" "}
              {preview.reserveKnown
                ? `Reserve ${usd8(preview.solved.reserve)} from the oracle's liquidation price.`
                : "The reserve is unknown until the feed reopens, so this preview uses the floor."}
            </>
          )}
          <Fn n={SRC.oracle} />
          <Fn n={SRC.market} />
        </p>
      ) : null}

      {tm && a.cross.status === "ok" ? <Ladder a={a} tm={tm} r={r} cleared={cleared} dec={dec} sym={sym} /> : null}

      {lots.length > 0 && (
        <div className="mt-5 scroll-x">
          <h3>Lots (positions enlisted at reopen)</h3>
          <table className="tbl stack">
            <thead>
              <tr>
                <th>
                  Borrower
                  <Fn n={SRC.roles} />
                </th>
                <th className="r">Debt repaid</th>
                <th className="r">Seized</th>
                <th className="r">Sold · proceeds · returned</th>
              </tr>
            </thead>
            <tbody>
              {lots.map((l, i) => (
                <tr key={i}>
                  <td><R r={l.lot} f={(v) => <Addr a={v.user} label={roleOf(v.user)} />} /></td>
                  <td data-label="Debt repaid" className="r num"><R r={l.lot} f={(v) => `${fixed(v.repay, dec, 2)} ${sym}`} /></td>
                  <td data-label="Seized" className="r num"><R r={l.lot} f={(v) => <span title={tokenExact(v.seized)}>{sold(v.seized)}</span>} /></td>
                  <td data-label="Sold · proceeds · returned" className="r num">
                    {cleared ? <R r={l.preview} f={(v) => `${sold(v.sold)} · ${fixed(v.proceeds, dec, 2)} ${sym} · ${sold(v.returned)}`} /> : <span className="muted">after the clear</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {a.bids.length > 0 && tm && (
        <div className="mt-5 scroll-x">
          <h3>Bids</h3>
          <table className="tbl stack lead2">
            <thead>
              <tr>
                <th>Bid</th>
                <th>
                  Bidder
                  <Fn n={SRC.roles} />
                </th>
                <th className="r">Price (replayed USD)</th>
                <th className="r">Budget ({sym})</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {a.bids.map(({ bid, preview: pv }) => (
                <Fragment key={bid.id.toString()}>
                <tr className={cleared && bid.status !== 2 ? "has-sub" : undefined}>
                  <td className="num">#{bid.id.toString()}</td>
                  <td><Addr a={bid.bidder} label={roleOf(bid.bidder)} /></td>
                  <td data-label="Price" className="r num">{usd8(tickPrice(tm.floor, tm.tickSize, bid.tick))}</td>
                  <td data-label="Budget" className="r num">{fixed(bid.budget, dec, 2)}</td>
                  <td>{["none", "active", "withdrawn", "claimed"][bid.status] ?? bid.status}</td>
                </tr>
                {cleared && bid.status !== 2 && (
                  <tr className="sub">
                    <td colSpan={5}>
                      <Outcome
                        o={bidOutcome({ status: bid.status, cleared, preview: pv, claim: bid.status === 3 ? (a.claims ? mapClaim(a.claims, bid.id) : undefined) : undefined })}
                        sold={sold}
                        usdc={(u) => `${fixed(u, dec, 2)} ${sym}`}
                      />
                    </td>
                  </tr>
                )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {c && !cleared && (
        <p className="meta mt-3">
          Bids close at clearAt {utc(Number(c.clearAt))}
          {Number(c.clearAt) > t ? ` (in ${duration(Number(c.clearAt) - t)})` : ""}; withdrawals close at resume {utc(Number(c.resumeAt))}.
        </p>
      )}
    </section>
  );
}

export function CrossView() {
  const s = usePoll(load, 15_000);
  const now = useNow();
  const d = s.last?.data;
  // chain time: the read block's time carried forward on the visitor's clock
  const t = s.last ? s.last.blockTime + Math.max(0, now - Math.floor(s.last.readAt / 1000)) : now;
  const ws: Window[] = d?.windows.status === "ok" ? d.windows.value : [];
  const terms: Record<string, Terms | null> = d ? Object.fromEntries(d.assets.map((a) => [a.ticker, termsOf(a, d)])) : {};
  const settle = d?.settleBuffer.status === "ok" ? Number(d.settleBuffer.value) : null;
  const sub = !d
    ? "Reading the OpeningCross on Robinhood Chain testnet…"
    : !d.shown
      ? "No demo window has been scheduled yet, so there is no cross to show."
      : d.shown.current
        ? `Window ${d.shown.window.closureId}: ${settle !== null && t < clearAtOf(d.shown.window, settle) ? `bids are accepted until clearAt, ${utc(clearAtOf(d.shown.window, settle))}` : "bidding has closed"}.`
        : `No demo window is running. Showing the crosses of the last window, ${d.shown.window.closureId}.`;
  return (
    <>
      <Masthead current="/cross/" />
      <main className="column wide">
        <PageTitle title="Opening cross" sub={sub}>
          <Freshness s={s} refresh={s.refresh} polling />
        </PageTitle>
        {!d ? (
          <section className="panel">
            <Skeleton w={600} h={160} />
          </section>
        ) : (
          <>
            {d.assets.map((a) => (
              <AssetCross key={a.asset} a={a} d={d} tm={terms[a.ticker]} t={t} live={!!d.shown?.current} />
            ))}
            <BidForm data={d} terms={terms} t={t} windows={ws} onSent={s.refresh} />
            {d.bidsScanned && (
              <p className="meta mt-4">
                Bids read: ids {d.bidsScanned.from.toString()}–{d.bidsScanned.to.toString()} (the newest 512), kept when they belong to this window&apos;s crosses.
              </p>
            )}
          </>
        )}
        <LiveSources items={SOURCES} block={s.last ? BigInt(s.last.block) : null} />
      </main>
    </>
  );
}
