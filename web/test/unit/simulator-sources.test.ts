import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { SIM_CONST as K, SIM_CROSSES, SIM_F08, SIM_SNAPSHOT } from "@/generated/simulator";
import { small, parseExact } from "../../scripts/ints";

const REPO = new URL("../../../", import.meta.url);
const text = (p: string) => readFileSync(new URL(p, REPO), "utf8");
const MANIFEST = JSON.parse(text("web/src/generated/MANIFEST.json")) as Record<string, { source: string }[]>;

describe("where the simulator's numbers come from", () => {
  it("no generated file has a source the weekly data run changes", () => {
    const weekly = /^(py\/(data|params|results\/f03)\/|research\/|cre\/.*generated\/)/;
    const all = Object.values(MANIFEST).flat().map((x) => x.source);
    expect(MANIFEST["simulator.ts"].length).toBeGreaterThanOrEqual(11);
    expect(all.filter((s) => weekly.test(s))).toEqual([]);
    expect(weekly.test("py/params/band_params.json") && weekly.test("cre/gapguard-workflow/generated/x.ts")).toBe(true);
  });
  it("tickBps 10 is the only integer that gives every observed tick size", () => {
    const fits = (t: bigint) => SIM_CROSSES.every((c) => (c.anchor * t) / 10_000n === c.observed.tickSize);
    expect(Array.from({ length: 1000 }, (_, i) => BigInt(i + 1)).filter(fits)).toEqual([10n]);
    expect(K.tickBps).toBe(10n);
  });
  it("the constants read from the source equal the ones the diagnostic read from the chain", () => {
    const c = parseExact(text("py/demo/runs/testnet/f10-acceptance-2025-04-04/tx_times.json")).constants;
    expect({ tickBps: String(K.tickBps), settleBuffer: String(K.settleBuffer), maxBidsPerCross: String(K.maxBids), minBidBudget: String(K.minBidBudget) }).toEqual(c);
  });
  it("max bonus: market.json and the deployment agree", () => {
    const m = JSON.parse(text("contracts/script/config/market.json")).collateral;
    const d = JSON.parse(text("deployments/robinhood-testnet.json")).marketConfig.collateral;
    for (const c of SIM_CROSSES) expect([m[c.asset].maxLiquidationBonus, d[c.asset].maxLiquidationBonus]).toEqual([Number(c.maxBonus), Number(c.maxBonus)]);
  });
  it("H11: what had no bid in F08's 2025-04-04 is the row's unsold collateral, under the smallest bid; 2020-03-13 was floor-blocked", () => {
    const [head, ...rows] = text("py/results/f08/runs/c037b1e82e18.csv").trim().split("\n").map((l) => l.split(","));
    const row = rows.find((r) => r[head.indexOf("closure_id")] === "2025-04-04_2025-04-07" && r[head.indexOf("world")] === "gg")!;
    const v = SIM_F08["2025-04-04"].underMinBidUsd!;
    expect(v).toBe(Number(row[head.indexOf("cross_supply_usd")]) - Number(row[head.indexOf("cross_sold_usd")]));
    // the traced run on F08's code and pinned data (939e238): AMZN + TSLA
    expect(v).toBeCloseTo(0.1264074603132915 + 0.1056927230949344, 12);
    expect(v).toBeLessThan(Number(K.minBidBudget) / 1e6);
    expect(SIM_F08["2020-03-13"].underMinBidUsd).toBeNull();
  });
  it("each clear is the run's own `cre clear`, one per asset; the prices are those of 12 December 2026", () => {
    for (const s of ["2020-03-13", "2025-04-04"]) {
      const txs = parseExact(text(`py/demo/runs/testnet/${s}/txs.json`)).filter((t: any) => t.step === "cre clear" && small(t.status) === 1);
      expect(SIM_CROSSES.filter((c) => c.scenario === s).map((c) => c.clearTx).sort()).toEqual(txs.map((t: any) => t.hash).sort());
    }
    expect(SIM_SNAPSHOT).toBe("2026-12-12");
  });
});
