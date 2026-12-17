"use client";
// Shared pieces for the live pages: the freshness line (every value on a page was read at one block), a value
// renderer that keeps ok / absent / failed visibly apart, and the loading skeleton.
import type { ReactNode } from "react";
import type { PollerState } from "@/lib/poller";
import type { Read } from "@/lib/state";
import { intGroup, utc } from "@/lib/format";
import { useState } from "react";
import { addressUrl, txUrl } from "@/config/chain";

const hms = (ms: number) => new Date(ms).toISOString().slice(11, 19) + " UTC";

export function Freshness({ s, refresh, polling }: { s: PollerState<unknown>; refresh: () => void; polling: boolean }) {
  const last = s.last;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <p className="meta m-0" aria-live="polite">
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
      <button type="button" className="btn" onClick={refresh} disabled={s.inFlight} style={{ height: 28 }}>
        Refresh
      </button>
      {s.failure && (
        <p className="pill neg m-0" role="status">
          Refresh failed at {hms(s.failure.at)}: {s.failure.message.slice(0, 120)}
          {last ? " · values below are from the last good read" : ""}
        </p>
      )}
      {s.backoffUntil > 0 && <p className="meta m-0">Rate limited by the public RPC; next refresh after {hms(s.backoffUntil)}.</p>}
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
      <a href={addressUrl(a)} className="mono" title={a}>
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
    <div className="mb-6">
      <h1 style={{ fontSize: 24, lineHeight: "32px", fontWeight: 600, margin: 0 }}>{title}</h1>
      <p className="muted mt-1 mb-3" style={{ maxWidth: 820 }}>
        {sub}
      </p>
      {children}
    </div>
  );
}

/** A transaction hash: shortened text linked to the explorer, the full hash in its title, and a copy button. */
export function TxHash({ hash }: { hash: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span style={{ whiteSpace: "nowrap" }}>
      <a href={txUrl(hash)} className="mono" title={hash}>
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
