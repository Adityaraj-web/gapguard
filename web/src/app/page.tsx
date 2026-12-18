// `/`: the F08 headline (D-006, D-025), static, built from py/results/f08/headline.json (src/generated/headline.ts).
// Set as a research note (docs/specs/F10-design.md): the honest headline in large figures, then the M1–M5 table, the
// REPORT sentence in full (equal to REPORT.md line 7 without markdown, unit-tested), the chart and the provenance.
// Every number is a <Num> carrying its exact value and source field; every block names its source in the margin.
import { HEADLINE_JSON, HEADLINE_SHA256 } from "@/generated/headline";
import { M3_SOURCE } from "@/generated/m3_per_closure";
import { equalLine, floorBlockedLine, headlineSentence, metricRows, parseHeadline, provenance, realWeekendsLine } from "@/lib/headline";
import { Num } from "@/components/Num";
import { Md } from "@/components/Md";
import { M3Chart } from "@/components/M3Chart";
import { Masthead } from "@/components/note/Masthead";
import { Hash, HatchDefs, Noted, Swatch, Tag } from "@/components/note/Noted";
import { REPO_URL } from "@/config/chain";
import { moneyExact } from "@/lib/format";
import { fontVars } from "./fonts";

const h = parseHeadline(HEADLINE_JSON);
assertSummaryHolds(h);
const pv = provenance(h);
const blob = (p: string) => `${REPO_URL}/blob/main/${p}`;
const HEADLINE_FILE = "py/results/f08/headline.json";

const FIELD: Record<string, [string, string]> = {
  M1: ["M1_liquidatable_usd", "M1_liquidatable_usd"],
  M2a: ["A_sq_stuck_at_resume_usd", "B_gg_stuck_at_resume_usd"],
  M2b: ["C_sq_unresolved_usd", "D_gg_unresolved_usd"],
  M3: ["G_sq_borrower_cost_usd", "H_gg_borrower_cost_usd"],
  M4: ["I_sq_bad_debt_usd", "J_gg_bad_debt_usd"],
};

function TagCell({ id, tag }: { id: string; tag: string | null }) {
  if (id === "M1") return <>context: the same in both worlds</>;
  if (tag === "not better") return <Tag>Gapguard not better</Tag>;
  if (tag === "equal") return <>equal</>;
  return null;
}

/** headline.json, a field list and the primary run: the margin note most numbers on / carry. */
function FromHeadline({ fields }: { fields: string }) {
  return (
    <>
      <a href={blob(HEADLINE_FILE)}>{HEADLINE_FILE}</a>, {fields}; run <Hash v={pv.runId} />.
    </>
  );
}

