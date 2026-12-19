"use client";
import { usePoll, useNow } from "@/hooks/usePoll";
import { Freshness, LiveSources, PageTitle, R, Skeleton, Dash, TxHash, PRICE_SRC, type LiveSource } from "@/components/Live";
import { Fn } from "@/components/Num";
import { Masthead } from "@/components/note/Masthead";
import { GapStrip } from "@/components/note/GapStrip";
import { windowStrip } from "@/lib/gapstrip";
import { BandFigure } from "@/components/BandFigure";
import { loadWeekend, BAND_MODE, PHASE_NAME, checkpointName, tickerOf, ADDR, type Band, type Quote, type WeekendData } from "@/lib/reads";
import { bandHistory, type BandEvent, type Pinned } from "@/lib/chain";
import { phaseAt, nextBoundary, boundaries, type Window } from "@/lib/schedule";
import { duration, et, intGroup, ratio1, usd8, usd8Exact, utc } from "@/lib/format";
import { failed, type Read } from "@/lib/state";
import type { Reader } from "@/lib/reads";
import { RISK_NAME } from "@/lib/position";


type History = { fromBlock: bigint; toBlock: bigint; events: BandEvent[] };
// History is re-read only when a band changed or the shown window changed (be polite to the public RPC).
const histCache = new Map<string, History>();

// Footnotes: every number in a section comes from the contract its heading's marker names, at the page's block.
const SRC = { registry: 1, oracle: 2, cross: 3, shadow: 4 } as const;
const SOURCES: LiveSource[] = [
  { n: SRC.registry, name: "Windows and bands", contract: "BandRegistry", address: ADDR.registry, reads: "windowCount and windowAt (the schedule), bandFor, firstBandFor and maxBandAge at the page's block; BandUpdated logs over the shown window's blocks" },
  { n: SRC.oracle, name: "Oracle prices and risk", contract: "GapguardOracle", address: ADDR.oracle, reads: "quote(asset): phase, price, borrow and liquidation prices, risk level, staleness" },
  { n: SRC.cross, name: "When bids close", contract: "OpeningCross", address: ADDR.cross, reads: "settleBuffer (clearAt = crossEndsAt − settleBuffer)" },
  { n: SRC.shadow, name: "The shadow registry", contract: "ShadowBandRegistry (a BandRegistry)", address: ADDR.shadow, reads: "its windows and bandFor for the 7 Base tickers" },
];

interface WeekendPage extends WeekendData {
  history: Read<History> | null;
}

async function load(rd: Reader, p: Pinned): Promise<WeekendPage> {
  const d = await loadWeekend(rd, p.blockTime);
  if (!d.shown) return { ...d, history: null };
  const stamp = d.assets.map((a) => (a.band.status === "ok" ? a.band.value.updatedAt : 0n)).join(",");
  const key = `${d.shown.window.closureId}:${stamp}:${d.shown.current ? "live" : "ended"}`;
  const hit = histCache.get(key);
  if (hit) return { ...d, history: { status: "ok", value: hit } };
  try {
    const h = await bandHistory(ADDR.registry, d.shown.window, p);
    histCache.set(key, h);
    return { ...d, history: { status: "ok", value: h } };
  } catch (e) {
    return { ...d, history: failed(e) };
  }
}

const when = (t: number) => (
  <>
    <span className="num">{utc(t)}</span>
    <span className="meta"> · {et(t)}</span>
  </>
);

const bandWidth = (b: Band) => `${ratio1(b.hi - b.lo, b.anchor)} of anchor`;

