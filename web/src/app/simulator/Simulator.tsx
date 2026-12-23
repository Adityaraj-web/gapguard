"use client";
// The simulator: choose a cross, place bids, see it clear beside what the testnet did. All maths and rules are in
// lib/simulator.ts; this file holds markup and the form's text. It reads no chain, no storage and sends nothing. The
// first render (2025-04-04, TSLA, the testnet's own book) is in the HTML, so it reads without JavaScript.
import { useReducer, useState, type FormEvent } from "react";
import { SIM_CONST as K, SIM_CROSSES, SIM_F08 } from "@/generated/simulator";
import { MODE, MODE_NAME } from "@/lib/cross";
import { cut, fixed, intGroup, pct2, plain, tokenExact, usd8, usd8Exact } from "@/lib/format";
import {
  bookOf, checkBudget, checkPrice, compare, keyOf, modeWords, outcome, premium, priceAt, quickPicks, reduce, runCross, START, TOP_TICK, USDC,
  type Action, type Book, type Field, type Sim,
} from "@/lib/simulator";
import type { BidResult, Scenario, SimCross } from "@/lib/simtypes";
import { Fn } from "@/components/Num";
import { PriceLanes, type Lane } from "@/components/PriceLanes";
import { TxLink } from "@/components/TxLink";
import { SRC } from "./sources";

const DAY: Record<Scenario, string> = { "2025-04-04": "4 April 2025", "2020-03-13": "13 March 2020" };
const Usdc = ({ v }: { v: bigint }) => (
  <span className="num" title={`${fixed(v, 6, 6)} ${USDC}`}>
    {cut(v, 6, 2, USDC)}
  </span>
);
const Tok = ({ v, t }: { v: bigint; t: string }) => (
  <span className="num" title={`${tokenExact(v)} ${t}`}>
    {cut(v, 18, 4, t)}
  </span>
);
const Price = ({ v }: { v: bigint }) => (
  <span className="num" title={usd8Exact(v)}>
    {usd8(v)}
  </span>
);
const ticksOver = (n: number) => (n === 0 ? "the floor" : `floor + ${n} tick${n === 1 ? "" : "s"}`);

