// /timeline's steps (F10b spec §5): the 86 transactions of testnet window 90000006 grouped into eleven steps, each with
// what happened, its numbers and its phase. Pure; every number comes from generated/timeline.ts. Text is built once, here,
// so the page and the stepper cannot disagree.
import { cut, fixed, hf4, pct2, tokenExact, usd8, usd8Exact } from "./format";
import { clearAtOf, phaseAt, type Phase, type Window } from "./schedule";
import { modeWords } from "./simulator";
import type { Asset, Checkpoint, Tl, TlTx } from "./simtypes";

/** txs.json's step labels, exactly, to the spec's steps. */
const STEP_OF: Readonly<Record<string, number>> = {
  reset: 0, "anchor TSLA": 0, "anchor AMZN": 0, seed: 0, "schedule-demo": 0,
  "cre band freeze": 1,
  "frozen bid + withdraw": 2,
  "over-borrow (expected revert)": 3,
  "cre band mid": 4, "cre band late": 4, "cre band resume": 4,
  "reopen TSLA": 5, "reopen AMZN": 5,
  "cre enlist": 6,
  "bids TSLA": 7, "bids AMZN": 7,
  "cre clear": 8,
  "claims 0xD78c40": 9, "claims 0x786473": 9,
  "withdraw surplus": 10, "sweep dust AMZN": 10, "sweep dust TSLA": 10,
};
export function stepOf(label: string): number {
  const n = Object.hasOwn(STEP_OF, label) ? STEP_OF[label] : undefined;
  if (n === undefined) throw new Error(`timeline: unknown step label ${JSON.stringify(label)}`);
  return n;
}

export interface Cell {
  t: string;
  /** The exact value, when `t` is cut. */
  title?: string;
}
export interface Table {
  head: readonly string[];
  /** The first cell names the row; the others are numbers. */
  rows: readonly (readonly Cell[])[];
}
export interface Step {
  n: number;
  title: string;
  text: string;
  phase: Phase;
  from: number;
  to: number;
  tables: readonly Table[];
  txs: readonly TlTx[];
}

export const ASSETS: readonly Asset[] = ["TSLA", "AMZN"];
export const PHASE_WORD: Readonly<Record<Phase, string>> = { OPEN: "open", FROZEN: "frozen", RESUMING: "reopening" };
export const hms = (t: number): string => new Date(t * 1000).toISOString().slice(11, 19);
export const span = (s: { from: number; to: number }): string => (s.from === s.to ? hms(s.from) : `${hms(s.from)} – ${hms(s.to)}`);
export const windowOf = (d: Tl): Window => ({ ...d.window, closureId: BigInt(d.window.closureId) });

const say = (t: string): Cell => ({ t });
export const price = (v: bigint): Cell => ({ t: usd8(v), title: usd8Exact(v) });
export const usdc = (v: bigint): Cell => ({ t: cut(v, 6, 2, "test USDC"), title: `${fixed(v, 6, 6)} test USDC` });
export const token = (v: bigint, a: Asset): Cell => ({ t: cut(v, 18, 4, a), title: `${tokenExact(v)} ${a}` });
const hf = (v: bigint): Cell => ({ t: hf4(v), title: fixed(v, 18, 18) });
export const range = (b: { lo: bigint; hi: bigint }): Cell => ({ t: `${usd8(b.lo)} – ${usd8(b.hi)}`, title: `${usd8Exact(b.lo)} – ${usd8Exact(b.hi)}` });
const change = (from: bigint, to: bigint) => `${to < from ? "−" : "+"}${pct2(to < from ? from - to : to - from, from)}`;

/** What a transaction did, from its label: the steps' own words, not the runner's. */
export function whatOf(t: TlTx): string {
  if (t.asset) return `clear ${t.asset}`;
  if (t.label === "over-borrow (expected revert)") return "borrow above the limit";
  if (t.label === "frozen bid + withdraw") return "bid while frozen";
  if (t.label === "schedule-demo") return "schedule the window";
  if (t.label.startsWith("anchor ")) return `frozen price, ${t.label.slice(7)}`;
  if (t.label.startsWith("claims ")) return "bidder's claim";
  if (t.label === "reset") return "clear the previous run";
  if (t.label === "seed") return "test positions";
  if (t.label.startsWith("bids ")) return `bid, ${t.label.slice(5)}`;
  if (t.label.startsWith("cre band ")) return `band report, ${t.label.slice(9)}`;
  if (t.label === "cre enlist") return "list a lot";
  return t.label;
}

