"use client";
// Shared pieces for the live pages: the freshness line (every value on a page was read at one block), a value
// renderer that keeps ok / absent / failed visibly apart, the loading skeleton, and the page's Sources: each footnote
// marker on a section heading points at the contract its numbers were read from, at the block the page shows.
import type { ReactNode } from "react";
import type { PollerState } from "@/lib/poller";
import type { Read } from "@/lib/state";
import { intGroup, utc } from "@/lib/format";
import { useState } from "react";
import { addressUrl, txUrl, CHAIN_ID, REPO_URL } from "@/config/chain";

const hms = (ms: number) => new Date(ms).toISOString().slice(11, 19) + " UTC";

export function Freshness({ s, refresh, polling }: { s: PollerState<unknown>; refresh: () => void; polling: boolean }) {
  const last = s.last;
  return (
    <div className="fresh">
      <p className="meta" aria-live="polite">
        {last ? (
          <>
            Read at block <span className="num">{intGroup(last.block)}</span> · block time {utc(last.blockTime)} (latest, not
            final){polling ? " · refreshes every 15 s" : ""}
            {s.inFlight ? " · refreshing…" : ""}
          </>
        ) : s.inFlight ? (
          "Reading the chain…"
        ) : (
          "No successful read yet."
        )}
      </p>
      <button type="button" className="btn small" onClick={refresh} disabled={s.inFlight}>
        Refresh
      </button>
      {s.failure && (
        <p className="pill neg" role="status">
          Refresh failed at {hms(s.failure.at)}: {s.failure.message.slice(0, 120)}
          {last ? " · values below are from the last good read" : ""}
        </p>
      )}
      {s.backoffUntil > 0 && <p className="meta">Rate limited by the public RPC; next refresh after {hms(s.backoffUntil)}.</p>}
    </div>
  );
}

/** Render a Read<T>: the value, a plain absent reason, or a failed read (never a placeholder that looks like data). */
export function R<T>({ r, f }: { r: Read<T>; f: (v: T) => ReactNode }) {
  if (r.status === "ok") return <>{f(r.value)}</>;
  if (r.status === "absent") return <span className="muted">{r.reason}</span>;
  return (
    <span className="pill neg" title={r.error}>
      read failed
    </span>
  );
}

export const Dash = () => <span className="muted" aria-label="none">—</span>;

export function Addr({ a, label }: { a: string; label?: string | null }) {
  return (
    <span style={{ whiteSpace: "nowrap" }}>
      {label ? <span style={{ fontWeight: 600 }}>{label} </span> : null}
      <a href={addressUrl(a)} className="hash" title={a}>
        {a.slice(0, 6)}…{a.slice(-4)}
      </a>
    </span>
  );
}

export function Skeleton({ w = 80, h = 14 }: { w?: number; h?: number }) {
  return <span className="skel" style={{ width: w, height: h }} aria-hidden="true" />;
}

export function PageTitle({ title, sub, children }: { title: string; sub: ReactNode; children?: ReactNode }) {
  return (
    <div className="page-title">
      <h1>{title}</h1>
      <p className="sub">{sub}</p>
      {children}
    </div>
  );
}

/** One entry of a live page's Sources: a plain name, the contract and the block, and the details collapsed. */
export interface LiveSource {
  n: number;
  name: string;
  contract: string;
  address?: string;
  /** For a file rather than a contract: its repo path. */
  file?: string;
  reads: string;
  /** Read at its own block rather than the page's: says where that block is shown. */
  at?: string;
}

export function LiveSources({ items, block }: { items: LiveSource[]; block: bigint | null }) {
  return (
    <section className="panel" aria-labelledby="sources">
      <h2 id="sources">Sources</h2>
      <ol className="sources">
        {items.map((x) => (
          <li key={x.n} id={`src-${x.n}`}>
            <span className="src-name">{x.name}.</span>{" "}
            {x.address ? (
              <>
                {x.contract}, read at{" "}
                {x.at ? (
                  x.at
                ) : block !== null ? (
                  <>
                    block <span className="num">{intGroup(block)}</span>
                  </>
                ) : (
                  "the block shown above"
                )}{" "}
                · <a href={addressUrl(x.address)}>the contract on the explorer</a>
              </>
            ) : (
              <>
                {x.contract} · <a href={`${REPO_URL}/blob/main/${x.file}`}>{x.file!.split("/").pop()} on GitHub</a>
              </>
            )}
            <details>
              <summary>Verification details</summary>
              <dl>
                {x.address ? (
                  <>
                    <dt>Address</dt>
                    <dd className="hash">{x.address}</dd>
                    <dt>Chain</dt>
                    <dd>Robinhood Chain testnet, {CHAIN_ID}</dd>
                  </>
                ) : (
                  <>
                    <dt>File</dt>
                    <dd>{x.file}</dd>
                  </>
                )}
                <dt>Read</dt>
                <dd>{x.reads}</dd>
              </dl>
            </details>
          </li>
        ))}
      </ol>
    </section>
  );
}

/** A transaction hash: shortened text linked to the explorer, the full hash in its title, and a copy button. */
export function TxHash({ hash }: { hash: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span style={{ whiteSpace: "nowrap" }}>
      <a href={txUrl(hash)} className="hash" title={hash}>
        {hash.slice(0, 10)}…{hash.slice(-6)}
      </a>
      <button
        type="button"
        className="copy"
        aria-label={`Copy transaction hash ${hash}`}
        onClick={() => {
          navigator.clipboard?.writeText(hash).then(
            () => {
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            },
            () => setCopied(false),
          );
        }}
      >
        {copied ? "copied" : "copy"}
      </button>
    </span>
  );
}

/** Testnet prices are replayed scenario prices in USD (F09 label). */
export const PRICE_SRC = "replayed price, USD";
