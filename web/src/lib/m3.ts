// Which closures the M3 chart on / draws (owner, step-5 review): the n largest by max(status-quo cost, Gapguard cost),
// so a closure where Gapguard costs borrowers more is drawn as readily as one where the status quo does. Ties on that
// maximum are ordered by closure id. The rest are summed for the caption.
type Row = readonly [string, number, number]; // [closure_id, status quo m3_usd, Gapguard m3_usd]

export interface M3Selection {
  drawn: Row[]; // largest max first
  rest: Row[];
  restSq: number;
  restGg: number;
  ggAbove: number; // closures where Gapguard costs more than the status quo (over all rows)
  sqAbove: number; // the reverse
  equal: number;
}

export function selectM3(rows: readonly Row[], n: number): M3Selection {
  const max = (r: Row) => Math.max(r[1], r[2]);
  const order = [...rows].sort((a, b) => max(b) - max(a) || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  const drawn = order.slice(0, n);
  const rest = order.slice(n);
  return {
    drawn,
    rest,
    restSq: rest.reduce((a, r) => a + r[1], 0),
    restGg: rest.reduce((a, r) => a + r[2], 0),
    ggAbove: rows.filter((r) => r[2] > r[1]).length,
    sqAbove: rows.filter((r) => r[1] > r[2]).length,
    equal: rows.filter((r) => r[1] === r[2]).length,
  };
}
