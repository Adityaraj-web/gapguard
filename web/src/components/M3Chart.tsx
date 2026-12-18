// M3 (borrower cost) per closure, status quo vs Gapguard: paired horizontal bars drawn at build time, no chart
// library. Status quo is a solid bar, Gapguard a hatched bar of the same ink (docs/specs/F10-design.md: solid vs
// hatched plus a label, never colour alone); the first row names both bars directly and the caption repeats the key.
// One USD axis from $0. Shows the 20 closures with the highest cost in either world (lib/m3.ts: max of status quo
// and Gapguard); the rest are summed in the caption, the drawn ones are also a table, and the run CSV holds every
// closure. Drawn twice: wide from 640 px, narrow on phones (no sideways scroll, type at 1:1).
import { M3_ROWS, M3_SOURCE } from "@/generated/m3_per_closure";
import { money, moneyExact } from "@/lib/format";
import { REPO_URL } from "@/config/chain";
import { selectM3 } from "@/lib/m3";
import { HATCH, Swatch } from "@/components/note/Noted";
import { Fn } from "@/components/Num";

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

function Plot({ W, L }: { W: number; L: number }) {
  const rows = SEL.drawn;
  const max = niceMax(Math.max(...rows.flatMap((r) => [r[1], r[2]])));
  const ticks = (W < 500 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).map((f) => f * max);
  const R = W < 500 ? 12 : 96; // the wide plot keeps room on the right for the first row's direct labels
  const bar = 7;
  const rowH = 26;
  const top = 6;
  const H = top + rows.length * rowH + 34;
  const x = (v: number) => L + (v / max) * (W - L - R);
  const w = (v: number) => Math.max(0, x(v) - x(0));
  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      width="100%"
      role="img"
      aria-label={`Paired bars of borrower cost per closure for the ${TOP} closures with the highest cost in either world: status quo solid, Gapguard hatched; a table of the same closures follows.`}
      style={{ display: "block", maxWidth: W }}
    >
      {ticks.map((t) => (
        <g key={t}>
          <line x1={x(t)} x2={x(t)} y1={top - 4} y2={top + rows.length * rowH} stroke="var(--rule)" strokeWidth="1" />
          <text x={x(t)} y={top + rows.length * rowH + 18} textAnchor="middle" className="ax">
            {money(t)}
          </text>
        </g>
      ))}
      <line x1={x(0)} x2={x(0)} y1={top - 4} y2={top + rows.length * rowH} stroke="var(--ink)" strokeWidth="1.5" />
      <text x={W - (W < 500 ? 0 : R)} y={H - 2} textAnchor="end" className="ax">
        USD per closure
      </text>
      {rows.map(([id, sq, gg], i) => {
        const y = top + i * rowH + (rowH - 2 * bar - 2) / 2;
        return (
          <g key={id}>
            <title>{`${id}: status quo ${moneyExact(sq)}, Gapguard ${moneyExact(gg)}`}</title>
            <rect x={0} y={top + i * rowH} width={W} height={rowH} fill="transparent" />
            <text x={0} y={y + bar + 5} className="rl">
              {closureLabel(id)}
            </text>
            <rect x={x(0)} y={y} width={w(sq)} height={bar} fill="var(--ink-2)" />
            {gg > 0 && (
              <rect x={x(0) + 0.5} y={y + bar + 2 + 0.5} width={Math.max(0, w(gg) - 1)} height={bar - 1} fill={`url(#${HATCH})`} stroke="var(--ink-2)" strokeWidth="1" />
            )}
            {i === 0 && W >= 500 && (
              <>
                <text x={x(sq) + 6} y={y + bar - 0.5} className="dl">
                  status quo
                </text>
                <text x={x(gg) + 6} y={y + 2 * bar + 1.5} className="dl">
                  Gapguard
                </text>
              </>
            )}
          </g>
        );
      })}
    </svg>
  );
}

/** `fn`: the footnote number of the runs CSV in the page's Sources list. */
export function M3Chart({ fn }: { fn: number }) {
  const { rest, restSq, restGg, ggAbove, sqAbove, equal } = SEL;
  return (
    <figure className="m-0">
      <figcaption>
        <h3>
          Borrower cost per closure (M3, USD): the {TOP} costliest closures in either world <Fn n={fn} />
        </h3>
        <p className="key">
          <Swatch kind="sq" size={12} /> solid: status quo · <Swatch kind="gg" size={12} /> hatched: Gapguard. A closure
          with one bar only cost nothing in the other world.
        </p>
      </figcaption>
      <div className="plot hidden sm:block">
        <Plot W={760} L={96} />
      </div>
      <div className="plot sm:hidden">
        <Plot W={343} L={80} />
      </div>
      <p className="after prose">
        Drawn: the {TOP} closures with the highest cost under the status quo or with Gapguard, whichever is larger,
        labelled by their freeze date. Of the {M3_ROWS.length} closures with positions that could be liquidated, Gapguard
        costs borrowers more in {ggAbove}, less in {sqAbove} and the same in {equal}. The other {rest.length} closures with positions that could be liquidated
        cost <span title={moneyExact(restSq)}>{money(restSq)}</span> (status quo) and{" "}
        <span title={moneyExact(restGg)}>{money(restGg)}</span> (Gapguard) together; {M3_SOURCE.closuresTotal - M3_ROWS.length} of the{" "}
        {M3_SOURCE.closuresTotal} closures had none. <Fn n={fn} />
      </p>
      <details className="exact">
        <summary>The {TOP} closures above as a table</summary>
        <div>
          <table className="tbl book" style={{ maxWidth: 560 }}>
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
        <p className="after">
          Every closure, with all columns: <a href={`${REPO_URL}/blob/main/${M3_SOURCE.path}`}>{M3_SOURCE.path}</a>.
        </p>
      </details>
    </figure>
  );
}
