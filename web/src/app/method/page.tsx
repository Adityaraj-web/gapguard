import type { Metadata } from "next";
import { architectureSvg, TITLE } from "@/lib/architecture";
import { REPO_URL } from "@/config/chain";
import { HEADLINE_JSON } from "@/generated/headline";
import { parseHeadline } from "@/lib/headline";
import { Fn } from "@/components/Num";
import { Foot, Masthead } from "@/components/note/Masthead";
import { Hash } from "@/components/note/Noted";

export const metadata: Metadata = { title: "Method" };

// F03's files are rewritten by every weekly refit; the band numbers here are those of the replay's pinned data manifest
// (1dc48c30…). So those files link to the commit that holds that data, not to main. test:out checks the commit.
const F08_DATA_COMMIT = "88b9d5f";
const blob = (p: string, ref = "main") => `${REPO_URL}/blob/${ref}/${p}`;
const h = parseHeadline(HEADLINE_JSON);

// Footnotes: each part's heading points at the documents it summarises; the number of closures in the band test has
// its own source. That number is F03's band_params.json fallback.n_closures (653 on data manifest 1dc48c30…), the
// same closures as the replay's headline.json n_closures. It is rendered from headline.json (the only one of the two
// files the site carries) and test:out checks it equals band_params.json at F08_DATA_COMMIT. "651" was F03's count
// before the 2026-12-07 refit (stale wording, owner review 2026-12-19).
const SRC = { band: 1, n: 2, risk: 3, cross: 4, evidence: 5 } as const;

interface Doc {
  n: number;
  name: string;
  what: string;
  main: [string, string];
  /** Commit the main link points at, if not main. */
  at?: string;
  more: [string, string][];
}
const DOCS: Doc[] = [
  { n: SRC.band, name: "How the band is sized and tested", what: "F03 band model", main: ["REPORT.md on GitHub", "py/results/f03/REPORT.md"], at: F08_DATA_COMMIT, more: [["F03 spec", "docs/specs/F03.md"], ["F04 spec (the registry)", "docs/specs/F04.md"]] },
  { n: SRC.risk, name: "Risk mode", what: "F05 market", main: ["the F05 spec on GitHub", "docs/specs/F05.md"], more: [["Aave V4 liquidation notes", "docs/notes/aave-v4-liquidation.md"]] },
  { n: SRC.cross, name: "The opening cross", what: "F06 cross and F07 keeper", main: ["the opening-cross notes on GitHub", "docs/notes/opening-cross.md"], more: [["F06 spec", "docs/specs/F06.md"], ["F07 workflow", "cre/README.md"]] },
  { n: SRC.evidence, name: "What has been tested", what: "F08 replay and the F09/F10 testnet runs", main: ["the F08 report on GitHub", "py/results/f08/REPORT.md"], more: [["Testnet demo", "docs/DEMO.md"], ["Decisions", "docs/DECISIONS.md"]] },
];

function Part({ id, title, fn, children }: { id: string; title: string; fn: number; children: React.ReactNode }) {
  return (
    <section className="panel" aria-labelledby={id} data-fn={fn}>
      <h2 id={id}>
        {title}
        <Fn n={fn} />
      </h2>
      {children}
    </section>
  );
}