function AssetBand({ ticker, band, firstBand, quote, now, maxAge, live }: {
  live: boolean;
  ticker: string;
  band: Read<Band>;
  firstBand: Read<Band>;
  quote: Read<Quote>;
  now: number;
  maxAge: Read<bigint>;
}) {
  const q = quote.status === "ok" ? quote.value : null;
  return (
    <section className="panel" aria-labelledby={`band-${ticker}`} data-fn={SRC.registry}>
      <div className="panel-h">
        <h2 id={`band-${ticker}`}>
          {ticker} <span className="meta">faucet test token</span>
        </h2>
        <R r={band} f={(b) => <span className="pill">{BAND_MODE[b.mode] ?? b.mode} · {checkpointName(b.checkpoint)} · {b.signalUsed ? "signal band" : "fallback band"}</span>} />
      </div>
      {band.status === "ok" ? (
        <>
          <h3>
            Band at the {checkpointName(band.value.checkpoint)} checkpoint ({PRICE_SRC})
            <Fn n={SRC.registry} />
          </h3>
          <BandFigure lo={band.value.lo} hi={band.value.hi} anchor={band.value.anchor} fallbackLo={band.value.fallbackLo} price={q ? q.price : null} priceLabel="oracle price" />
          <p className="meta mt-1 mb-4">Hatched: the band [lo, hi]. Dot: the oracle&apos;s price now{q ? `, ${usd8(q.price)}` : ""}. Solid tick: the anchor; dashed: the fallback floor.</p>
        </>
      ) : (
        <>
          <h3>
            Band
            <Fn n={SRC.registry} />
          </h3>
          <p className="note mb-4">
            <R r={band} f={() => null} />
          </p>
        </>
      )}
      <div>
        <dl className="kv">
          <dt>Anchor, last close (replayed USD)</dt>
          <dd><R r={band} f={(b) => <data value={b.anchor.toString()} title={usd8Exact(b.anchor)}>{usd8(b.anchor)}</data>} /></dd>
          <dt>Band lo – hi (replayed USD)</dt>
          <dd><R r={band} f={(b) => <span title={`${usd8Exact(b.lo)} – ${usd8Exact(b.hi)}`}>{usd8(b.lo)} – {usd8(b.hi)}</span>} /></dd>
          <dt>Width</dt>
          <dd><R r={band} f={bandWidth} /></dd>
          <dt>Fallback floor (replayed USD)</dt>
          <dd><R r={band} f={(b) => <span title={usd8Exact(b.fallbackLo)}>{usd8(b.fallbackLo)}</span>} /></dd>
          <dt>Band age</dt>
          <dd>
            <R
              r={band}
              f={(b) => {
                const age = now - Number(b.updatedAt);
                const stale = live && maxAge.status === "ok" && age > Number(maxAge.value);
                return (
                  <span title={utc(Number(b.updatedAt))}>
                    {duration(Math.max(0, age))}
                    {stale ? <span className="pill warn ml-2">older than maxBandAge</span> : null}
                  </span>
                );
              }}
            />
          </dd>
          <dt>First band of the window</dt>
          <dd><R r={firstBand} f={(b) => <span className="num">{utc(Number(b.updatedAt))}</span>} /></dd>
        </dl>
        <h3>
          Oracle
          <Fn n={SRC.oracle} />
        </h3>
        <dl className="kv">
          <dt>Oracle phase</dt>
          <dd><R r={quote} f={(v) => PHASE_NAME[v.phase] ?? v.phase} /></dd>
          <dt>Oracle price (replayed USD)</dt>
          <dd><R r={quote} f={(v) => <span title={usd8Exact(v.price)}>{usd8(v.price)}</span>} /></dd>
          <dt>Borrow price, new loans (replayed USD)</dt>
          <dd><R r={quote} f={(v) => <span title={usd8Exact(v.borrowPrice)}>{usd8(v.borrowPrice)}</span>} /></dd>
          <dt>Liquidation price (replayed USD)</dt>
          <dd><R r={quote} f={(v) => <span title={usd8Exact(v.liquidationPrice)}>{usd8(v.liquidationPrice)}</span>} /></dd>
          <dt>Risk level</dt>
          <dd><R r={quote} f={(v) => (v.riskLevel === 0 ? "NORMAL" : <span className="pill warn">{RISK_NAME[v.riskLevel] ?? v.riskLevel}</span>)} /></dd>
          <dt>Band stale</dt>
          <dd><R r={quote} f={(v) => (v.stale ? <span className="pill warn">stale</span> : "no")} /></dd>
        </dl>
      </div>
    </section>
  );
}