export default function Page() {
  const k = h.K_capacity_removed_usd_per_weekend;
  const fb = h.floor_blocked;
  return (
    <div className={`rn ${fontVars}`}>
      <HatchDefs />
      <Masthead current="/" />
      <main className="frame">
        <section className="lead" aria-labelledby="lead-h">
          <Noted
            note={
              <>
                <FromHeadline fields="A_sq_stuck_at_resume_usd and B_gg_stuck_at_resume_usd (M2a), floor_blocked" />{" "}
                The {h.n_closures} closures are the F08 replay&apos;s (headline.json n_closures), every weekend and holiday
                gap of 2015–2026 on data manifest <Hash v={pv.manifest} n={8} />.
              </>
            }
          >
            <h1 id="lead-h">Debt stuck at the reopen</h1>
            <div className="lead-grid">
              <dl className="figs">
                <div>
                  <dt>
                    <Swatch kind="sq" /> Status quo
                  </dt>
                  <dd className="fig">
                    <Num src="A_sq_stuck_at_resume_usd" v={h.A_sq_stuck_at_resume_usd} />
                  </dd>
                </div>
                <div>
                  <dt>
                    <Swatch kind="gg" /> Gapguard
                  </dt>
                  <dd className="fig">
                    <Num src="B_gg_stuck_at_resume_usd" v={h.B_gg_stuck_at_resume_usd} />
                  </dd>
                </div>
              </dl>
              <div className="verdict">
                <p className="m-0">
                  <Tag>Gapguard not better on M2a</Tag>
                </p>
                <p className="mt-3 mb-0">
                  Almost all of the difference, <Num src="floor_blocked.gg_minus_sq.m2a_usd" v={fb.gg_minus_sq.m2a_usd} />, sits in{" "}
                  {fb.closures} closures ({fb.crosses} crosses) where the cross floor stood above the reopening price. Open
                  question O-12.
                </p>
              </div>
            </div>
            <p className="label">
              {pv.label} of history on today&apos;s positions, not evidence from real weekends.
            </p>
            <div className="prose summary">
              <p className="m-0">
                We replayed all {h.n_closures} weekend and holiday gaps of 2015–2026 on today&apos;s Aave V4 positions on
                Base and today&apos;s pool depth, once as things work now (status quo) and once with Gapguard.
              </p>
              <p className="mt-4 mb-0">
                Borrowers would have paid less in liquidations with Gapguard (<Num src="G_sq_borrower_cost_usd" v={h.G_sq_borrower_cost_usd} />{" "}
                against <Num src="H_gg_borrower_cost_usd" v={h.H_gg_borrower_cost_usd} />), and lenders would have lost{" "}
                <Num src="I_sq_bad_debt_usd" v={h.I_sq_bad_debt_usd} /> against <Num src="J_gg_bad_debt_usd" v={h.J_gg_bad_debt_usd} />.
                Gapguard is <strong>not better</strong> on debt stuck at the reopen. Risk mode holds back about{" "}
                <Num src="K_capacity_removed_usd_per_weekend.mean" v={k.mean} /> of new borrowing per weekend.
              </p>
            </div>
          </Noted>
        </section>

        <section aria-labelledby="measures">
          <Noted
            note={
              <>
                <FromHeadline fields="fields A–K and M1" /> Rounded as REPORT.md rounds; hover a number for its exact
                value. Tags come only from not_better_on and equal_on.
              </>
            }
          >
            <h2 id="measures">The five measures, summed over all {h.n_closures} closures</h2>
            <table className="tbl stack book">
              <thead>
                <tr>
                  <th>Measure</th>
                  <th className="r">
                    <Swatch kind="sq" size={11} /> Status quo
                  </th>
                  <th className="r">
                    <Swatch kind="gg" size={11} /> Gapguard
                  </th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {metricRows(h).map((m) => (
                  <tr key={m.id}>
                    <td className="m">
                      <span className="m-name">
                        {m.id} · {m.name}
                      </span>
                      <span className="m-def">{m.definition}</span>
                    </td>
                    <td className="r" data-label="Status quo">
                      <Num src={FIELD[m.id][0]} v={m.sq} />
                    </td>
                    <td className="r" data-label="Gapguard">
                      <Num src={FIELD[m.id][1]} v={m.gg} />
                    </td>
                    <td className="res">
                      <TagCell id={m.id} tag={m.tag} />
                    </td>
                  </tr>
                ))}
                <tr>
                  <td className="m">
                    <span className="m-name">M5 · Borrowing capacity held back per weekend</span>
                    <span className="m-def">New borrowing that risk mode refuses on frozen prices (Gapguard only), per weekend.</span>
                  </td>
                  <td className="r" data-label="Status quo">
                    no risk mode
                  </td>
                  <td className="r" data-label="Gapguard">
                    <Num src="K_capacity_removed_usd_per_weekend.mean" v={k.mean} /> mean
                    <span className="sub">
                      min–max <Num src="K_capacity_removed_usd_per_weekend.min" v={k.min} />–<Num src="K_capacity_removed_usd_per_weekend.max" v={k.max} />
                    </span>
                    <span className="sub">
                      P5–P95 <Num src="K_capacity_removed_usd_per_weekend.p5" v={k.p5} />–<Num src="K_capacity_removed_usd_per_weekend.p95" v={k.p95} />
                    </span>
                  </td>
                  <td className="res">the cost of the protection</td>
                </tr>
              </tbody>
            </table>
            <p className="after prose">
              Worst single closure stuck at the reopen: <Num src="E_sq_worst_closure_stuck.1" v={h.E_sq_worst_closure_stuck[1]} /> under the
              status quo against <Num src="F_gg_worst_closure_stuck.1" v={h.F_gg_worst_closure_stuck[1]} /> with Gapguard (
              {h.F_gg_worst_closure_stuck[0] ?? "none"}).
            </p>
          </Noted>
        </section>

        <section aria-labelledby="statement">
          <Noted
            note={
              <>
                The sentence opens <a href={blob("py/results/f08/REPORT.md")}>py/results/f08/REPORT.md</a> (line 7); the
                method was pre-registered in <a href={blob("docs/specs/F08-plan.md")}>docs/specs/F08-plan.md</a>. Real
                weekends: run <Hash v={pv.realWeekendsRunId} />.
              </>
            }
          >
            <h2 id="statement">The full statement</h2>
            <div className="prose statement">
              <p className="m-0" id="full-statement">
                <Md text={headlineSentence(h)} />
              </p>
              <ul>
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
            </div>
          </Noted>
        </section>

        <section aria-labelledby="chart">
          <Noted
            note={
              <>
                <a href={blob(M3_SOURCE.path)}>{M3_SOURCE.path}</a>, column m3_usd, sha256 <Hash v={M3_SOURCE.sha256} n={12} />;
                run <Hash v={M3_SOURCE.runId} />.
              </>
            }
          >
            <h2 id="chart">Where borrowers pay, closure by closure</h2>
            <M3Chart />
          </Noted>
        </section>

        <section aria-labelledby="provenance">
          <Noted note={<>Every value on this page is read at build time from the file named here; nothing is typed in.</>}>
            <h2 id="provenance">Where these numbers come from</h2>
            <dl className="prov">
              <dt>Label</dt>
              <dd>{pv.label}</dd>
              <dt>Source file</dt>
              <dd>
                <a href={blob(pv.source)}>{pv.source}</a>
              </dd>
              <dt>Source sha256</dt>
              <dd>
                <Hash v={HEADLINE_SHA256} n={16} full />
              </dd>
              <dt>Primary run</dt>
              <dd>
                <Hash v={pv.runId} />
              </dd>
              <dt>Code (git)</dt>
              <dd>
                <Hash v={pv.git} />
              </dd>
              <dt>Data manifest</dt>
              <dd>
                <Hash v={pv.manifest} n={16} full />
              </dd>
              <dt>Positions</dt>
              <dd>Aave V4 on Base, block {pv.positionsBlock}</dd>
              <dt>Real weekends run</dt>
              <dd>
                <Hash v={pv.realWeekendsRunId} />
              </dd>
            </dl>
            <details className="exact">
              <summary>Exact values of every headline field</summary>
              <table className="tbl book">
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
          </Noted>
        </section>
      </main>
      <footer className="frame foot">
        <p className="foot-name">Gapguard</p>
        <p className="foot-text">
          A weekend-gap risk layer for lending markets that take tokenized US stocks as collateral. Testnet pages are a
          historical replay on testnet time; testnet values are not mainnet evidence. Open source:{" "}
          <a href={REPO_URL}>{REPO_URL.replace("https://", "")}</a>. No analytics, no cookies, no backend.
        </p>
      </footer>
    </div>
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
