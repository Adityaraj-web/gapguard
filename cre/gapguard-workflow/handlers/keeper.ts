// Keeper handler (RESUMING, docs/specs/F07-plan.md §3.4): kind-2 ENLIST reports in [resumeAt, clearAt) once the
// asset's feed has reopened, kind-3 CLEAR reports in [clearAt, crossEndsAt) until every lot is settled. All reads on
// the write chain (46630) through Multicall3. Conditions mirror OpeningCross/CrossKeeper so reports do not revert:
// candidates = OpeningCross._skipReason == 0 (HF < 1e18, collateral in the asset, debt > 0, no lot), the cross must
// be open or have a first band (else _open reverts NoBand), CLEAR only for an opened cross (else NoCross).
import { zeroAddress, type Address } from "viem";
import { AggregatorV3InterfaceAbi, BandRegistryAbi, CrossKeeperAbi, GapguardMarketAbi, GapguardOracleAbi, OpeningCrossAbi } from "../generated/abi";
import { Budget, multicall, type Sub } from "../lib/chain";
import { selectorOf } from "../lib/chains";
import { encodeClearReport, encodeEnlistReport, KIND_CLEAR, KIND_ENLIST } from "../lib/report";
import type { Closure } from "../lib/schedule";
import { assertWindow, dec, fn } from "./band";
import { readerOf, type Ctx, type Planned } from "./dispatch";

export const MAX_WRITES = 10; // ChainWrite.TargetsLimit (cre workflow limits export)
const HF_ONE = 10n ** 18n;
const MODE_NONE = 0;

type AssetState = { asset: Address; ticker: string; feed: Address | null; opened: boolean; clearAt: number; mode: number; unsettled: bigint; hasBand: boolean };

const byAddress = (a: Address, b: Address) => (a.toLowerCase() < b.toLowerCase() ? -1 : a.toLowerCase() > b.toLowerCase() ? 1 : 0);

export function planKeeper(ctx: Ctx, at: number, c: Closure): Planned[] {
  const { cfg, log } = ctx;
  const k = cfg.keeper!;
  const rd = readerOf(ctx, cfg.writeChain);
  const budget = new Budget();
  const sel = selectorOf(cfg.writeChain);
  const cid = BigInt(c.closureId);

  // 1. window, replay marks, settleBuffer, and per asset feed / cross / first band
  const head: Sub[] = [
    { target: cfg.registry!, data: fn(BandRegistryAbi, "currentWindow") },
    { target: k.keeper, data: fn(CrossKeeperAbi, "lastScheduledAt", [KIND_ENLIST]) },
    { target: k.keeper, data: fn(CrossKeeperAbi, "lastScheduledAt", [KIND_CLEAR]) },
    { target: k.cross, data: fn(OpeningCrossAbi, "settleBuffer") },
  ];
  for (const a of cfg.assets) {
    head.push({ target: cfg.oracle!, data: fn(GapguardOracleAbi, "feedOf", [a.asset]) });
    head.push({ target: k.cross, data: fn(OpeningCrossAbi, "crossOf", [a.asset, cid]) });
    head.push({ target: cfg.registry!, data: fn(BandRegistryAbi, "firstBandFor", [a.asset, cid]) });
  }
  const h = multicall(rd, cfg.multicall3, head, cfg.readBlock, budget);
  if (!h.slice(0, 4).every((r) => r.ok)) throw new Error("keeper: window, lastScheduledAt or settleBuffer read failed");
  assertWindow(h[0]!.data!, c); // C-8: the kind-3 closureId is this window's, checked against the bundle
  const last2 = dec(CrossKeeperAbi, "lastScheduledAt", h[1]!.data!) as bigint;
  const last3 = dec(CrossKeeperAbi, "lastScheduledAt", h[2]!.data!) as bigint;
  const buffer = Number(dec(OpeningCrossAbi, "settleBuffer", h[3]!.data!));

  const states: AssetState[] = [];
  cfg.assets.forEach((a, i) => {
    const [rf, rc, rb] = [h[4 + 3 * i]!, h[5 + 3 * i]!, h[6 + 3 * i]!];
    if (!rf.ok || !rc.ok || !rb.ok) return log(`keeper: ${a.ticker} skipped: feed, cross or band read failed`);
    const feed = dec(GapguardOracleAbi, "feedOf", rf.data) as Address;
    const x = dec(OpeningCrossAbi, "crossOf", rc.data);
    const band = dec(BandRegistryAbi, "firstBandFor", rb.data);
    states.push({
      asset: a.asset, ticker: a.ticker, feed: feed === zeroAddress ? null : feed, opened: x.opened,
      clearAt: x.opened ? Number(x.clearAt) : c.crossEndsAt - buffer, mode: Number(x.result.mode), unsettled: x.unsettledLots,
      hasBand: band.updatedAt !== 0n,
    });
  });

  // 2. CLEAR candidates (no further reads)
  const clears: AssetState[] = [];
  if (BigInt(at) <= last3) {
    log(`keeper: lastScheduledAt(3) = ${last3} ≥ ${at}: CLEAR skipped`);
  } else {
    for (const s of states) {
      if (!(s.clearAt <= at && at < c.crossEndsAt)) continue;
      if (!s.opened) log(`keeper: ${s.ticker} no cross opened: nothing to clear`);
      else if (s.mode === MODE_NONE || s.unsettled > 0n) clears.push(s);
      else log(`keeper: ${s.ticker} cleared (mode ${s.mode}) and settled`);
    }
  }

  // 3. ENLIST candidates
  let enlistPlans: Planned[] = [];
  if (BigInt(at) < last2) {
    log(`keeper: lastScheduledAt(2) = ${last2} > ${at}: ENLIST skipped`);
  } else {
    const inWindow = states.filter((s) => c.resumeAt <= at && at < s.clearAt);
    const ready = inWindow.filter((s) => {
      if (!s.opened && !s.hasBand) return log(`keeper: ${s.ticker} no band for closure ${c.closureId}: cannot open the cross`), false;
      if (s.feed === null) return log(`keeper: ${s.ticker} no feed`), false;
      return true;
    });
    if (ready.length > 0) {
      try {
        enlistPlans = planEnlist(ctx, at, c, ready, budget).map((p) => ({ ...p, receiver: k.keeper, gasLimit: cfg.gasLimit.enlist }));
      } catch (e) {
        log(`keeper: ENLIST skipped: ${e instanceof Error ? e.message : String(e)}`);
      }
    }
  }

  const clearPlans: Planned[] = clears.map((s) => ({
    kind: KIND_CLEAR, receiver: k.keeper, gasLimit: cfg.gasLimit.clear,
    hex: encodeClearReport(sel, BigInt(at), s.asset, cid),
    summary: `CLEAR ${s.ticker} closure ${c.closureId}${s.mode === MODE_NONE ? "" : ` (settle only, ${s.unsettled} lots left)`}`,
  }));
  const plans = [...enlistPlans, ...clearPlans];
  log(`keeper: reads used ${budget.used}/${budget.limit}`);
  if (plans.length > MAX_WRITES) {
    log(`keeper: write cap ${MAX_WRITES}: ${plans.length - MAX_WRITES} report(s) left for the next run`);
    return plans.slice(0, MAX_WRITES);
  }
  return plans;
}

