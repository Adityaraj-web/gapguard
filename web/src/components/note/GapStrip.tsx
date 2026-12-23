// The masthead's rule: a weekend gap drawn to scale (lib/gapstrip.ts). The freeze is hatched in the accent; the ticks
// are ink. Bars are SVG in user units = CSS pixels with percentage x, so the hatch keeps its angle at every width;
// labels are HTML placed at the same percentages. Every page draws the typical weekend in ET (F02's checkpoints); on
// /weekend the strip is the real demo window in UTC, labelled as such, with the chain's time now as a dashed tick.
// Below 1100 px only the first and last ticks are labelled; phones show the freeze line only (the full text is the
// strip's accessible name). Plain markup, so the client /weekend view can render it.
import { weekendStrip, type StripModel } from "@/lib/gapstrip";

const p = (x: number) => `${x.toFixed(3)}%`;

/** `id` keeps the hatch unique where a page draws a second strip; `current` names the mark drawn filled, over its circle, with its name. */
export function GapStrip({ model = weekendStrip(), id = "gg-hatch-strip", current }: { model?: StripModel; id?: string; current?: string }) {
  const m = model;
  return (
    <div className="strip" role="img" aria-label={m.desc}>
      <p className="strip-freeze" style={{ left: p((m.band.from + m.band.to) / 2) }} aria-hidden="true">
        {m.bandLabel}
      </p>
      <svg className="strip-bar" width="100%" height="22" aria-hidden="true" focusable="false">
        <defs>
          <pattern id={id} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="2" height="6" fill="var(--accent)" />
          </pattern>
        </defs>
        <rect x={p(m.band.from)} y="4" width={p(m.band.to - m.band.from)} height="12" fill={`url(#${id})`} />
        <rect x="0" y="15.25" width="100%" height="1.5" fill="var(--ink)" />
        {m.ticks.map((t) => (
          <rect key={t.name} x={p(t.at)} y="0" width="1.5" height="22" fill="var(--ink)" transform="translate(-0.75 0)" />
        ))}
        {m.marks?.map((k) => <circle key={k.name} cx={p(k.at)} cy="16" r="4" fill="var(--ground)" stroke="var(--ink)" strokeWidth="1.5" />)}
        {m.marks?.filter((k) => k.name === current).map((k) => (
          <g key={k.name} className="strip-current">
            <circle cx={p(k.at)} cy="16" r="10" fill="var(--ink)" stroke="var(--ground)" strokeWidth="1.5" />
            <text x={p(k.at)} y="20" textAnchor="middle" fill="var(--ground)" className="strip-n">
              {k.name}
            </text>
          </g>
        ))}
      </svg>
      {m.now !== null && <span className="strip-now" style={{ left: p(m.now) }} aria-hidden="true" />}
      <p className="strip-key" aria-hidden="true">
        {m.key}
      </p>
      <ol className="strip-ticks" aria-hidden="true">
        {m.ticks.map((t) => (
          <li key={t.name} style={{ left: p(t.at) }} className={t.cls}>
            {t.label}
          </li>
        ))}
      </ol>
    </div>
  );
}


