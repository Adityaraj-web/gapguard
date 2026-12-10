// T-B4 (HARD GATE, part 2): runs every F03 vector and selection case through the bundled band maths inside the
// workflow's WASM/QuickJS runtime and logs "selftest <ok>/85 <ok>/28". Triggered by HTTP {"mode": "selftest"}.
import { PARAMS_JSON } from "../generated/params";
import { VECTORS_JSON } from "../generated/vectors";
import { compute, selectCheckpoint, type BandParams } from "../lib/bandmath";
import { isoToUnix } from "../lib/isotime";

export function runSelftest(log: (s: string) => void): string {
  const shipped = JSON.parse(PARAMS_JSON) as BandParams;
  const v = JSON.parse(VECTORS_JSON);
  let okC = 0;
  for (const c of v.cases) {
    const params = (c.params === "shipped" ? shipped : v.synthetic_params) as BandParams;
    let ok = false;
    try {
      const b = compute(params, { P: BigInt(c.P), ticker: c.ticker, checkpoint: c.checkpoint, mode: c.mode, r: c.r, signalAgeMin: c.signal_age_min, D: c.D === null ? null : BigInt(c.D) });
      const e = c.expect;
      ok = b.lo === BigInt(e.lo) && b.hi === BigInt(e.hi) && b.fallbackLo === BigInt(e.fallbackLo) && b.loRet === e.lo_ret && b.hiRet === e.hi_ret &&
        b.kind === e.kind && b.reason === e.reason && b.dex === e.dex && b.minWidthClamped === e.min_width_clamped;
    } catch {
      ok = false;
    }
    if (ok) okC++;
    else log(`selftest MISMATCH case ${c.id}`);
  }
  let okS = 0;
  for (const s of v.selection_cases) {
    const cps = Object.entries(s.checkpoints as Record<string, string>).map(([name, t]) => ({ name, t: isoToUnix(t) }));
    const got = selectCheckpoint(cps, isoToUnix(s.freeze_utc), isoToUnix(s.resume_utc), isoToUnix(s.tau));
    if (got === s.expect) okS++;
    else log(`selftest MISMATCH selection ${s.id}: ${got} ≠ ${s.expect}`);
  }
  const line = `selftest ${okC}/${v.cases.length} ${okS}/${v.selection_cases.length}`;
  log(line);
  return line;
}