export function Simulator() {
  const [state, send] = useReducer(reduce, START);
  const c = SIM_CROSSES.find((x) => x.scenario === state.scenario && x.asset === state.asset)!;
  const book = bookOf(state);
  const sim = runCross(c, K, book);
  const blocked = c.resume < sim.floor;
  return (
    <>
      <div className="choose">
        <fieldset>
          <legend>Closure</legend>
          {(["2025-04-04", "2020-03-13"] as const).map((s) => (
            <label className="opt" key={s}>
              <input type="radio" name="closure" checked={state.scenario === s} onChange={() => send({ type: "scenario", scenario: s })} />
              {DAY[s]}
            </label>
          ))}
        </fieldset>
        <fieldset>
          <legend>Asset</legend>
          {(["TSLA", "AMZN"] as const).map((a) => (
            <label className="opt" key={a}>
              <input type="radio" name="asset" checked={state.asset === a} onChange={() => send({ type: "asset", asset: a })} />
              {a}
            </label>
          ))}
        </fieldset>
      </div>
      {c.scenario === "2025-04-04" ? (
        <p className="note" id="closure-label">
          This closure was chosen by a stated rule to show the clearing path, not as evidence.
        </p>
      ) : (
        <p className="note" id="closure-label">
          On this closure the floor stands above the reopened price, so no bidder in the model bids and nothing sells. Filling
          the cross means paying more than the reopened price. This is open question O-12; the simulator is not evidence for any
          fix.
        </p>
      )}

      <section className="panel" aria-labelledby="setup" data-fn={SRC.setup}>
        <h2 id="setup">
          The set-up: {c.asset}, {DAY[c.scenario]}
          <Fn n={SRC.setup} />
        </h2>
        <PriceLanes label={`Prices of the ${c.asset} cross.`} floor={sim.floor} lanes={lanesOf(c, sim, book)} />
        <h3>For sale: collateral of borrowers who can be liquidated at the reopened price</h3>
        <table className="tbl stack flat">
          <thead>
            <tr>
              <th>Borrower</th>
              <th className="r">Debt to repay</th>
              <th className="r">Collateral for sale</th>
            </tr>
          </thead>
          <tbody>
            {c.lots.map((l) => (
              <tr key={l.role}>
                <td>{l.role}, a seeded test position</td>
                <td className="r" data-label="Debt to repay">
                  <Usdc v={l.repay} />
                </td>
                <td className="r" data-label="Collateral for sale">
                  <Tok v={l.seized} t={c.asset} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <div className="two panel">
        <section aria-labelledby="bids" data-fn={SRC.rules}>
          <h2 id="bids">
            The bids
            <Fn n={SRC.rules} />
          </h2>
          <noscript>
            <p className="note">Choosing a cross and placing bids need JavaScript. The set-up, the result and the testnet comparison on this page do not.</p>
          </noscript>
          <ModelBids c={c} on={book.modelOn} send={send} />
          <h3>Your bids</h3>
          {book.bids.length === 0 ? (
            <p className="muted">None yet.</p>
          ) : (
            <ul className="bidlist">
              {book.bids.map((b) => (
                <li key={b.id}>
                  <span>
                    <Price v={priceAt(c, b.tick)} /> · <Usdc v={b.budget} />
                  </span>
                  <button
                    type="button"
                    className="btn small"
                    aria-label={`Remove your bid at ${usd8(priceAt(c, b.tick))} for ${cut(b.budget, 6, 2, USDC)}`}
                    onClick={() => send({ type: "remove", id: b.id })}
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          <Form key={keyOf(state)} c={c} book={book} send={send} />
        </section>
        <Result c={c} sim={sim} blocked={blocked} />
      </div>

      <Comparison c={c} sim={sim} book={book} />
      <F08 scenario={c.scenario} />
    </>
  );
}

function lanesOf(c: SimCross, s: Sim, book: Book): Lane[] {
  const list = (ps: bigint[]) => [...new Set(ps)].sort((a, b) => (a < b ? -1 : 1));
  const yours = list(book.bids.map((b) => priceAt(c, b.tick)));
  const sells = s.price > 0n;
  return [
    { name: "Weekend band", kind: "band", at: [c.lo, c.anchor, c.hi], text: `${usd8(c.lo)} – ${usd8(c.hi)}` },
    { name: "Floor", kind: "line", at: [s.floor], text: usd8(s.floor) },
    { name: "Reserve", kind: "line", at: [s.reserve], text: usd8(s.reserve) },
    { name: "Reopened price", kind: "dot", at: [c.resume], text: usd8(c.resume) + (c.resume < s.floor ? ", under the floor" : "") },
    { name: "Clearing price", kind: "diamond", at: sells ? [s.price] : [], text: sells ? usd8(s.price) : "nothing sells" },
    ...(yours.length ? [{ name: "Your bids", kind: "ticks" as const, at: yours, text: yours.length === 1 ? usd8(yours[0]) : `${usd8(yours[0])} – ${usd8(yours.at(-1)!)}` }] : []),
  ];
}

function ModelBids({ c, on, send }: { c: SimCross; on: boolean; send: (a: Action) => void }) {
  if (c.modelBids.length === 0)
    return (
      <>
        <h3>The model&apos;s bids</h3>
        <p className="muted">
          None. The model&apos;s bidders buy only where they can resell in the pools at a profit, and here the floor is above the
          reopened price.
        </p>
      </>
    );
  return (
    <>
      <h3>The model&apos;s bids</h3>
      <ul className="bidlist">
        {c.modelBids.map((b) => (
          <li key={b.role}>
            <span className={on ? undefined : "muted"}>
              <Price v={priceAt(c, b.tick)} /> · <Usdc v={b.budget} />
              {on ? "" : " · left out"}
            </span>
          </li>
        ))}
      </ul>
      <label className="opt">
        <input type="checkbox" checked={on} onChange={(e) => send({ type: "model", on: e.target.checked })} />
        Include the model&apos;s bids
      </label>
      <p className="hint">A pool-arbitrage bidder from the model in the main backtest (F08). Its bid is fixed and does not react to yours.</p>
    </>
  );
}

function Form({ c, book, send }: { c: SimCross; book: Book; send: (a: Action) => void }) {
  const picks = quickPicks(c, book);
  const first = picks.find((p) => p.ids.includes("reopened") && p.tick !== null)?.tick ?? 0;
  const [price, setPrice] = useState(() => plain(priceAt(c, first), 8));
  const [last, setLast] = useState(first); // the last valid tick: where the tick buttons start from
  const [budget, setBudget] = useState("100");
  const [tried, setTried] = useState(false);
  const pc = checkPrice(c, price);
  const bc = checkBudget(c, K, book, budget);

  const type = (text: string) => {
    setPrice(text);
    const r = checkPrice(c, text);
    if (r.ok) setLast(r.tick);
  };
  const pick = (tick: number) => type(plain(priceAt(c, tick), 8));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!pc.ok || !bc.ok) return setTried(true);
    setTried(false);
    send({ type: "add", tick: pc.tick, budget: bc.value });
  };
  const at = pc.ok ? priceAt(c, pc.tick) : 0n;
  const gap = at > c.resume ? at - c.resume : c.resume - at;
  const priceError = !pc.ok && (price.trim() !== "" || tried);
  const budgetError = !bc.ok && (budget.trim() !== "" || tried);
  const off = picks.filter((p) => p.tick === null);
  return (
    <form className="bidform" onSubmit={submit} noValidate aria-label="Place a simulated bid">
      <div>
        <label className="lbl" htmlFor="sim-price">
          Highest price you pay per {c.asset}, USD
        </label>
        <input
          id="sim-price" className="field w-full num" inputMode="decimal" autoComplete="off" value={price} onChange={(e) => type(e.target.value)}
          aria-invalid={priceError} aria-describedby="sim-price-h"
        />
        <div id="sim-price-h" aria-live="polite">
          {priceError && !pc.ok ? (
            <>
              <p className="err">{pc.message}</p>
              {pc.fixes.length > 0 && (
                <div className="row mt-2">
                  {pc.fixes.map((t) => (
                    <button key={t} type="button" className="btn small" onClick={() => pick(t)}>
                      Use {usd8Exact(priceAt(c, t))}
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : pc.ok ? (
            <p className="hint">
              {pc.clamped ? `Counts as the top tick, ${usd8(priceAt(c, TOP_TICK))}. ` : ""}
              {ticksOver(pc.tick)}
              {gap === 0n ? ", the reopened price" : `, ${pct2(gap, c.resume)} ${at > c.resume ? "above" : "below"} the reopened price`}
            </p>
          ) : null}
        </div>
      </div>
      <div className="row" role="group" aria-label="Move the price by ticks">
        {[-10, -1, 1, 10].map((d) => (
          <button
            key={d} type="button" className="btn small num" disabled={d < 0 ? last === 0 : last === TOP_TICK}
            aria-label={`${Math.abs(d)} tick${Math.abs(d) === 1 ? "" : "s"} ${d < 0 ? "down" : "up"}`}
            onClick={() => pick(Math.min(TOP_TICK, Math.max(0, last + d)))}
          >
            {d < 0 ? "−" : "+"}
            {Math.abs(d)}
          </button>
        ))}
      </div>
      <div>
        <div className="row" role="group" aria-label="Quick prices">
          {picks.map((p) => (
            <button
              key={p.ids[0]} type="button" className="btn small" disabled={p.tick === null} aria-describedby={p.tick === null ? "sim-pick-why" : undefined}
              onClick={() => p.tick !== null && pick(p.tick)}
            >
              {p.label}
            </button>
          ))}
        </div>
        {off.length > 0 && (
          <p className="hint" id="sim-pick-why">
            {off[0].reason}
          </p>
        )}
      </div>
      <div>
        <label className="lbl" htmlFor="sim-budget">
          Budget, {USDC}
        </label>
        <input
          id="sim-budget" className="field w-full num" inputMode="decimal" autoComplete="off" value={budget} onChange={(e) => setBudget(e.target.value)}
          aria-invalid={budgetError} aria-describedby="sim-budget-h"
        />
        <div id="sim-budget-h" aria-live="polite">
          {budgetError && !bc.ok ? <p className="err">{bc.message}</p> : <p className="hint">At least {cut(K.minBidBudget, 6, 2, USDC)}.</p>}
        </div>
      </div>
      <div className="row">
        <button type="submit" className="btn primary">
          Add this bid
        </button>
        <button type="button" className="btn" onClick={() => send({ type: "reset" })}>
          Reset this cross
        </button>
      </div>
    </form>
  );
}

function Result({ c, sim, blocked }: { c: SimCross; sim: Sim; blocked: boolean }) {
  const over = premium(sim.price, c.resume);
  const sells = sim.sold > 0n;
  return (
    <section aria-labelledby="result" data-fn={SRC.rules}>
      <h2 id="result">
        The result
        <Fn n={SRC.rules} />
      </h2>
      <p className="font-semibold mb-4">Simulation using the same maths as the contracts. Nothing here is sent to a chain.</p>
      <p className="verdict" role="status" aria-live="polite" id="verdict">
        {sells ? (
          <>
            The cross clears at <Price v={sim.price} />. It sells <Tok v={sim.sold} t={c.asset} /> of <Tok v={sim.supply} t={c.asset} /> and raises{" "}
            <Usdc v={sim.raised} />; {modeWords(sim.mode, [...sim.model, ...sim.visitor].filter((b) => b.price === sim.price).length)}.
          </>
        ) : (
          <>
            Nothing sells: {modeWords(sim.mode, 0)}. All <Tok v={sim.supply} t={c.asset} /> go back to the borrowers.
          </>
        )}
      </p>
      {sim.visitor.length > 0 && (
        <>
          <h3>Your bids</h3>
          <table className="tbl stack flat" id="your-results">
            <thead>
              <tr>
                <th>Bid</th>
                <th className="r">Received</th>
                <th className="r">Spent</th>
                <th className="r">Refunded</th>
              </tr>
            </thead>
            <tbody>
              {sim.visitor.map((b) => (
                <BidRow key={b.id} b={b} c={c} over={over} blocked={blocked} />
              ))}
            </tbody>
          </table>
        </>
      )}
      <h3>The borrowers</h3>
      {/* one column per borrower: a cross here has at most two lots, so this fits every width */}
      <table className="tbl" id="settlements">
        <thead>
          <tr>
            <th>Borrower</th>
            {sim.settlements.map((s) => (
              <th className="r" scope="col" key={s.role} style={{ textTransform: "none" }}>
                {s.role}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {(
            [
              ["Debt repaid", "paid"],
              ["Debt left", "unpaid"],
              ["Surplus paid out", "surplus"],
              ["Collateral back", "returned"],
            ] as const
          ).map(([name, k]) => (
            <tr key={k}>
              <td>{name}</td>
              {sim.settlements.map((s) => (
                <td className="r" key={s.role}>
                  {k === "returned" ? <Tok v={s[k]} t={c.asset} /> : <Usdc v={s[k]} />}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {sim.settlements.some((s) => s.unpaid > 0n) && (
        <p className="after">Debt still open after the cross goes to an ordinary liquidation once the cross window ends. That part is not simulated.</p>
      )}
    </section>
  );
}

function BidRow({ b, c, over, blocked }: { b: BidResult; c: SimCross; over: string | null; blocked: boolean }) {
  const filled = b.collateral > 0n;
  return (
    <>
      <tr className={filled && over ? "has-sub" : undefined}>
        <td>
          <Price v={b.price} />
          <span className="sub">{outcome(b)}</span>
        </td>
        <td className="r" data-label="Received">
          <Tok v={b.collateral} t={c.asset} />
        </td>
        <td className="r" data-label="Spent">
          <Usdc v={b.spent} />
        </td>
        <td className="r" data-label="Refunded">
          <Usdc v={b.refund} />
        </td>
      </tr>
      {filled && over && (
        <tr className="sub">
          <td colSpan={4}>
            <strong className="premium">This bid would pay {over} more than the reopened price.</strong>
            {blocked && " It fills only because it overpays. This is open question O-12; the simulator is not evidence for any fix."}
          </td>
        </tr>
      )}
    </>
  );
}

const NAME: Record<string, string> = {
  supply: "Collateral for sale", floor: "Floor", tickSize: "Tick size", reserve: "Reserve", mode: "How it cleared", price: "Clearing price",
  sold: "Sold", raised: "Raised", usdcDust: "Rounding left over, USDC", collateralDust: "Rounding left over, collateral", modelBids: "Model bids", lots: "Lots",
};
const BID_NAME: Record<string, string> = { tick: "tick", price: "price", budget: "budget", collateral: "received", spent: "spent", refund: "refunded" };
const LOT_NAME: Record<string, string> = {
  sold: "collateral sold", proceeds: "proceeds", returned: "collateral back", paid: "debt repaid", unpaid: "debt left", surplus: "surplus",
};
const MAIN = new Set(["cross mode", "cross price", "cross sold", "cross raised", "bid collateral", "bid spent", "bid refund", "lot paid", "lot unpaid", "lot surplus", "lot returned"]);
const nameOf = (f: Field) =>
  f.group === "cross" ? NAME[f.key] : f.group === "bid" ? `Model's bid, ${BID_NAME[f.key]}` : `Borrower ${f.role}, ${LOT_NAME[f.key]}`;

/** `atPrice`: the bids at the clearing price in this column's book (only the mode's words need it). */
function Shown({ f, v, asset, atPrice }: { f: Field; v: bigint; asset: string; atPrice: number }) {
  const k = `${f.group} ${f.key}`;
  if (k === "cross mode") return <span className="words" title={MODE_NAME[Number(v)]}>{modeWords(Number(v), atPrice)}</span>;
  if (k === "cross price") return v === 0n ? <>none</> : <Price v={v} />;
  if (["cross sold", "bid collateral", "lot returned"].includes(k)) return <Tok v={v} t={asset} />;
  return <Usdc v={v} />;
}

function Comparison({ c, sim, book }: { c: SimCross; sim: Sim; book: Book }) {
  const { fields, differ, equal } = compare(c, sim, book);
  const none = <span className="muted">not in this simulation</span>;
  const chainPrice = fields.find((f) => f.group === "cross" && f.key === "price")!.chain;
  const atSim = [...sim.model, ...sim.visitor].filter((b) => b.price === sim.price).length;
  const atChain = c.modelBids.filter((b) => priceAt(c, b.tick) === chainPrice).length;
  return (
    <section className="panel" aria-labelledby="compare" data-fn={SRC.testnet}>
      <h2 id="compare">
        Beside the testnet result
        <Fn n={SRC.testnet} />
      </h2>
      <p className="note" id="equality">
        {equal ? (
          <strong>Equal to the testnet result in all {fields.length} integers.</strong>
        ) : differ === 0 ? (
          <>Your changes to the book change none of the {fields.length} compared fields.</>
        ) : (
          <>
            Your changes to the book change {differ} of the {fields.length} compared fields.
          </>
        )}{" "}
        {!equal && "The testnet column is what the chain did without them. "}
        The chain cleared this cross in window {c.window}, in <TxLink hash={c.clearTx} />.
      </p>
      <table className="tbl stack flat mt-6">
        <thead>
          <tr>
            <th>Field</th>
            <th className="r">Simulation</th>
            <th className="r">Testnet</th>
          </tr>
        </thead>
        <tbody>
          {fields
            .filter((f) => MAIN.has(`${f.group} ${f.key}`))
            .map((f) => (
              <tr key={`${f.group} ${f.role} ${f.key}`} data-differs={f.equal ? undefined : ""}>
                <td>
                  {nameOf(f)}
                  {f.equal ? null : <span className="differs"> differs</span>}
                </td>
                <td className="r" data-label="Simulation">
                  {f.sim === null ? none : <Shown f={f} v={f.sim} asset={c.asset} atPrice={atSim} />}
                </td>
                <td className="r" data-label="Testnet">
                  <Shown f={f} v={f.chain} asset={c.asset} atPrice={atChain} />
                </td>
              </tr>
            ))}
        </tbody>
      </table>
      <details className="exact">
        <summary>All {fields.length} compared fields, as the contract&apos;s integers</summary>
        <table className="tbl stack flat" id="all-fields">
          <thead>
            <tr>
              <th>Field</th>
              <th className="r">Simulation</th>
              <th className="r">Testnet</th>
            </tr>
          </thead>
          <tbody>
            {fields.map((f) => (
              <tr key={`${f.group} ${f.role} ${f.key}`} data-differs={f.equal ? undefined : ""}>
                <td>
                  {nameOf(f)}
                  {f.equal ? null : <span className="differs"> differs</span>}
                </td>
                <td className="r x num" data-label="Simulation">
                  {f.sim === null ? none : f.sim.toString()}
                </td>
                <td className="r x num" data-label="Testnet">
                  {f.chain.toString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="after">Units: prices have 8 decimals, USDC 6, tokens 18. Your own bids are not counted here.</p>
      </details>
      {c.scenario === "2025-04-04" && <p className="after">The same cross ran again in window 90000006 and gave the same integers.</p>}
    </section>
  );
}

const usd2 = (x: number) => {
  const [w, f] = x.toFixed(2).split(".");
  return `$${intGroup(Number(w))}.${f}`;
};
function F08({ scenario }: { scenario: Scenario }) {
  const r = SIM_F08[scenario];
  const by = (m: number) => Object.entries(r.modes).filter(([, x]) => x === m).map(([t]) => t);
  const bought = Object.entries(r.modes).filter(([, x]) => x !== MODE.NO_DEMAND && x !== MODE.NO_SUPPLY).map(([t]) => t);
  return (
    <section className="panel" aria-labelledby="f08" data-fn={SRC.f08}>
      <h2 id="f08">
        A different book: the same closure in the main backtest (F08)
        <Fn n={SRC.f08} />
      </h2>
      <p className="prose">
        F08 replays this closure on real Aave positions across seven tokens, not on the six test positions used here, so its
        amounts cannot be compared with the ones above. It had {r.crosses} crosses with collateral for sale, worth{" "}
        <span className="num">{usd2(r.offeredUsd)}</span>, and sold <span className="num">{usd2(r.soldUsd)}</span>.{" "}
        {r.floorBlocked === r.crosses
          ? `All ${r.crosses} were blocked by a floor above the reopened price.`
          : `${bought.join(", ")} sold; ${by(MODE.NO_DEMAND).join(" and ")} had no bid.`}
        {r.underMinBidUsd !== null &&
          ` The collateral of ${by(MODE.NO_DEMAND).join(" and ")} was worth only ${usd2(r.underMinBidUsd)} in total, less than the smallest bid the contract takes (${cut(K.minBidBudget, 6, 0, "USDC")}).`}
      </p>
    </section>
  );
}
