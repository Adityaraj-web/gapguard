// `/`: the F08 headline (D-006, D-025), static, built from py/results/f08/headline.json (src/generated/headline.ts).
// Set as a research note (docs/specs/F10-design.md), structured for a first read (owner review, 2026-12-18): what
// Gapguard is, a scorecard of status quo vs Gapguard with one verdict per row derived from the JSON (lib/scorecard),
// the replay label, and what has been verified. Below: the REPORT sentence in full (equal to REPORT.md line 7 without
// markdown, unit-tested), the M1–M5 table, the chart, and the numbered Sources every footnote marker points to.
import { HEADLINE_JSON, HEADLINE_SHA256 } from "@/generated/headline";
import { M3_SOURCE } from "@/generated/m3_per_closure";
import { equalLine, floorBlockedLine, headlineSentence, metricRows, parseHeadline, provenance, realWeekendsLine } from "@/lib/headline";
import { scoreRows, verdictOf } from "@/lib/scorecard";
import { Fn, Num } from "@/components/Num";
import { Md } from "@/components/Md";
import { M3Chart } from "@/components/M3Chart";
import { Masthead } from "@/components/note/Masthead";
import { Hash, HatchDefs, Swatch, Tag } from "@/components/note/Noted";
import { REPO_URL } from "@/config/chain";
import { moneyExact } from "@/lib/format";
import { fontVars } from "./fonts";

const h = parseHeadline(HEADLINE_JSON);
assertSummaryHolds(h);
const pv = provenance(h);
const blob = (p: string) => `${REPO_URL}/blob/main/${p}`;
/** Footnote numbers: 1 headline.json, 2 the per-closure runs CSV, 3 REPORT.md. A section's heading carries its source's
 *  marker (data-fn on the section); a number with a different source than its section carries its own. */
const SRC = { headline: 1, csv: 2, report: 3 } as const;

const FIELD: Record<string, [string, string]> = {
  M1: ["M1_liquidatable_usd", "M1_liquidatable_usd"],
  M2a: ["A_sq_stuck_at_resume_usd", "B_gg_stuck_at_resume_usd"],
  M2b: ["C_sq_unresolved_usd", "D_gg_unresolved_usd"],
  M3: ["G_sq_borrower_cost_usd", "H_gg_borrower_cost_usd"],
  M4: ["I_sq_bad_debt_usd", "J_gg_bad_debt_usd"],
};

const VERIFIED = [
  {
    claim: "Aave V4 liquidation maths equal to the wei on a Base fork",
    detail: "every field of 11 real liquidations, 0 wei apart (F05)",
    href: blob("docs/notes/aave-v4-liquidation.md"),
    report: "docs/notes/aave-v4-liquidation.md",
  },
  {
    claim: `The ${h.n_closures}-closure replay was pre-registered before any result`,
    detail: "method, measures and grid fixed in the plan first (F08)",
    href: blob("docs/specs/F08-plan.md"),
    report: "docs/specs/F08-plan.md",
  },
  {
    claim: "On testnet, the chain matched the model exactly",
    detail: "every compared field of each demo run, EXACT (F09, F10)",
    href: blob("docs/DEMO.md"),
    report: "docs/DEMO.md",
  },
] as const;

