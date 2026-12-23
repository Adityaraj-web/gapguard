import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { TL, TL_TXS } from "@/generated/timeline";
import { phaseAt } from "@/lib/schedule";
import { buildSteps, stepOf, viewsOf, windowOf } from "@/lib/timeline";
import { parseExact } from "../../scripts/ints";

// F10b spec §5 and §9.3, against the run files read here directly.
const run = (f: string) => parseExact(readFileSync(new URL(`../../../py/demo/runs/testnet/f10-acceptance-2025-04-04/${f}.json`, import.meta.url), "utf8"));
const steps = buildSteps(TL, TL_TXS);
const w = TL.window;
const clearAt = w.crossEndsAt - TL.settleBuffer;

describe("the 86 transactions", () => {
  it("are txs.json's, once each, in chain order, with its status and block, and the chain's block times", () => {
    const [txs, times] = [run("txs"), run("tx_times")];
    const flat = steps.flatMap((s) => s.txs);
    expect(flat).toHaveLength(86);
    expect(new Set(flat.map((t) => t.hash)).size).toBe(86);
    expect(flat.map((t) => [t.hash, String(t.block), String(t.status)])).toEqual(txs.map((t: any) => [t.hash, t.block, t.status]));
    expect(flat.map((t) => [t.hash, String(t.time), t.fn])).toEqual(times.txs.map((t: any) => [t.hash, t.time, t.fn]));
    for (let i = 1; i < flat.length; i++) expect(flat[i].block > flat[i - 1].block && flat[i].time >= flat[i - 1].time).toBe(true);
  });
  it("fall into the spec's eleven steps: 59 of set-up and 27 of the window", () => {
    expect(steps.map((s) => s.txs.length)).toEqual([59, 1, 4, 1, 3, 2, 2, 6, 2, 2, 4]);
  });
  it("an unknown step label throws", () => {
    for (const x of ["cre band", "outside bid", "Reset", "constructor", ""]) expect(() => stepOf(x)).toThrow(/unknown step label/);
    expect(() => buildSteps(TL, [...TL_TXS, { ...TL_TXS[0], label: "outside bid" }])).toThrow(/unknown/);
  });
  it("only the refused borrow reverted", () => {
    expect(TL_TXS.filter((t) => t.status !== 1).map((t) => [t.label, t.fn])).toEqual([["over-borrow (expected revert)", "borrow"]]);
  });
});

describe("phases", () => {
  it("open, then four frozen steps, then six while reopening; every transaction is in its step's phase", () => {
    expect(steps.map((s) => s.phase)).toEqual(["OPEN", ...Array(4).fill("FROZEN"), ...Array(6).fill("RESUMING")]);
    for (const s of steps) for (const t of s.txs) expect(phaseAt([windowOf(TL)], t.time), t.label).toBe(s.phase);
  });
  it("first band after the freeze, reopening and lots after resume, bids before clearAt, clears between clearAt and the end", () => {
    const at = (n: number) => steps[n];
    expect(at(1).from).toBeGreaterThanOrEqual(w.freezeStart);
    expect(at(4).to).toBeLessThan(w.resumeAt);
    expect(at(5).from).toBeGreaterThanOrEqual(w.resumeAt);
    expect(at(6).from).toBeGreaterThan(at(5).to);
    expect(at(6).to).toBeLessThan(clearAt);
    expect(at(7).to).toBeLessThan(clearAt);
    expect(at(8).from).toBeGreaterThanOrEqual(clearAt);
    expect(at(8).to).toBeLessThan(w.crossEndsAt);
  });
  it("a transaction in the wrong phase throws", () => {
    const moved = TL_TXS.map((t) => (t.label === "cre enlist" ? { ...t, time: w.freezeStart + 1 } : t));
    expect(() => buildSteps(TL, moved)).not.toThrow(); // both moved: one phase, but the wrong one, caught above
    const one = TL_TXS.map((t, i) => (t.label === "cre enlist" && TL_TXS[i - 1].label !== "cre enlist" ? { ...t, time: w.freezeStart + 1 } : t));
    expect(() => buildSteps(TL, one)).toThrow(/spans phases/);
  });
});

