// The band on its price axis: [lo, hi] hatched in the accent (a weekend band: frozen-state colour), the anchor as an
// ink tick, fallbackLo as a dashed tick, the oracle's current price as a dot. All positions from bigint prices
// (8 decimals); labels carry the exact values. Text takes the page's micro size from CSS (.band-fig).
import { useId } from "react";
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
  const hatch = `gg-band-${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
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
    <svg className="band-fig" viewBox={`0 0 ${W} 78`} width="100%" role="img" aria-label={desc} style={{ display: "block", maxWidth: W }}>
      <title>{desc}</title>
      <defs>
        <pattern id={hatch} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="2" height="6" fill="var(--accent)" />
        </pattern>
      </defs>
      <rect x="12" y="34" width={W - 24} height="1.5" fill="var(--ink)" />
      <rect x={x(p.lo)} y="24" width={Math.max(2, x(p.hi) - x(p.lo))} height="20" fill={`url(#${hatch})`} />
      <rect x={x(p.lo)} y="22" width="1.5" height="24" fill="var(--accent)" />
      <rect x={x(p.hi) - 1.5} y="22" width="1.5" height="24" fill="var(--accent)" />
      <line x1={x(p.fallbackLo)} x2={x(p.fallbackLo)} y1="18" y2="50" stroke="var(--ink-2)" strokeWidth="1" strokeDasharray="3 2" />
      <line x1={x(p.anchor)} x2={x(p.anchor)} y1="16" y2="52" stroke="var(--ink)" strokeWidth="1.5" />
      {p.price !== null && <circle cx={x(p.price)} cy="34" r="5" fill="var(--ink)" stroke="var(--ground)" strokeWidth="2" />}
      <text className="ink" x={x(p.anchor)} y="11" textAnchor="middle">
        anchor
      </text>
      <text x={x(p.fallbackLo)} y="11" textAnchor={x(p.fallbackLo) < 60 ? "start" : "middle"}>
        fallback floor
      </text>
      <text x={x(p.lo)} y="70" textAnchor="start">
        <tspan>lo {usd8(p.lo)}</tspan>
        <title>{usd8Exact(p.lo)}</title>
      </text>
      <text x={x(p.hi)} y="70" textAnchor="end">
        <tspan>hi {usd8(p.hi)}</tspan>
        <title>{usd8Exact(p.hi)}</title>
      </text>
    </svg>
  );
}
