// `/`: the F08 headline (D-006, D-025), static, built from py/results/f08/headline.json (src/generated/headline.ts).
// A short plain summary and the M1–M5 table lead; the REPORT sentence follows in full as "the full statement" (equal to
// REPORT.md line 7 without markdown, unit-tested). Every number is a <Num> carrying its exact value and source field.
import { HEADLINE_JSON, HEADLINE_SHA256 } from "@/generated/headline";
import { equalLine, floorBlockedLine, headlineSentence, metricRows, parseHeadline, provenance, realWeekendsLine } from "@/lib/headline";
import { Num } from "@/components/Num";
import { Md } from "@/components/Md";
import { M3Chart } from "@/components/M3Chart";
import { REPO_URL } from "@/config/chain";
import { moneyExact } from "@/lib/format";

const h = parseHeadline(HEADLINE_JSON);
assertSummaryHolds(h);
const pv = provenance(h);
const blob = (p: string) => `${REPO_URL}/blob/main/${p}`;
const H2 = { fontSize: 18, lineHeight: "28px", fontWeight: 600, margin: "0 0 12px" } as const;

const FIELD: Record<string, [string, string]> = {
  M1: ["M1_liquidatable_usd", "M1_liquidatable_usd"],
  M2a: ["A_sq_stuck_at_resume_usd", "B_gg_stuck_at_resume_usd"],
  M2b: ["C_sq_unresolved_usd", "D_gg_unresolved_usd"],
  M3: ["G_sq_borrower_cost_usd", "H_gg_borrower_cost_usd"],
  M4: ["I_sq_bad_debt_usd", "J_gg_bad_debt_usd"],
};

function TagCell({ id, tag }: { id: string; tag: string | null }) {
  if (id === "M1") return <span className="muted">context: the same in both worlds</span>;
  if (tag === "not better") return <span className="pill warn">Gapguard not better</span>;
  if (tag === "equal") return <span className="pill">equal</span>;
  return null;
}

