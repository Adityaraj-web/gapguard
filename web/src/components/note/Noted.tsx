// A block with its margin note: the content, and beside it (≥ 1024 px) or under it (phones) where its numbers come
// from. The note is an <aside> labelled "Source", so it is announced as such and never read as part of the value.
export function Noted({ children, note, className = "" }: { children: React.ReactNode; note: React.ReactNode; className?: string }) {
  return (
    <div className={`noted ${className}`}>
      <div className="noted-main">{children}</div>
      <aside className="mn" aria-label="Source">
        <span className="mn-h">Source</span> {note}
      </aside>
    </div>
  );
}

/** The one hatch every series mark uses (Gapguard), defined once per page; inline SVGs in the same document share it. */
export const HATCH = "gg-hatch-ink";
export function HatchDefs() {
  return (
    <svg width="0" height="0" aria-hidden="true" focusable="false" style={{ position: "absolute" }}>
      <defs>
        <pattern id={HATCH} width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="1.5" height="4" fill="var(--ink-2)" />
        </pattern>
      </defs>
    </svg>
  );
}

/** Status quo is solid, Gapguard hatched: the pair's identity never rests on colour. */
export function Swatch({ kind, size = 14 }: { kind: "sq" | "gg"; size?: number }) {
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true" focusable="false" className="swatch">
      {kind === "sq" ? (
        <rect width={size} height={size} fill="var(--ink-2)" />
      ) : (
        <rect x="0.5" y="0.5" width={size - 1} height={size - 1} fill={`url(#${HATCH})`} stroke="var(--ink-2)" strokeWidth="1" />
      )}
    </svg>
  );
}

/** A tag as ruled text: a square 1 px rectangle in the UI border colour, no fill, no pill. */
export function Tag({ children }: { children: React.ReactNode }) {
  return <span className="tag">{children}</span>;
}

/** Hashes, run ids and commits: the only text set in Source Code Pro. Shortened to n characters; the full value goes in
 *  the title only with `full` (values already on the owner-reviewed hex allowlist, test/out/hex-allowlist.json). */
export function Hash({ v, n, full = false }: { v: string; n?: number; full?: boolean }) {
  return (
    <span className="hash" title={n && full ? v : undefined}>
      {n ? `${v.slice(0, n)}…` : v}
    </span>
  );
}