function Schedule({ ws, shown, t, now, settle }: { ws: Window[]; shown: WeekendData["shown"]; t: number; now: number; settle: number | null }) {
  const nb = settle === null ? null : nextBoundary(ws, settle, now);
  return (
    <section className="panel" aria-labelledby="sched" data-fn={SRC.registry}>
      <div className="panel-h">
        <h2 id="sched">
          Window {shown ? <span className="num">{shown.window.closureId.toString()}</span> : null}
          <Fn n={SRC.registry} />
        </h2>
        {nb && (
          <span className="meta">
            {nb.name === "freeze" && nb.closureId !== undefined && nb.closureId !== shown?.window.closureId ? `next window ${nb.closureId} freezes` : `${nb.name}`} in{" "}
            <span className="num" style={{ color: "var(--ink)" }}>{duration(nb.t - now)}</span> (your clock)
          </span>
        )}
      </div>
      {shown && settle === null ? (
        <p className="note neg">OpeningCross.settleBuffer could not be read, so clearAt is unknown.</p>
      ) : shown && settle !== null ? (
        <table className="tbl">
          <thead>
            <tr>
              <th>Boundary</th>
              <th>Time</th>
              <th className="r">State at the read block</th>
            </tr>
          </thead>
          <tbody>
            {boundaries(shown.window, settle).map((b) => (
              <tr key={b.name}>
                <td>
                  {{ freeze: "Freeze (oracle stops)", resume: "Resume (feed reopens)", clearAt: "clearAt (bids close)", crossEndsAt: "Cross ends" }[b.name]}
                  {b.name === "clearAt" && <Fn n={SRC.cross} />}
                </td>
                <td>{when(b.t)}</td>
                <td className="r muted">{b.t <= t ? "passed" : `in ${duration(b.t - t)}`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="note">No demo window has ever been scheduled on the BandRegistry.</p>
      )}
      <p className="meta mt-3 mb-0">
        {ws.length} window{ws.length === 1 ? "" : "s"} on the registry
        {ws.length ? ` (${ws[0].closureId} … ${ws.at(-1)!.closureId})` : ""}{settle !== null ? `. clearAt = crossEndsAt − ${settle} s (OpeningCross.settleBuffer).` : "."}
      </p>
    </section>
  );
}

function History({ h, shown }: { h: Read<History> | null; shown: WeekendData["shown"] }) {
  if (!shown || !h) return null;
  return (
    <section className="panel" aria-labelledby="hist" data-fn={SRC.registry}>
      <div className="panel-h">
        <h2 id="hist">
          Band updates in window {shown.window.closureId.toString()}
          <Fn n={SRC.registry} />
        </h2>
        {h.status === "ok" && (
          <span className="meta">
            BandUpdated logs, blocks {intGroup(h.value.fromBlock)}–{intGroup(h.value.toBlock)}
          </span>
        )}
      </div>
      <R
        r={h}
        f={(v) =>
          v.events.length === 0 ? (
            <p className="note">No band was reported in this window.</p>
          ) : (
            <div className="scroll-x">
              <table className="tbl stack">
                <thead>
                  <tr>
                    <th>Block</th>
                    <th>Asset</th>
                    <th>Checkpoint</th>
                    <th>Mode</th>
                    <th className="r">Anchor (replayed USD)</th>
                    <th className="r">lo</th>
                    <th className="r">hi</th>
                    <th>Source</th>
                    <th className="r">Tx</th>
                  </tr>
                </thead>
                <tbody>
                  {v.events.map((e) => (
                    <tr key={`${e.txHash}-${e.asset}`}>
                      <td className="num">{intGroup(e.blockNumber)}</td>
                      <td>{tickerOf(e.asset) ?? e.asset.slice(0, 10)}</td>
                      <td>{checkpointName(e.checkpoint)}</td>
                      <td>{BAND_MODE[e.mode] ?? e.mode}</td>
                      <td data-label="anchor" className="r num" title={usd8Exact(e.anchor)}>{usd8(e.anchor)}</td>
                      <td data-label="lo" className="r num" title={usd8Exact(e.lo)}>{usd8(e.lo)}</td>
                      <td data-label="hi" className="r num" title={usd8Exact(e.hi)}>{usd8(e.hi)}</td>
                      <td className="muted">{e.signalUsed ? "signal" : "fallback"}</td>
                      <td className="r"><TxHash hash={e.txHash} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      />
    </section>
  );
}

function Shadow({ d }: { d: WeekendData["shadow"] }) {
  const w = d.shown?.current ? d.shown.window : d.next;
  return (
    <section className="panel" aria-labelledby="shadow" data-fn={SRC.shadow}>
      <div className="panel-h">
        <h2 id="shadow">
          Shadow registry · 7 Base tickers
          <Fn n={SRC.shadow} />
        </h2>
        <span className="meta">real NYSE closures; the CRE workflow logs only, so no band is expected yet</span>
      </div>
      <dl className="kv mb-4">
        <dt>{d.shown?.current ? "Current window" : "Next window"}</dt>
        <dd>{w ? <span className="num">{w.closureId.toString()} · {utc(w.freezeStart)} → {utc(w.crossEndsAt)}</span> : <R r={d.windows} f={() => <Dash />} />}</dd>
      </dl>
      <div className="scroll-x">
        <table className="tbl">
          <thead>
            <tr>
              <th>Ticker</th>
              <th>Band for this window (replayed USD)</th>
            </tr>
          </thead>
          <tbody>
            {d.bands.map((b) => (
              <tr key={b.asset}>
                <td style={{ fontWeight: 600 }}>{b.ticker}</td>
                <td>
                  <R r={b.band} f={(v) => <span className="num">{usd8(v.lo)} – {usd8(v.hi)} · {checkpointName(v.checkpoint)}</span>} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function WeekendView() {
  const s = usePoll(load, 15_000);
  const now = useNow();
  const d = s.last?.data;
  const t = s.last?.blockTime ?? now;
  const ws = d?.windows.status === "ok" ? d.windows.value : [];
  const phase = d ? phaseAt(ws, t) : null;
  const sub = !d
    ? "Reading the BandRegistry and the oracle on Robinhood Chain testnet…"
    : d.windows.status === "failed"
      ? "The registry could not be read, so the phase is unknown."
      : !d.shown
        ? "No demo window has been scheduled yet."
        : d.shown.current
          ? `Window ${d.shown.window.closureId} is ${phase}: the equity feeds are ${phase === "FROZEN" ? "frozen, and new borrowing is priced from the band" : "reopening; the opening cross settles enlisted positions"}.`
          : `No demo window is running; the oracle is ${phase}. Showing the last window, ${d.shown.window.closureId}, which ended ${utc(d.shown.window.crossEndsAt)}.`;
  const settle = d?.settleBuffer.status === "ok" ? Number(d.settleBuffer.value) : null;
  const strip = d?.shown ? <GapStrip model={windowStrip(d.shown.window, settle, t, d.shown.current)} /> : undefined;
  return (
    <>
      <Masthead current="/weekend/" strip={strip} />
      <main className="column wide">
        <PageTitle title="Weekend" sub={sub}>
          <Freshness s={s} refresh={s.refresh} polling />
        </PageTitle>
        {!d ? (
          <>
            {["TSLA", "AMZN"].map((k) => (
              <section key={k} className="panel">
                <h2>{k}</h2>
                <div className="mt-4"><Skeleton w={420} h={54} /></div>
                <div className="mt-4"><Skeleton w={260} /></div>
              </section>
            ))}
          </>
        ) : (
          <>
            {d.assets.map((a) => (
              <AssetBand key={a.asset} ticker={a.ticker} band={a.band} firstBand={a.firstBand} quote={a.quote} now={t} maxAge={d.maxBandAge} live={!!d.shown?.current} />
            ))}
            <Schedule ws={ws} shown={d.shown} t={t} now={now} settle={settle} />
            <History h={d.history} shown={d.shown} />
            <Shadow d={d.shadow} />
          </>
        )}
        <LiveSources items={SOURCES} block={s.last ? BigInt(s.last.block) : null} />
      </main>
    </>
  );
}