// /method: how Gapguard works, in plain words, with the architecture figure (owner answer Q6). Static.
export default function Page() {
  return (
    <>
      <Masthead current="/method/" />
      <main className="column">
        <div className="page-title">
          <h1>How Gapguard works</h1>
          <p className="sub">
            Lending markets that take tokenized US stocks as collateral keep lending over the weekend, but their stock price
            feeds stop from Friday 20:00 to Sunday 20:00 ET. Borrowers can borrow against Friday&apos;s price while the real
            price moves, and when the feed reopens every liquidation the weekend created fires at once. Gapguard adds three
            parts around the frozen feed.
          </p>
        </div>

        <figure className="arch">
          <div className="hidden sm:block" dangerouslySetInnerHTML={{ __html: architectureSvg(false) }} />
          <div className="sm:hidden" style={{ maxWidth: 410 }} dangerouslySetInnerHTML={{ __html: architectureSvg(false, "narrow") }} />
          <figcaption>
            {TITLE}. Boxes on the raised tone run on chain, dashed boxes off chain. Also as a file:{" "}
            <a href="/architecture.svg">architecture.svg</a>.
          </figcaption>
        </figure>

        <Part id="band" title="1. A band for the weekend price" fn={SRC.band}>
          <p>
            At each checkpoint of the weekend (freeze, mid, late, resume) the CRE workflow writes a band [lo, hi] around the oracle&apos;s
            frozen price to the BandRegistry on chain. The band is sized from history so that the reopening price falls inside
            it about 95 times in 100: tested by leaving each of the{" "}
            <data value={String(h.n_closures)} data-src="band_params.fallback.n_closures" className="num">
              {h.n_closures}
            </data>
            <Fn n={SRC.n} /> past weekend and holiday closures out in turn. Weekend signals from venues that trade 24/7 were
            tested as a narrower band, but they were not narrow enough to replace the plain band from history, so that band
            ships everywhere.
          </p>
        </Part>

        <Part id="risk" title="2. Risk mode for new borrowing" fn={SRC.risk}>
          <p>
            While the feed is frozen, the GapguardOracle gives the market a borrow price no higher than the band&apos;s lower
            edge, so new loans assume the price may have fallen that far. A wide band, or a band the workflow marks STRESS,
            also cuts the collateral factor; a missing or stale band pauses new borrowing. Existing positions and the
            liquidation price are untouched: liquidation still uses the feed.
          </p>
        </Part>

        <Part id="cross" title="3. An opening cross at the reopen" fn={SRC.cross}>
          <p>
            From the freeze, anyone can place a limit bid for the collateral that may need selling. When the feed reopens, the
            keeper enlists every position that can be liquidated as a lot. When bids close, the book clears at one price for
            everyone, never below a floor set from the first band of the weekend; unsold collateral goes back to an ordinary
            liquidation, and what sold settles the debt. One price for all, instead of a race between liquidators at the first
            block.
          </p>
        </Part>

        <Part id="evidence" title="What has been tested" fn={SRC.evidence}>
          <p>
            The replay on the Headline page applies every weekend gap since 2015 to today&apos;s Aave V4 positions on Base,
            with and without Gapguard. On Robinhood Chain testnet the contracts ran three replayed weekends end to end, each
            matching the model&apos;s prediction exactly; the Weekend, Market and Cross pages show that deployment live. Both are
            labelled replays: a model of history, not evidence from real weekends.
          </p>
        </Part>

        <section className="panel" aria-labelledby="sources">
          <h2 id="sources">Sources</h2>
          <ol className="sources">
            {DOCS.slice(0, 1).map((d) => (
              <DocItem key={d.n} d={d} />
            ))}
            <li id={`src-${SRC.n}`}>
              <span className="src-name">Closures in the band test.</span> F03 band parameters, the fallback band&apos;s
              closure count · <a href={blob("py/params/band_params.json", F08_DATA_COMMIT)}>band_params.json on GitHub</a>
              <details>
                <summary>Verification details</summary>
                <dl>
                  <dt>Field</dt>
                  <dd>fallback.n_closures = {h.n_closures}</dd>
                  <dt>Data manifest</dt>
                  <dd>
                    <Hash v={h.data_manifest_sha256} n={16} full />
                  </dd>
                  <dt>Same as</dt>
                  <dd>the replay&apos;s headline.json n_closures, on the same manifest</dd>
                </dl>
              </details>
            </li>
            {DOCS.slice(1).map((d) => (
              <DocItem key={d.n} d={d} />
            ))}
          </ol>
        </section>
      </main>
      <Foot />
    </>
  );
}

function DocItem({ d }: { d: Doc }) {
  return (
    <li id={`src-${d.n}`}>
      <span className="src-name">{d.name}.</span> {d.what} · <a href={blob(d.main[1], d.at)}>{d.main[0]}</a>
      <details>
        <summary>More documents</summary>
        <dl>
          {d.more.map(([label, path]) => (
            <div key={path} className="contents">
              <dt>{label}</dt>
              <dd>
                <a href={blob(path)}>{path}</a>
              </dd>
            </div>
          ))}
        </dl>
      </details>
    </li>
  );
}
