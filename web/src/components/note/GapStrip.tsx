// The masthead's rule: the weekend gap drawn to scale (lib/gapstrip.ts). The freeze is hatched in the accent, the
// only place on / where the accent appears; the four checkpoints are ink ticks. Bars are SVG in user units = CSS
// pixels with percentage x, so the hatch keeps its angle at every width; labels are HTML placed at the same
// percentages. Above: the oracle freeze (Fri 20:00 → Sun 20:00 ET). Below: each tick with F02's checkpoint name and
// time (the last is the resume checkpoint, Sun 19:59). Below 1100 px only freeze and resume are labelled; phones
// show the freeze line only (the full text is the strip's accessible name).
import { FREEZE, FREEZE_LABEL, STRIP_DESC, TICKS, TICKS_KEY, pct, tickLabel } from "@/lib/gapstrip";

export function GapStrip() {
  const mid = (FREEZE.from + FREEZE.to) / 2;
  return (
    <div className="strip" role="img" aria-label={STRIP_DESC}>
      <p className="strip-freeze" style={{ left: pct(mid) }} aria-hidden="true">
        {FREEZE_LABEL}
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
      <p className="strip-key" aria-hidden="true">
        {TICKS_KEY}
      </p>
      <ol className="strip-ticks" aria-hidden="true">
        {TICKS.map((t) => (
          <li key={t.name} style={{ left: pct(t.h) }} className={t.name}>
            {tickLabel(t)}
          </li>
        ))}
      </ol>
    </div>
  );
}
