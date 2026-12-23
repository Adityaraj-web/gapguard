// /timeline (F10b, D-028): testnet window 90000006 step by step, all 86 transactions linked. Static, from committed data.
import type { Metadata } from "next";
import { EXPLORER, REPO_URL } from "@/config/links";
import { SIM_SNAPSHOT } from "@/generated/simulator";
import { TL, TL_TXS } from "@/generated/timeline";
import { windowStrip } from "@/lib/gapstrip";
import { buildSteps, hms, PHASE_WORD, span, viewsOf, whatOf, windowOf, type Step, type Table } from "@/lib/timeline";
import { Fn } from "@/components/Num";
import { Foot, Masthead } from "@/components/note/Masthead";
import { TxLink } from "@/components/TxLink";
import { Stepper } from "./Stepper";

export const metadata: Metadata = {
  title: "Timeline",
  description: "One Gapguard test window on Robinhood Chain testnet, step by step, with every transaction linked.",
};

const SRC = { run: 1, times: 2, check: 3 } as const;
const DIR = "py/demo/runs/testnet/f10-acceptance-2025-04-04";
const blob = (p: string) => `${REPO_URL}/blob/main/${p}`;
const longDay = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const File = ({ n }: { n: string }) => <a href={blob(`${DIR}/${n}`)}>{n}</a>;

const steps = buildSteps(TL, TL_TXS);
const w = TL.window;
const clearAt = w.crossEndsAt - TL.settleBuffer;
const strip = windowStrip(windowOf(TL), TL.settleBuffer, NaN, false, {
  label: "Testnet window",
  source: "from the committed run files",
  marks: steps.map((s) => ({ name: String(s.n), t: s.from })),
});

function Numbers({ t }: { t: Table }) {
  return (
    <table className="tbl stack flat">
      <thead>
        <tr>
          {t.head.map((h, i) => (
            <th key={h} className={i ? "r" : undefined}>
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {t.rows.map((r) => (
          <tr key={r[0].t}>
            {r.map((c, i) => (
              <td key={i} className={i ? "r num" : undefined} data-label={i ? t.head[i] : undefined} title={c.title}>
                {c.t}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Txs({ s }: { s: Step }) {
  const list = (
    <ol className="txs">
      {s.txs.map((t) => (
        <li key={t.hash} data-status={t.status}>
          <span className="at num">{hms(t.time)}</span>
          <span className="what">
            {whatOf(t)} · <span className="mono">{t.fn}</span>
            {t.status === 0 && <strong> · reverted, as expected</strong>}
          </span>
          <TxLink hash={t.hash} />
        </li>
      ))}
    </ol>
  );
  return s.n === 0 ? (
    <details>
      <summary>The {s.txs.length} set-up transactions</summary>
      {list}
    </details>
  ) : (
    list
  );
}

export default function Page() {
  const c = TL.check;
  return (
    <>
      <Masthead current="/timeline/" />
      <main className="column wide">
        <noscript dangerouslySetInnerHTML={{ __html: "<style>#stepper-panel,.strip-current,.js-only{display:none}</style>" }} />
        <div className="page-title">
          <h1>One testnet window, step by step</h1>
          <p className="sub">
            What Gapguard did on Robinhood Chain testnet from the freeze to the last payout, on {longDay(new Date(w.freezeStart * 1000))}: all{" "}
            {TL_TXS.length} transactions of window {w.closureId}, in chain order.
          </p>
        </div>
        <p className="jump">
          <a href="#check">Jump to the result at the end</a>
        </p>
        <div className="honest">
          <p className="lead">This is a historical replay on testnet time; testnet values are not mainnet evidence.</p>
          <p>
            A weekend is squeezed into minutes here. The price moves are those of the closure of 4 April 2025, applied to prices of{" "}
            {longDay(new Date(`${SIM_SNAPSHOT}T00:00:00Z`))}. That closure was chosen by a stated rule to show the clearing path, not as
            evidence.
            <Fn n={SRC.run} />
          </p>
        </div>

        <section className="panel" aria-labelledby="axis" data-fn={SRC.times}>
          <h2 id="axis">
            The window in time
            <Fn n={SRC.times} />
          </h2>
          <Stepper views={viewsOf(TL, steps)} strip={strip} />
          <p className="after">
            Frozen at {hms(w.freezeStart)}, prices reopen from {hms(w.resumeAt)}, bidding closes at {hms(clearAt)}, the cross window ends at{" "}
            {hms(w.crossEndsAt)}. A circle marks the start of each step<span className="js-only">; the filled one is the step shown</span>. All times are block times in UTC.
          </p>
        </section>

        <section className="panel" aria-labelledby="steps" data-fn={SRC.run}>
          <h2 id="steps">
            The steps
            <Fn n={SRC.run} />
          </h2>
          <ol className="tl">
            {steps.map((s) => (
              <li key={s.n} id={`step-${s.n}`}>
                <h3>
                  {s.n}. {s.title}
                </h3>
                <p className="when">
                  <span className="num">{span(s)}</span> · phase <b>{PHASE_WORD[s.phase]}</b>
                </p>
                <p className="say">{s.text}</p>
                {s.tables.map((t) => (
                  <Numbers key={t.head[0]} t={t} />
                ))}
                <Txs s={s} />
              </li>
            ))}
          </ol>
        </section>

        <section className="panel" aria-labelledby="check" data-fn={SRC.check}>
          <h2 id="check">
            The check
            <Fn n={SRC.check} />
          </h2>
          <p className="note" id="closing">
            {c.exact ? (
              <>EXACT means that the contracts did what our own model predicted, to the last unit: {c.fields} fields compared, none different.</>
            ) : (
              <>Not exact: the contracts did not do what our own model predicted, over {c.fields} fields compared.</>
            )}{" "}
            It checks the implementation; it is not outside proof. {c.held} of {c.invariants} accounting checks held after the run. No outside bid was
            in this window.
          </p>
        </section>

        <section className="panel" aria-labelledby="sources">
          <h2 id="sources">Sources</h2>
          <ol className="sources">
            <li id={`src-${SRC.run}`}>
              <span className="src-name">The run.</span> Values read from the chain after the run · <File n="observed.json" />; the transactions ·{" "}
              <File n="txs.json" />; the model&apos;s prediction, for the roles and the health factor at the frozen price · <File n="prediction.json" />
            </li>
            <li id={`src-${SRC.times}`}>
              <span className="src-name">Times and chain evidence.</span> Block times, function names, the reopened prices and the amount of the
              refused borrow, read from the chain on {longDay(new Date(TL.readAt * 1000))} · <File n="tx_times.json" />; the window · <File n="window.json" />. Every
              link opens the transaction on <a href={EXPLORER}>the chain&apos;s explorer</a>
            </li>
            <li id={`src-${SRC.check}`}>
              <span className="src-name">The check.</span> <File n="compare.json" />, <File n="invariants.json" />
            </li>
          </ol>
        </section>
      </main>
      <Foot wide />
    </>
  );
}
