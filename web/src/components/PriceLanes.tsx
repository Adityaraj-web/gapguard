// Prices of one cross on a shared axis, a lane each. The region the cross may never sell in (under the floor) is on the
// raised tone in every lane, so a reopened price inside it is seen at once. The band is hatched in the accent (weekend
// state); every other mark is ink with its own shape and its own words. Marks are placed in percent; text is HTML.
import { usd8, usd8Exact } from "@/lib/format";

export interface Lane {
  name: string;
  kind: "band" | "line" | "dot" | "diamond" | "ticks";
  at: readonly bigint[]; // band: lo, anchor, hi
  text: string;
}

export function PriceLanes({ lanes, floor, label }: { lanes: readonly Lane[]; floor: bigint; label: string }) {
  const all = [floor, ...lanes.flatMap((l) => l.at)];
  const min0 = all.reduce((a, b) => (b < a ? b : a));
  const max0 = all.reduce((a, b) => (b > a ? b : a));
  const pad = (max0 - min0) / 20n + 1n;
  const min = min0 - pad;
  const span = max0 + pad - min;
  const x = (v: bigint) => `${Number(((v - min) * 100_000n) / span) / 1000}%`;
  return (
    <figure>
      <div className="lanes" role="img" aria-label={`${label} ${lanes.map((l) => `${l.name}: ${l.text}`).join("; ")}.`}>
        {lanes.map((l) => (
          <div className="lane" key={l.name} aria-hidden="true">
            <span className="ln">{l.name}</span>
            <svg focusable="false">
              {l.kind === "band" && (
                <defs>
                  <pattern id="gg-hatch-lane" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                    <rect width="2" height="6" fill="var(--accent)" />
                  </pattern>
                </defs>
              )}
              <rect x="0" y="0" width={x(floor)} height="100%" fill="var(--raised)" />
              <line x1="0" x2="100%" y1="50%" y2="50%" stroke="var(--rule)" strokeWidth="1" />
              <line x1={x(floor)} x2={x(floor)} y1="0" y2="100%" stroke="var(--ink)" strokeWidth="1.5" />
              {l.kind === "band" && (
                <>
                  <svg x={x(l.at[0])} y="20%" width={`${Number(((l.at[2] - l.at[0]) * 100_000n) / span) / 1000}%`} height="60%">
                    <rect width="100%" height="100%" fill="url(#gg-hatch-lane)" stroke="var(--accent)" strokeWidth="1.5" />
                  </svg>
                  <line x1={x(l.at[1])} x2={x(l.at[1])} y1="8%" y2="92%" stroke="var(--ink)" strokeWidth="1.5" />
                </>
              )}
              {l.kind === "line" && l.at.map((v, i) => <line key={i} x1={x(v)} x2={x(v)} y1="12%" y2="88%" stroke="var(--ink)" strokeWidth="4" />)}
              {l.kind === "ticks" && l.at.map((v, i) => <line key={i} x1={x(v)} x2={x(v)} y1="22%" y2="78%" stroke="var(--ink)" strokeWidth="4" />)}
              {l.kind === "dot" && l.at.map((v, i) => <circle key={i} cx={x(v)} cy="50%" r="5.5" fill="var(--ink)" />)}
              {l.kind === "diamond" &&
                l.at.map((v, i) => (
                  <svg key={i} x={x(v)} y="50%" style={{ overflow: "visible" }}>
                    <path d="M0-7 7 0 0 7-7 0Z" fill="var(--ground)" stroke="var(--ink)" strokeWidth="2" />
                  </svg>
                ))}
            </svg>
            <span className="lv num">{l.text}</span>
          </div>
        ))}
      </div>
      <figcaption>
        Prices in USD per token, one shared axis. The vertical line through every row is the floor, {" "}
        <span title={usd8Exact(floor)}>{usd8(floor)}</span>; the cross never sells in the shaded part to its left. The tick
        inside the band is the frozen price.
      </figcaption>
    </figure>
  );
}
