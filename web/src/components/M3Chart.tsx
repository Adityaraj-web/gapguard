// M3 (borrower cost) per closure, status quo vs Gapguard: a dot plot drawn at build time, no chart library.
// Status quo is a ring in the baseline gray, Gapguard a filled dot in the accent, joined by a line: shape and colour
// both carry identity (dataviz: two encodings; palette validated, globals.css --series-sq). One USD axis from $0.
// Shows the 20 closures with the highest cost in either world (lib/m3.ts: max of status quo and Gapguard); the rest
// are summed in the caption, the drawn ones are also a table, and the run CSV holds every closure.
// Drawn twice: wide from 640 px, narrow on phones (no sideways scroll, type at 1:1).
import { M3_ROWS, M3_SOURCE } from "@/generated/m3_per_closure";
import { money, moneyExact } from "@/lib/format";
import { REPO_URL } from "@/config/chain";
import { selectM3 } from "@/lib/m3";

export const TOP = 20;
const SEL = selectM3(M3_ROWS, TOP);

/** A round axis maximum: the next of 1, 2, 2.5, 5 × 10^k at or above x. */
export function niceMax(x: number): number {
  if (x <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(x));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= x) return m * p;
  return 10 * p;
}

const closureLabel = (id: string) => id.slice(0, 10); // the freeze date: "2020-03-13_2020-03-16" → "2020-03-13"

function Swatch({ ring }: { ring: boolean }) {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" style={{ display: "inline-block", verticalAlign: "-1px" }}>
      {ring ? (
        <circle cx="6" cy="6" r="4.5" fill="var(--surface)" stroke="var(--series-sq)" strokeWidth="2" />
      ) : (
        <circle cx="6" cy="6" r="4.5" fill="var(--accent)" />
      )}
    </svg>
  );
}

function Plot({ W, L }: { W: number; L: number }) {
  const rows = SEL.drawn;
  const max = niceMax(Math.max(...rows.flatMap((r) => [r[1], r[2]])));
  const ticks = (W < 500 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((f) => f * max);
  const R = 16;
  const rowH = 22;
  const top = 8;
  const H = top + rows.length * rowH + 30;
  const x = (v: number) => L + (v / max) * (W - L - R);
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      width="100%"
      role="img"
      aria-label={`Dot plot of borrower cost per closure for the ${TOP} closures with the highest cost in either world; a table of the same closures follows.`}
      style={{ display: "block", maxWidth: W }}
    >
      {ticks.map((t) => (
        <g key={t}>
          <line x1={x(t)} x2={x(t)} y1={top - 4} y2={top + rows.length * rowH} stroke="var(--rule)" strokeWidth="1" />
          <text x={x(t)} y={top + rows.length * rowH + 16} textAnchor="middle" fontSize="11" fill="var(--muted)">
            {money(t)}
          </text>
        </g>
      ))}
      <text x={W - R} y={H - 2} textAnchor="end" fontSize="11" fill="var(--muted)">
        USD per closure
      </text>
      {rows.map(([id, sq, gg], i) => {
        const y = top + i * rowH + rowH / 2;
        return (
          <g key={id}>
            <title>{`${id}: status quo ${moneyExact(sq)}, Gapguard ${moneyExact(gg)}`}</title>
            <text x={0} y={y + 4} fontSize="11" fill="var(--text)" style={{ fontVariantNumeric: "tabular-nums" }}>
              {closureLabel(id)}
            </text>
            <line x1={x(Math.min(sq, gg))} x2={x(Math.max(sq, gg))} y1={y} y2={y} stroke="var(--control)" strokeWidth="1.5" />
            <circle cx={x(sq)} cy={y} r="5.5" fill="var(--surface)" stroke="var(--series-sq)" strokeWidth="2" />
            <circle cx={x(gg)} cy={y} r="4" fill="var(--accent)" stroke="var(--surface)" strokeWidth="1.5" />
          </g>
        );
      })}
    </svg>
  );
}

export function M3Chart() {
  const { rest, restSq, restGg, ggAbove, sqAbove, equal } = SEL;
  return (
    <figure className="m-0">
      <figcaption>
        <h3 style={{ fontSize: 16, lineHeight: "24px", fontWeight: 600, margin: "0 0 4px" }}>
          Borrower cost per closure (M3, USD): the {TOP} costliest closures in either world
        </h3>
        <p className="meta m-0 prose">
          <Swatch ring /> ring: status quo · <Swatch ring={false} /> filled dot: Gapguard. Where they coincide, the cost is
          the same in both worlds.
        </p>
      </figcaption>
      <div className="mt-3 hidden sm:block">
        <Plot W={640} L={104} />
      </div>
      <div className="mt-3 sm:hidden">
        <Plot W={340} L={76} />
      </div>
      <p className="meta mt-2 mb-0 prose">
        Drawn: the {TOP} closures with the highest cost under the status quo or with Gapguard, whichever is larger,
        labelled by their freeze date. Of the {M3_ROWS.length} closures with positions that could be liquidated, Gapguard
        costs borrowers more in {ggAbove}, less in {sqAbove} and the same in {equal}. The other {rest.length} closures with positions that could be liquidated
        cost <span title={moneyExact(restSq)}>{money(restSq)}</span> (status quo) and{" "}
        <span title={moneyExact(restGg)}>{money(restGg)}</span> (Gapguard) together; {M3_SOURCE.closuresTotal - M3_ROWS.length} of the{" "}
        {M3_SOURCE.closuresTotal} closures had none. Source: {M3_SOURCE.path} (sha256 {M3_SOURCE.sha256.slice(0, 12)}…, column
        m3_usd), run {M3_SOURCE.runId}.
      </p>
      <details className="mt-3">
        <summary>The {TOP} closures above as a table</summary>
        <div className="mt-2">
          <table className="tbl" style={{ maxWidth: 560 }}>
            <thead>
              <tr>
                <th>Closure</th>
                <th className="r">Status quo</th>
                <th className="r">Gapguard</th>
              </tr>
            </thead>
            <tbody>
              {SEL.drawn.map(([id, sq, gg]) => (
                <tr key={id}>
                  <td className="num">{id}</td>
                  <td className="r num" title={moneyExact(sq)}>{money(sq)}</td>
                  <td className="r num" title={moneyExact(gg)}>{money(gg)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="meta mt-2 mb-0">
          Every closure, with all columns: <a href={`${REPO_URL}/blob/main/${M3_SOURCE.path}`}>{M3_SOURCE.path}</a>.
        </p>
      </details>
    </figure>
  );
}