export default function Page() {
  const k = h.K_capacity_removed_usd_per_weekend;
  const fb = h.floor_blocked;
  return (
    <>
      <header className="mb-10">
        <p className="m-0 mb-3">
          <span className="pill">{pv.label}</span>
        </p>
        <h1 style={{ fontSize: 30, lineHeight: "38px", fontWeight: 600, margin: 0 }} className="prose">
          What would Gapguard have changed over {h.n_closures} weekend gaps?
        </h1>
        <div className="prose mt-6" style={{ fontSize: 17, lineHeight: "28px" }}>
          <p className="m-0">
            We replayed every weekend and holiday gap of 2015–2026 on today&apos;s Aave V4 positions on Base and today&apos;s
            pool depth, once as things work now (status quo) and once with Gapguard.
          </p>
          <p className="mt-3 mb-0">
            Borrowers would have paid less in liquidations with Gapguard (<Num src="G_sq_borrower_cost_usd" v={h.G_sq_borrower_cost_usd} />{" "}
            against <Num src="H_gg_borrower_cost_usd" v={h.H_gg_borrower_cost_usd} />), and lenders would have lost <Num src="I_sq_bad_debt_usd" v={h.I_sq_bad_debt_usd} /> against{" "}
            <Num src="J_gg_bad_debt_usd" v={h.J_gg_bad_debt_usd} />. Gapguard
            is <strong>not better</strong> on debt stuck at the reopen: <Num src="A_sq_stuck_at_resume_usd" v={h.A_sq_stuck_at_resume_usd} /> under the
            status quo against <Num src="B_gg_stuck_at_resume_usd" v={h.B_gg_stuck_at_resume_usd} />, almost all of it (
            <Num src="floor_blocked.gg_minus_sq.m2a_usd" v={fb.gg_minus_sq.m2a_usd} />) in the {fb.closures} closures where the cross floor sat
            above the reopening price. Risk mode holds back about <Num src="K_capacity_removed_usd_per_weekend.mean" v={k.mean} /> of new borrowing
            per weekend.
          </p>
          <p className="mt-3 mb-0">This is a model of history, not evidence from real weekends.</p>
        </div>
      </header>

      <section className="mb-12" aria-labelledby="measures">
        <h2 id="measures" style={H2}>
          The five measures, summed over all {h.n_closures} closures
        </h2>
        <div className="panel">
          <table className="tbl stack">
            <thead>
              <tr>
                <th>Measure</th>
                <th className="r">Status quo</th>
                <th className="r">Gapguard</th>
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {metricRows(h).map((m) => (
                <tr key={m.id}>
                  <td style={{ maxWidth: 420 }}>
                    <span style={{ fontWeight: 600 }}>
                      {m.id} · {m.name}
                    </span>
                    <div className="meta">{m.definition}</div>
                  </td>
                  <td className="r" data-label="Status quo">
                    <Num src={FIELD[m.id][0]} v={m.sq} />
                  </td>
                  <td className="r" data-label="Gapguard">
                    <Num src={FIELD[m.id][1]} v={m.gg} />
                  </td>
                  <td>
                    <TagCell id={m.id} tag={m.tag} />
                  </td>
                </tr>
              ))}
              <tr>
                <td style={{ maxWidth: 420 }}>
                  <span style={{ fontWeight: 600 }}>M5 · Borrowing capacity held back per weekend</span>
                  <div className="meta">New borrowing that risk mode refuses on frozen prices (Gapguard only), per weekend.</div>
                </td>
                <td className="r muted" data-label="Status quo">
                  no risk mode
                </td>
                <td className="r" data-label="Gapguard">
                  <Num src="K_capacity_removed_usd_per_weekend.mean" v={k.mean} /> <span className="meta">mean</span>
                  <div className="meta">
                    min–max <Num src="K_capacity_removed_usd_per_weekend.min" v={k.min} />–<Num src="K_capacity_removed_usd_per_weekend.max" v={k.max} />
                  </div>
                  <div className="meta">
                    P5–P95 <Num src="K_capacity_removed_usd_per_weekend.p5" v={k.p5} />–<Num src="K_capacity_removed_usd_per_weekend.p95" v={k.p95} />
                  </div>
                </td>
                <td>
                  <span className="muted">the cost of the protection</span>
                </td>
              </tr>
            </tbody>
          </table>
          <p className="meta mt-3 mb-0 prose">
            Rounded as in REPORT.md; hover a number for its exact value. Worst single closure stuck at the reopen:{" "}
            <Num src="E_sq_worst_closure_stuck.1" v={h.E_sq_worst_closure_stuck[1]} /> (status quo) against{" "}
            <Num src="F_gg_worst_closure_stuck.1" v={h.F_gg_worst_closure_stuck[1]} /> (Gapguard, {h.F_gg_worst_closure_stuck[0] ?? "none"}).
          </p>
        </div>
      </section>

      <section className="mb-12" aria-labelledby="statement">
        <h2 id="statement" style={H2}>
          The full statement
        </h2>
        <div className="prose">
          <p className="m-0" id="full-statement">
            <Md text={headlineSentence(h)} />
          </p>
          <ul className="mt-3 mb-0 pl-5" style={{ listStyle: "disc" }}>
            <li>
              <Md text={equalLine(h).slice(2)} />
            </li>
            <li>
              <Md text={floorBlockedLine(h).slice(2)} /> Open question O-12; the testnet demo handles it as D-026 option A.
            </li>
            <li>
              <Md text={realWeekendsLine(h).slice(2)} />
            </li>
          </ul>
          <p className="meta mt-3 mb-0">
            The same sentence opens <a href={blob("py/results/f08/REPORT.md")}>py/results/f08/REPORT.md</a>; the method was
            pre-registered in <a href={blob("docs/specs/F08-plan.md")}>docs/specs/F08-plan.md</a>.
          </p>
        </div>
      </section>

      <section className="mb-12" aria-labelledby="chart">
        <h2 id="chart" style={H2}>
          Where borrowers pay: closure by closure
        </h2>
        <div className="panel">
          <M3Chart />
        </div>
      </section>

      <section aria-labelledby="provenance">
        <h2 id="provenance" style={H2}>
          Where these numbers come from
        </h2>
        <dl className="kv prose">
          <dt>Label</dt>
          <dd>{pv.label}</dd>
          <dt>Source file</dt>
          <dd>
            <a href={blob(pv.source)}>{pv.source}</a>
          </dd>
          <dt>Source sha256</dt>
          <dd className="mono" title={HEADLINE_SHA256}>
            {HEADLINE_SHA256.slice(0, 16)}…
          </dd>
          <dt>Primary run</dt>
          <dd className="mono">{pv.runId}</dd>
          <dt>Code (git)</dt>
          <dd className="mono">{pv.git}</dd>
          <dt>Data manifest</dt>
          <dd className="mono" title={pv.manifest}>
            {pv.manifest.slice(0, 16)}…
          </dd>
          <dt>Positions</dt>
          <dd>Aave V4 on Base, block {pv.positionsBlock}</dd>
          <dt>Real weekends run</dt>
          <dd className="mono">{pv.realWeekendsRunId}</dd>
        </dl>
        <details className="mt-4 prose">
          <summary>Exact values of every headline field</summary>
          <table className="tbl mt-2">
            <thead>
              <tr>
                <th>Field</th>
                <th className="r">Exact value</th>
              </tr>
            </thead>
            <tbody>
              {exactRows(h).map(([f, v]) => (
                <tr key={f}>
                  <td>{f}</td>
                  <td className="r num">{typeof v === "number" ? moneyExact(v) : String(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </section>
    </>
  );
}

function exactRows(x: unknown, prefix = ""): [string, unknown][] {
  if (x === null || typeof x !== "object" || Array.isArray(x)) return [[prefix, Array.isArray(x) ? JSON.stringify(x) : x]];
  return Object.entries(x as Record<string, unknown>)
    .filter(([k]) => !["run_ids", "label", "not_better_on", "equal_on", "data_manifest_sha256", "git_commit", "primary_run_id", "positions_block", "n_closures"].includes(k) || prefix)
    .flatMap(([k, v]) => exactRows(v, prefix ? `${prefix}.${k}` : k));
}

/** The plain summary's wording is fixed text; it is true only while these hold. If a refit changes them, the build
 *  fails here instead of shipping a sentence the numbers no longer support. */
function assertSummaryHolds(x: typeof h) {
  const fail = (why: string) => {
    throw new Error(`/ summary no longer matches headline.json: ${why}`);
  };
  if (!(x.H_gg_borrower_cost_usd < x.G_sq_borrower_cost_usd)) fail("borrowers no longer pay less with Gapguard");
  if (!x.not_better_on.includes("M2a")) fail("M2a is no longer in not_better_on");
  if (!(x.B_gg_stuck_at_resume_usd > x.A_sq_stuck_at_resume_usd)) fail("Gapguard is no longer worse on M2a");
  if (!(x.floor_blocked.gg_minus_sq.m2a_usd >= 0.95 * (x.B_gg_stuck_at_resume_usd - x.A_sq_stuck_at_resume_usd)))
    fail("the floor-blocked closures no longer hold almost all of the M2a difference");
}