function body(d: Tl): { title: string; text: string; tables: Table[] }[] {
  const w = d.window;
  const checkpoints: Checkpoint[] = ["mid", "late", "resume"];
  const X = d.crosses;
  const under = ASSETS.filter((a) => X[a].resume < d.bands[a].resume.lo);
  const all = <T,>(f: (a: Asset) => T[]) => ASSETS.flatMap(f);
  return [
    {
      title: "Set-up",
      text:
        `The test wallets were cleared of the previous run and each stock's frozen price was set. Then ${d.seed.length} test borrowers took loans ` +
        "against TSLA or AMZN, and the window was put on the schedule.",
      tables: [{
        head: ["Borrower", "Collateral", "Debt", "Health factor"],
        rows: d.seed.map((s) => [say(s.role), token(s.amount, s.asset), usdc(s.debt), hf(s.hf)]),
      }],
    },
    {
      title: "The prices freeze and the first band arrives",
      text:
        `The oracle froze at ${hms(w.freezeStart)}. The workflow then wrote a price band for each stock. From here on, new borrowing is ` +
        "valued at the low end of the band, and this first band sets the floor of the opening cross.",
      tables: [{
        head: ["Asset", "Frozen price", "Band", "Low end if reports stop"],
        rows: ASSETS.map((a) => [say(a), price(d.bands[a].freeze.anchor), range(d.bands[a].freeze), price(d.bands[a].freeze.fallbackLo)]),
      }],
    },
    {
      title: "A bid placed and withdrawn while frozen",
      text: "Bids for the opening cross are open during the freeze, and a bidder can take one back until the prices reopen. This one was placed at the floor and withdrawn.",
      tables: [{ head: ["Bid", "Price", "Budget"], rows: [[say(`${d.frozenBid.asset}, ${d.frozenBid.withdrawn ? "withdrawn" : "not withdrawn"}`), price(d.frozenBid.price), usdc(d.frozenBid.budget)]] }],
    },
    {
      title: "A borrow refused at the band's price",
      text:
        `A seventh test account asked for ${cut(d.refused.amount, 6, 2, "test USDC")} against ${d.refused.asset}. Valued at the band's low end, its health factor ` +
        `would be ${hf4(d.refused.hf)}, under 1, so the market refused. At the frozen price the model puts it at ${hf4(d.refused.hfAtAnchor)}, which would have passed.`,
      tables: [{
        head: ["Borrow", "Amount asked", "Price used", "Health factor"],
        rows: [[say(d.refused.reverted ? "refused" : "accepted"), usdc(d.refused.amount), price(d.refused.price), hf(d.refused.hf)]],
      }],
    },
    {
      title: "Three more band reports",
      text: "The workflow reported again in the middle of the freeze, late in it, and just before the reopening. The latest band is the one in force; the cross keeps the floor from the first.",
      tables: [{ head: ["Report", ...ASSETS], rows: checkpoints.map((k) => [say(k), ...ASSETS.map((a) => range(d.bands[a][k]))]) }],
    },
    {
      title: "The prices reopen",
      text:
        "The first new prices reached the oracle." +
        (under.length === ASSETS.length
          ? " Both stocks reopened below the low end of their band."
          : under.length
            ? ` ${under.join(", ")} reopened below the low end of its band.`
            : " Both stocks reopened no lower than the low end of their band."),
      tables: [{
        head: ["Asset", "Frozen price", "Reopened at", "Change"],
        rows: ASSETS.map((a) => [say(a), price(d.bands[a].resume.anchor), price(X[a].resume), say(change(d.bands[a].resume.anchor, X[a].resume))]),
      }],
    },
    {
      title: "Collateral put up for sale",
      text: `At the reopened prices ${all((a) => [...X[a].lots]).length} of the ${d.seed.length} borrowers could be liquidated. Instead of racing for them one by one, the workflow listed the collateral needed to repay each as a lot in the opening cross.`,
      tables: [{ head: ["Borrower", "Debt to repay", "Collateral for sale"], rows: all((a) => X[a].lots.map((l) => [say(l.role), usdc(l.repay), token(l.seized, a)])) }],
    },
    {
      title: "The bids",
      text: "The model's two bidders placed one bid each, at a price where they could still resell in the pools.",
      tables: [{ head: ["Bid", "Highest price", "Budget"], rows: all((a) => X[a].bids.map((b) => [say(a), price(b.price), usdc(b.budget)])) }],
    },
    {
      title: "The cross clears and settles",
      text: `After bidding closed at ${hms(clearAtOf(windowOf(d), d.settleBuffer))}, each cross cleared once, at one price for everyone (${[...new Set(ASSETS.map((a) => modeWords(X[a].mode, X[a].bids.filter((b) => b.price === X[a].price).length)))].join("; ")}). The proceeds repaid the debt first; the rest belongs to the borrower.`,
      tables: [{
        head: ["Cross", "Clearing price", "Sold", "Raised"],
        rows: ASSETS.map((a) => [say(a), price(X[a].price), token(X[a].sold, a), usdc(X[a].raised)]),
      }, {
        head: ["Borrower", "Debt repaid", "Debt left", "Surplus"],
        rows: all((a) => X[a].settlements.map((s) => [say(s.role), usdc(s.paid), usdc(s.unpaid), usdc(s.surplus)])),
      }],
    },
    {
      title: "The bidders collect",
      text: "Each bidder claimed the stock it bought and the part of its budget it had not spent.",
      tables: [{ head: ["Bid", "Received", "Spent", "Refunded"], rows: all((a) => X[a].bids.map((b) => [say(a), token(b.collateral, a), usdc(b.spent), usdc(b.refund)])) }],
    },
    {
      title: "The borrowers collect, and the books close",
      text:
        `Both borrowers withdrew their surplus. ` +
        (ASSETS.every((a) => X[a].usdcDust === 0n && X[a].collateralDust === 0n)
          ? "The final sweep of each cross found nothing left over from rounding."
          : "The final sweep of each cross collected what rounding had left over.") +
        ` Bad debt: ${cut(d.badDebt, 6, 2, "test USDC")}.`,
      tables: [{ head: ["Borrower", "Surplus paid out"], rows: d.surplusPaid.map((s) => [say(s.role), usdc(s.amount)]) }],
    },
  ];
}