export default function Page() {
  const k = h.K_capacity_removed_usd_per_weekend;
  const fb = h.floor_blocked;
  return (
    <div className={`rn ${fontVars}`}>
      <HatchDefs />
      <Masthead current="/" title />
      <main className="column">
        <p className="intro">
          Tokenized-stock lending stays open while stock oracles freeze for the weekend. Gapguard is a safety layer for
          that gap: a price band, a brake on new borrowing, and one fair auction at the reopen.
        </p>

        <section className="score-s" aria-labelledby="score" data-fn={SRC.headline}>
          <h2 id="score">
            What it would have changed, summed over {h.n_closures} closures
            <Fn n={SRC.headline} />
          </h2>
          <table className="score">
            <thead>
              <tr>
                <th>Measure</th>
                <th className="r">
                  <Swatch kind="sq" size={11} /> Status quo
                </th>
                <th className="r">
                  <Swatch kind="gg" size={11} /> Gapguard
                </th>
                <th>Verdict</th>
              </tr>
            </thead>
            <tbody>
              {scoreRows(h).map((r) => (
                <tr key={r.id} className={r.id === "M2a" ? "has-note" : undefined}>
                  <td className="m">
                    <span className="m-name">
                      {r.measure} <span className="m-id">({r.id})</span>
                    </span>
                    <span className="m-def">{r.plain}</span>
                    {r.id === "M2a" && (
                      <span className="m-note">
                        Almost all of it, <Num src="floor_blocked.gg_minus_sq.m2a_usd" v={fb.gg_minus_sq.m2a_usd} />, is in{" "}
                        {fb.closures} closures ({fb.crosses} crosses) where the auction&apos;s floor stood above the reopening
                        price; open question O-12.
                      </span>
                    )}
                  </td>
                  <td className="r fig" data-label="Status quo">
                    <Num src={r.src[0]} v={r.sq} />
                  </td>
                  <td className="r fig" data-label="Gapguard">
                    <Num src={r.src[1]} v={r.gg} />
                  </td>
                  <td className="v" data-verdict={r.id}>
                    <Tag>{r.verdict}</Tag>
                  </td>
                </tr>
              ))}
              <tr>
                <td className="m">
                  <span className="m-name">
                    Borrowing held back <span className="m-id">(M5)</span>
                  </span>
                  <span className="m-def">new borrowing risk mode refuses on frozen prices, mean per weekend</span>
                </td>
                <td className="r fig na" data-label="Status quo">
                  no brake
                </td>
                <td className="r fig" data-label="Gapguard">
                  <Num src="K_capacity_removed_usd_per_weekend.mean" v={k.mean} />
                </td>
                <td className="v" data-verdict="M5">
                  <Tag>cost</Tag>
                </td>
              </tr>
            </tbody>
          </table>
          <p className="label">
            <a href="/method/">
              Historical replay of {h.n_closures} weekend and holiday closures, 2015–2026 · a model, not live evidence · run{" "}
              <Hash v={pv.runId} />
            </a>
          </p>
        </section>

        <section className="verified" aria-labelledby="verified">
          <h2 id="verified">Verified</h2>
          <ul>
            {VERIFIED.map((v) => (
              <li key={v.report}>
                <span className="vc">{v.claim}</span>
                <span className="vd">{v.detail}.</span>{" "}
                <a href={v.href}>{v.report}</a>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="statement" data-fn={SRC.report}>
          <h2 id="statement">
            The full statement
            <Fn n={SRC.report} />
          </h2>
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
                <Md text={realWeekendsLine(h).slice(2)} /> <Fn n={SRC.headline} />
              </li>
            </ul>
          </div>
        </section>

        <section aria-labelledby="measures" data-fn={SRC.headline}>
          <h2 id="measures">
            The five measures in detail
            <Fn n={SRC.headline} />
          </h2>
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
                  <td className="res">{m.id === "M1" ? "context: the same in both worlds" : <Tag>{verdictOf(h, m.id, m.sq, m.gg)}</Tag>}</td>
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
                    min–max <Num src="K_capacity_removed_usd_per_weekend.min" v={k.min} />–
                    <Num src="K_capacity_removed_usd_per_weekend.max" v={k.max} />
                  </span>
                  <span className="sub">
                    P5–P95 <Num src="K_capacity_removed_usd_per_weekend.p5" v={k.p5} />–
                    <Num src="K_capacity_removed_usd_per_weekend.p95" v={k.p95} />
                  </span>
                </td>
                <td className="res">the cost of the protection</td>
              </tr>
            </tbody>
          </table>
          <p className="after prose">
            Rounded as REPORT.md rounds; hover a number for its exact value. Worst single closure stuck at the reopen:{" "}
            <Num src="E_sq_worst_closure_stuck.1" v={h.E_sq_worst_closure_stuck[1]} /> under the status quo against{" "}
            <Num src="F_gg_worst_closure_stuck.1" v={h.F_gg_worst_closure_stuck[1]} /> with Gapguard (
            {h.F_gg_worst_closure_stuck[0] ?? "none"}).
          </p>
        </section>

        <section aria-labelledby="chart" data-fn={SRC.csv}>
          <h2 id="chart">
            Where borrowers pay, closure by closure
            <Fn n={SRC.csv} />
          </h2>
          <M3Chart />
        </section>

        <section aria-labelledby="sources">
          <h2 id="sources">Sources</h2>
          <ol className="sources">
            <li id={`src-${SRC.headline}`}>
              <span className="src-name">The replay results.</span> F08 backtest, run <Hash v={pv.runId} /> ·{" "}
              <a href={blob(pv.source)}>headline.json on GitHub</a>
              <details>
                <summary>Verification details</summary>
                <dl>
                  <dt>File</dt>
                  <dd>{pv.source}</dd>
                  <dt>sha256</dt>
                  <dd>
                    <Hash v={HEADLINE_SHA256} n={16} full />
                  </dd>
                  <dt>Data manifest</dt>
                  <dd>
                    <Hash v={pv.manifest} n={16} full />
                  </dd>
                  <dt>Code commit</dt>
                  <dd>
                    <Hash v={pv.git} />
                  </dd>
                  <dt>Positions</dt>
                  <dd>Aave V4 on Base, block {pv.positionsBlock}</dd>
                  <dt>Real weekends</dt>
                  <dd>
                    run <Hash v={pv.realWeekendsRunId} />
                  </dd>
                </dl>
              </details>
            </li>
            <li id={`src-${SRC.csv}`}>
              <span className="src-name">Borrower cost per closure.</span> F08 backtest, run <Hash v={M3_SOURCE.runId} />{" "}
              · <a href={blob(M3_SOURCE.path)}>the run&apos;s per-closure table on GitHub</a>
              <details>
                <summary>Verification details</summary>
                <dl>
                  <dt>File</dt>
                  <dd>{M3_SOURCE.path}</dd>
                  <dt>Column</dt>
                  <dd>m3_usd</dd>
                  <dt>sha256</dt>
                  <dd>
                    <Hash v={M3_SOURCE.sha256} n={12} />
                  </dd>
                </dl>
              </details>
            </li>
            <li id={`src-${SRC.report}`}>
              <span className="src-name">The report&apos;s headline sentence.</span> F08 report, line 7, word for word ·{" "}
              <a href={blob("py/results/f08/REPORT.md")}>REPORT.md on GitHub</a>; the method was pre-registered in{" "}
              <a href={blob("docs/specs/F08-plan.md")}>the F08 plan</a>.
            </li>
          </ol>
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
        </section>
      </main>
      <footer className="column foot">
        <p className="foot-name">Gapguard</p>
        <p className="foot-text">
          Testnet pages are a historical replay on testnet time; testnet values are not mainnet evidence. Open source:{" "}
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
