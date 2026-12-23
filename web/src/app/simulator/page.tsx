// /simulator (F10b, D-028): clear a real closure's opening cross with your own bids. Static: the shell, labels and
// sources are rendered at build time; Simulator is the only client component and reads only committed data.
import type { Metadata } from "next";
import { REPO_URL } from "@/config/links";
import { SIM_F08_RUN, SIM_SNAPSHOT } from "@/generated/simulator";
import { Fn } from "@/components/Num";
import { Foot, Masthead } from "@/components/note/Masthead";
import { Hash } from "@/components/note/Noted";
import { Simulator } from "./Simulator";
import { SRC } from "./sources";

export const metadata: Metadata = {
  title: "Simulator",
  description: "Place bids in the opening cross of a real market closure and see it clear, by the contracts' own rules.",
};

const blob = (p: string) => `${REPO_URL}/blob/main/${p}`;
const snapshot = new Date(`${SIM_SNAPSHOT}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

function File({ p }: { p: string }) {
  return <a href={blob(p)}>{p.split("/").slice(-2).join("/")}</a>;
}

export default function Page() {
  return (
    <>
      <Masthead current="/simulator/" />
      <main className="column wide">
        <div className="page-title">
          <h1>Clear a real closure&apos;s opening cross</h1>
          <p className="sub">
            When stock prices reopen after a weekend, Gapguard sells the collateral of every borrower who can be liquidated in
            one auction, at one price. Place your own bids and see how it clears.
          </p>
        </div>
        <div className="honest">
          <p className="lead">Simulation using the same maths as the contracts. Nothing here is sent to a chain.</p>
          <p>
            The set-up is a historical replay on testnet time; testnet values are not mainnet evidence. The prices are not the
            closure&apos;s own: its gap is applied to prices of {snapshot}.
            <Fn n={SRC.setup} />
          </p>
        </div>
        <Simulator />
        <section className="panel" aria-labelledby="sources">
          <h2 id="sources">Sources</h2>
          <ol className="sources">
            <li id={`src-${SRC.setup}`}>
              <span className="src-name">The set-up.</span> The F09 demo scenarios and what the model predicted for them: prices,
              band, lots and the model&apos;s bids · <File p="py/demo/scenarios/2025-04-04.json" />,{" "}
              <File p="py/demo/scenarios/2020-03-13.json" />, <File p="py/demo/runs/testnet/2025-04-04/prediction.json" />,{" "}
              <File p="py/demo/runs/testnet/2020-03-13/prediction.json" />
            </li>
            <li id={`src-${SRC.rules}`}>
              <span className="src-name">The rules.</span> Clearing, fills, tick size, minimum bid and bid cap as in the deployed
              contract, settlement as in the market · <File p="contracts/src/cross/OpeningCross.sol" />,{" "}
              <File p="contracts/src/cross/CrossMath.sol" />, <File p="contracts/src/market/GapguardMarket.sol" />. The highest
              liquidation bonus · <File p="contracts/script/config/market.json" />
            </li>
            <li id={`src-${SRC.testnet}`}>
              <span className="src-name">The testnet result.</span> Robinhood Chain testnet, windows 90000002 and 90000001, read
              from the chain after each run · <File p="py/demo/runs/testnet/2025-04-04/observed.json" />,{" "}
              <File p="py/demo/runs/testnet/2020-03-13/observed.json" />
            </li>
            <li id={`src-${SRC.f08}`}>
              <span className="src-name">The F08 replay.</span> Run <Hash v={SIM_F08_RUN} /> ·{" "}
              <a href={blob(`py/results/f08/runs/${SIM_F08_RUN}.csv`)}>the run&apos;s per-closure table on GitHub</a>
            </li>
          </ol>
        </section>
      </main>
      <Foot wide />
    </>
  );
}
