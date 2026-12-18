// The masthead's rule: the weekend gap drawn to scale (lib/gapstrip.ts). The freeze is hatched in the accent, the
// only place on / where the accent appears; the four checkpoints are ink ticks. Bars are SVG in user units = CSS
// pixels with percentage x, so the hatch keeps its angle at every width; labels are HTML placed at the same
// percentages. Labels sit beside their ticks, away from
// their neighbours (late ends at its tick, resume starts at its own); phones label only the two ends of the freeze.
import { FREEZE, STRIP_DESC, TICKS, pct } from "@/lib/gapstrip";

export function GapStrip() {
  const mid = (FREEZE.from + FREEZE.to) / 2;
  return (
    <div className="strip" role="img" aria-label={STRIP_DESC}>
      <p className="strip-freeze" style={{ left: pct(mid) }} aria-hidden="true">
        {FREEZE.label}
      </p>
      <svg className="strip-bar" width="100%" height="22" aria-hidden="true" focusable="false">
        <defs>
          <pattern id="gg-hatch-strip" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="2" height="6" fill="var(--accent)" />
          </pattern>
        </defs>
        <rect x={pct(FREEZE.from)} y="4" width={pct(FREEZE.to - FREEZE.from)} height="12" fill="url(#gg-hatch-strip)" />
        <rect x="0" y="15.25" width="100%" height="1.5" fill="var(--ink)" />
        {TICKS.map((t) => (
          <rect key={t.name} x={pct(t.h)} y="0" width="1.5" height="22" fill="var(--ink)" transform="translate(-0.75 0)" />
        ))}
      </svg>
      <ol className="strip-ticks" aria-hidden="true">
        {TICKS.map((t, i) => (
          <li key={t.name} style={{ left: pct(t.h) }} className={`${i === 0 ? "first" : i === TICKS.length - 1 ? "last" : "inner"} ${t.name}`}>
            <span className="strip-name">{t.name}</span> {t.when}
            {i === 0 || i === TICKS.length - 1 ? " ET" : ""}
          </li>
        ))}
      </ol>
    </div>
  );
}
