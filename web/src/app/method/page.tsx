import type { Metadata } from "next";
import { architectureSvg, TITLE } from "@/lib/architecture";
import { REPO_URL } from "@/config/chain";

export const metadata: Metadata = { title: "Method" };

const blob = (p: string) => `${REPO_URL}/blob/main/${p}`;
const H2 = { fontSize: 18, lineHeight: "28px", fontWeight: 600, margin: "0 0 8px" } as const;

function Part({ id, title, children, links }: { id: string; title: string; children: React.ReactNode; links: [string, string][] }) {
  return (
    <section className="mb-10 prose" aria-labelledby={id}>
      <h2 id={id} style={H2}>
        {title}
      </h2>
      {children}
      <p className="meta mt-2 mb-0">
        Read more:{" "}
        {links.map(([label, path], i) => (
          <span key={path}>
            {i > 0 ? " · " : ""}
            <a href={blob(path)}>{label}</a>
          </span>
        ))}
      </p>
    </section>
  );
}

// /method: how Gapguard works, in plain words, with the architecture figure (owner answer Q6). Static.
export default function Page() {
  return (
    <>
      <header className="mb-10 prose">
        <h1 style={{ fontSize: 30, lineHeight: "38px", fontWeight: 600, margin: 0 }}>How Gapguard works</h1>
        <p className="mt-6 mb-0" style={{ fontSize: 17, lineHeight: "28px" }}>
          Lending markets that take tokenized US stocks as collateral keep lending over the weekend, but their stock price
          feeds stop from Friday 20:00 to Sunday 20:00 ET. Borrowers can borrow against Friday&apos;s price while the real
          price moves, and when the feed reopens every liquidation the weekend created fires at once. Gapguard adds three
          parts around the frozen feed.
        </p>
      </header>

      <figure className="panel mb-10 m-0">
        <div className="hidden sm:block" style={{ maxWidth: 910 }} dangerouslySetInnerHTML={{ __html: architectureSvg(false) }} />
        <div className="sm:hidden" style={{ maxWidth: 410 }} dangerouslySetInnerHTML={{ __html: architectureSvg(false, "narrow") }} />
        <figcaption className="meta mt-2">
          {TITLE}. Solid boxes run on chain, dashed boxes off chain. Also as a file:{" "}
          <a href="/architecture.svg">architecture.svg</a>.
        </figcaption>
      </figure>

      <Part
        id="band"
        title="1. A band for the weekend price"
        links={[["F03 report", "py/results/f03/REPORT.md"], ["F03 spec", "docs/specs/F03.md"], ["F04 spec", "docs/specs/F04.md"]]}
      >
        <p className="m-0">
          At each checkpoint of the weekend (freeze, mid, late, resume) the CRE workflow writes a band [lo, hi] around the
          last close to the BandRegistry on chain. The band is sized from history so that the reopening price falls inside
          it about 95 times in 100: tested by leaving each of 651 past closures out in turn. Weekend signals from venues that
          trade 24/7 were tested as a narrower band, but they were not narrow enough to replace the plain band from history,
          so that band ships everywhere.
        </p>
      </Part>

      <Part
        id="risk"
        title="2. Risk mode for new borrowing"
        links={[["F05 spec", "docs/specs/F05.md"], ["Liquidation notes", "docs/notes/aave-v4-liquidation.md"]]}
      >
        <p className="m-0">
          While the feed is frozen, the GapguardOracle gives the market a borrow price no higher than the band&apos;s lower
          edge, so new loans assume the price may have fallen that far. A wide band, or a band the workflow marks STRESS,
          also cuts the collateral factor; a missing or stale band pauses new borrowing. Existing positions and the
          liquidation price are untouched: liquidation still uses the feed.
        </p>
      </Part>

      <Part
        id="cross"
        title="3. An opening cross at the reopen"
        links={[["Opening cross notes", "docs/notes/opening-cross.md"], ["F06 spec", "docs/specs/F06.md"], ["F07 workflow", "cre/README.md"]]}
      >
        <p className="m-0">
          From the freeze, anyone can place a limit bid for the collateral that may need selling. When the feed reopens, the
          keeper enlists every position that can be liquidated as a lot. When bids close, the book clears at one price for
          everyone, never below a floor set from the first band of the weekend; unsold collateral goes back to an ordinary
          liquidation, and what sold settles the debt. One price for all, instead of a race between liquidators at the first
          block.
        </p>
      </Part>

      <Part
        id="evidence"
        title="What has been tested"
        links={[["F08 replay report", "py/results/f08/REPORT.md"], ["Testnet demo", "docs/DEMO.md"], ["Decisions", "docs/DECISIONS.md"]]}
      >
        <p className="m-0">
          The replay on the Headline page applies every weekend gap since 2015 to today&apos;s Aave V4 positions on Base,
          with and without Gapguard. On Robinhood Chain testnet the contracts ran three replayed weekends end to end, each
          matching the model&apos;s prediction exactly; the Weekend, Market and Cross pages show that deployment live. Both are
          labelled replays: a model of history, not evidence from real weekends.
        </p>
      </Part>
    </>
  );
}