function planEnlist(ctx: Ctx, at: number, c: Closure, ready: AssetState[], budget: Budget): Planned[] {
  const { cfg, log } = ctx;
  const k = cfg.keeper!;
  const rd = readerOf(ctx, cfg.writeChain);
  const sel = selectorOf(cfg.writeChain);

  const r2 = multicall(rd, cfg.multicall3,
    [{ target: k.market, data: fn(GapguardMarketAbi, "borrowers") }, ...ready.map((s) => ({ target: s.feed!, data: fn(AggregatorV3InterfaceAbi, "latestRoundData") }))],
    cfg.readBlock, budget);
  if (!r2[0]!.ok) throw new Error("borrowers() read failed");
  const open = ready.filter((s, i) => {
    const r = r2[1 + i]!;
    if (!r.ok) return log(`keeper: ${s.ticker} feed read failed`), false;
    const updatedAt = (dec(AggregatorV3InterfaceAbi, "latestRoundData", r.data) as bigint[])[3]!;
    if (updatedAt < BigInt(c.resumeAt)) return log(`keeper: ${s.ticker} waiting for reopen (feed updatedAt ${updatedAt} < resumeAt ${c.resumeAt})`), false;
    return true;
  });
  if (open.length === 0) return [];

  let users = [...(dec(GapguardMarketAbi, "borrowers", r2[0]!.data!) as Address[])];
  if (users.length > k.maxBorrowers) {
    log(`keeper: ${users.length} borrowers > maxBorrowers ${k.maxBorrowers}: reading the first ${k.maxBorrowers}`);
    users = users.slice(0, k.maxBorrowers);
  }
  if (users.length === 0) return [];

  const per = 2 + open.length;
  const subs: Sub[] = [];
  for (const u of users) {
    subs.push({ target: k.market, data: fn(GapguardMarketAbi, "healthFactor", [u]) });
    subs.push({ target: k.market, data: fn(GapguardMarketAbi, "positionOf", [u]) });
    for (const s of open) subs.push({ target: k.market, data: fn(GapguardMarketAbi, "lotOf", [u, s.asset]) });
  }
  const r3 = multicall(rd, cfg.multicall3, subs, cfg.readBlock, budget);
  if (!r3.every((r) => r.ok)) throw new Error("a user read failed");

  const cands = new Map<Address, Address[]>(open.map((s) => [s.asset, []]));
  users.forEach((u, i) => {
    const hf = dec(GapguardMarketAbi, "healthFactor", r3[per * i]!.data!) as bigint;
    if (hf >= HF_ONE) return;
    const p = dec(GapguardMarketAbi, "positionOf", r3[per * i + 1]!.data!);
    if (p.debt === 0n) return;
    open.forEach((s, j) => {
      const lot = dec(GapguardMarketAbi, "lotOf", r3[per * i + 2 + j]!.data!);
      if (lot.venue !== zeroAddress) return;
      let amount = 0n;
      (p.assets as Address[]).forEach((a, m) => { if (a.toLowerCase() === s.asset.toLowerCase()) amount = p.amounts[m]; });
      if (amount > 0n) cands.get(s.asset)!.push(u);
    });
  });

  const out: Planned[] = [];
  for (const s of open) {
    const us = [...new Set(cands.get(s.asset)!)].sort(byAddress);
    log(`keeper: ${s.ticker} ${us.length} candidate(s)`);
    for (let i = 0; i < us.length; i += k.nEnlist) {
      const batch = us.slice(i, i + k.nEnlist);
      out.push({ kind: KIND_ENLIST, receiver: null, gasLimit: "", hex: encodeEnlistReport(sel, BigInt(at), s.asset, batch), summary: `ENLIST ${s.ticker} ${batch.length} user(s)` });
    }
  }
  return out;
}