export function buildSteps(d: Tl, txs: readonly TlTx[]): Step[] {
  const w = windowOf(d);
  return body(d).map((b, n) => {
    const mine = txs.filter((t) => stepOf(t.label) === n);
    if (!mine.length) throw new Error(`timeline: step ${n} has no transaction`);
    const phases = [...new Set(mine.map((t) => phaseAt([w], t.time)))];
    if (phases.length !== 1) throw new Error(`timeline: step ${n} spans phases ${phases.join(", ")}`);
    return { n, ...b, phase: phases[0], from: mine[0].time, to: mine.at(-1)!.time, txs: mine };
  });
}

// ---------------------------------------------------------------- the state so far (the stepper)
export interface View {
  n: number;
  title: string;
  text: string;
  when: string;
  /** What holds once the step is done: a name and its values. */
  state: readonly { name: string; cells: readonly Cell[] }[];
}

/** The state after step n, from the same data as the steps. */
export function stateAfter(d: Tl, n: number, phase: Phase): View["state"] {
  const X = d.crosses;
  const settled = ASSETS.flatMap((a) => X[a].settlements);
  const owing = n < 8 ? d.seed.length : d.seed.length - settled.filter((s) => s.unpaid === 0n).length;
  const latest: Checkpoint | null = n < 1 ? null : n < 4 ? "freeze" : "resume";
  const each = (f: (a: Asset) => Cell[]) => ASSETS.flatMap(f);
  const returned = settled.some((s) => s.returned > 0n);
  return [
    { name: "Phase", cells: [say(PHASE_WORD[phase])] },
    ...ASSETS.map((a) => ({ name: `Band in force, ${a}`, cells: [latest ? range(d.bands[a][latest]) : say("none yet")] })),
    { name: "Borrowers in debt", cells: [say(`${owing} of ${d.seed.length}`)] },
    {
      name: "Collateral for sale",
      cells: n < 6 ? [say("none")] : n < 8 ? each((a) => [token(X[a].supply, a)]) : [say(returned ? "none: sold in part" : "none: all sold")],
    },
    {
      name: "Bids",
      cells:
        n < 7
          ? [say(n >= 2 && d.frozenBid.withdrawn ? "none: one was withdrawn" : "none")]
          : each((a) => X[a].bids.map((b) => ({ ...usdc(n < 8 ? b.budget : b.spent), t: `${a}, ${usdc(n < 8 ? b.budget : b.spent).t} ${n < 8 ? "offered" : n < 9 ? "spent, to collect" : "spent, collected"}` }))),
    },
    { name: "Clearing price", cells: n < 8 ? [say("not yet")] : each((a) => [{ ...price(X[a].price), t: `${a} ${price(X[a].price).t}` }]) },
    {
      name: "Surplus of the borrowers",
      cells:
        n < 8
          ? [say("none yet")]
          : settled.map((s) => ({ ...usdc(s.surplus), t: `${s.role}, ${usdc(s.surplus).t} ${n < 10 ? "to collect" : "paid out"}` })),
    },
  ];
}

export const viewsOf = (d: Tl, steps: readonly Step[]): View[] =>
  steps.map((s) => ({ n: s.n, title: s.title, text: s.text, when: span(s), state: stateAfter(d, s.n, s.phase) }));