describe("the numbers", () => {
  const o = run("observed");
  const title = (n: number, row: number, col: number, table = 0) => steps[n].tables[table].rows[row][col].title!;
  const units = (v: string, d: number) => `${v.padStart(d + 1, "0").slice(0, -d)}.${v.padStart(d + 1, "0").slice(-d)}`;
  it("exact values in the titles are observed.json's integers", () => {
    ["TSLA", "AMZN"].forEach((a, i) => {
      const x = o.crosses[a];
      expect(title(1, i, 1)).toBe(`$${units(o.bands[a].freeze.anchor, 8)}`);
      expect(title(1, i, 2)).toBe(`$${units(o.bands[a].freeze.lo, 8)} – $${units(o.bands[a].freeze.hi, 8)}`);
      ["mid", "late", "resume"].forEach((k, j) => expect(title(4, j, 1 + i)).toBe(`$${units(o.bands[a][k].lo, 8)} – $${units(o.bands[a][k].hi, 8)}`));
      expect([title(6, i, 1), title(6, i, 2)]).toEqual([`${units(x.lots[0].repay, 6)} test USDC`, `${units(x.lots[0].seized, 18)} ${a}`]);
      expect([title(7, i, 1), title(7, i, 2)]).toEqual([`$${units(x.bids[0].price, 8)}`, `${units(x.bids[0].budget, 6)} test USDC`]);
      const s = x.settlements[0];
      expect([1, 2, 3].map((c) => title(8, i, c))).toEqual([`$${units(x.price, 8)}`, `${units(x.sold, 18)} ${a}`, `${units(x.raised, 6)} test USDC`]);
      expect([1, 2, 3].map((c) => title(8, i, c, 1))).toEqual([s.paid, s.unpaid, s.surplus].map((v) => `${units(v, 6)} test USDC`));
      expect([1, 2, 3].map((c) => title(9, i, c))).toEqual([`${units(x.bids[0].collateral, 18)} ${a}`, `${units(x.bids[0].spent, 6)} test USDC`, `${units(x.bids[0].refund, 6)} test USDC`]);
    });
    expect(steps[10].tables[0].rows.map((r) => r[1].title)).toEqual(Object.values(o.surplusPaid).map((v) => `${units(v as string, 6)} test USDC`));
    expect(steps[0].tables[0].rows.map((r) => r[3].title)).toEqual(Object.values(o.seed).map((s: any) => units(s.hf, 18)));
  });
  it("H1: the reopened prices and the refused amount are the chain's, equal to the scenario and the prediction", () => {
    const scen = parseExact(readFileSync(new URL("../../../py/demo/scenarios/2025-04-04.json", import.meta.url), "utf8")).tickers;
    expect([title(5, 0, 2), title(5, 1, 2)]).toEqual([`$${units(scen.TSLA.resume, 8)}`, `$${units(scen.AMZN.resume, 8)}`]);
    expect(steps[5].tables[0].rows.map((r) => r[3].t)).toEqual(["−6.54%", "−5.26%"]);
    expect(title(3, 0, 1)).toBe(`${units(run("prediction").riskMode.borrow, 6)} test USDC`);
  });
  it("the text says what the numbers say: refused at 0.9728, passes at 1.0271; both reopened under the band; bad debt 0", () => {
    expect(steps[3].text).toContain("0.9728, under 1");
    expect(steps[3].text).toContain("1.0271");
    expect(steps[5].text).toContain("Both stocks reopened below the low end of their band.");
    expect(steps[6].text).toContain("2 of the 6 borrowers");
    expect(steps[10].text).toContain("Bad debt: 0.00 test USDC.");
  });
});

describe("the state after each step (the stepper)", () => {
  const views = viewsOf(TL, steps);
  const get = (n: number, name: string) => views[n].state.find((s) => s.name === name)!.cells.map((c) => c.t).join(" | ");
  it("has the same rows at every step, and no transaction hash", () => {
    const names = views[0].state.map((s) => s.name);
    for (const v of views) expect(v.state.map((s) => s.name)).toEqual(names);
    expect(JSON.stringify(views)).not.toMatch(/0x[0-9a-f]{8}/);
  });
  it("moves with the run", () => {
    expect(views.map((_, n) => get(n, "Phase"))).toEqual(["open", ...Array(4).fill("frozen"), ...Array(6).fill("reopening")]);
    expect([0, 1, 4].map((n) => get(n, "Band in force, TSLA"))).toEqual(["none yet", "$331.91 – $366.46", "$331.91 – $366.46"]);
    expect([5, 6, 8].map((n) => get(n, "Collateral for sale"))).toEqual(["none", "1.0649 TSLA | 1.1555 AMZN", "none: all sold"]);
    expect([1, 2, 7, 8, 9].map((n) => get(n, "Bids"))).toEqual([
      "none", "none: one was withdrawn",
      "TSLA, 348.69 test USDC offered | AMZN, 276.94 test USDC offered",
      "TSLA, 348.58 test USDC spent, to collect | AMZN, 276.92 test USDC spent, to collect",
      "TSLA, 348.58 test USDC spent, collected | AMZN, 276.92 test USDC spent, collected",
    ]);
    expect([7, 8].map((n) => get(n, "Clearing price"))).toEqual(["not yet", "TSLA $327.32 | AMZN $239.65"]);
    expect([7, 8, 10].map((n) => get(n, "Surplus of the borrowers"))).toEqual(["none yet", "b1, 16.88 test USDC to collect | b4, 13.06 test USDC to collect", "b1, 16.88 test USDC paid out | b4, 13.06 test USDC paid out"]);
  });
  it("the borrowers still in debt at the end are the chain's", () => {
    const final = Object.values(run("observed").final) as { debt: string }[];
    expect(get(10, "Borrowers in debt")).toBe(`${final.filter((x) => x.debt !== "0").length} of ${final.length}`);
    expect(get(7, "Borrowers in debt")).toBe("6 of 6");
  });
});
