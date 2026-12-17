// The band on its price axis: [lo, hi] as a tinted span, the anchor as an ink tick, fallbackLo as a grey tick, the
// oracle's current price as a dot. All positions from bigint prices (8 decimals); labels carry the exact values.
import { usd8, usd8Exact } from "@/lib/format";

export interface BandFigureProps {
  lo: bigint;
  hi: bigint;
  anchor: bigint;
  fallbackLo: bigint;
  price: bigint | null; // the oracle's price, if read
  priceLabel: string;
}

export function BandFigure(p: BandFigureProps) {
  const vals = [p.lo, p.hi, p.anchor, p.fallbackLo, ...(p.price !== null ? [p.price] : [])];
  let min = vals.reduce((a, b) => (b < a ? b : a));
  let max = vals.reduce((a, b) => (b > a ? b : a));
  const pad = (max - min) / 8n + 1n;
  min -= pad;
  max += pad;
  const W = 560;
  const x = (v: bigint) => 12 + Number(((v - min) * 10_000n) / (max - min)) * ((W - 24) / 10_000);
  const desc = `Band from ${usd8(p.lo)} to ${usd8(p.hi)} around the anchor ${usd8(p.anchor)}; fallback floor ${usd8(p.fallbackLo)}${
    p.price !== null ? `; ${p.priceLabel} ${usd8(p.price)}` : ""
  }.`;
  return (
    <svg viewBox={`0 0 ${W} 74`} width="100%" role="img" aria-label={desc} style={{ display: "block", maxWidth: W }}>
      <title>{desc}</title>
      <line x1="12" x2={W - 12} y1="34" y2="34" stroke="var(--border)" strokeWidth="1" />
      <rect x={x(p.lo)} y="24" width={Math.max(2, x(p.hi) - x(p.lo))} height="20" fill="var(--accent-tint)" />
      <rect x={x(p.lo)} y="24" width="2" height="20" fill="var(--accent)" />
      <rect x={x(p.hi) - 2} y="24" width="2" height="20" fill="var(--accent)" />
      <line x1={x(p.fallbackLo)} x2={x(p.fallbackLo)} y1="18" y2="50" stroke="var(--muted)" strokeWidth="1" strokeDasharray="3 2" />
      <line x1={x(p.anchor)} x2={x(p.anchor)} y1="16" y2="52" stroke="var(--text)" strokeWidth="1.5" />
      {p.price !== null && <circle cx={x(p.price)} cy="34" r="4.5" fill="var(--text)" stroke="var(--surface)" strokeWidth="1.5" />}
      <text x={x(p.anchor)} y="11" textAnchor="middle" fontSize="11" fill="var(--text)">
        anchor
      </text>
      <text x={x(p.fallbackLo)} y="11" textAnchor={x(p.fallbackLo) < 60 ? "start" : "middle"} fontSize="11" fill="var(--muted)">
        fallback floor
      </text>
      <text x={x(p.lo)} y="66" textAnchor="start" fontSize="11" fill="var(--muted)">
        <tspan>lo {usd8(p.lo)}</tspan>
        <title>{usd8Exact(p.lo)}</title>
      </text>
      <text x={x(p.hi)} y="66" textAnchor="end" fontSize="11" fill="var(--muted)">
        <tspan>hi {usd8(p.hi)}</tspan>
        <title>{usd8Exact(p.hi)}</title>
      </text>
    </svg>
  );
}
