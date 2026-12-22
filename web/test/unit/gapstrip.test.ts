import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { FREEZE, FREEZE_LABEL, STRIP_DESC, STRIP_HOURS, TICKS, pct, tickLabel, weekendStrip, windowStrip } from "../../src/lib/gapstrip";

// Every WEEKEND closure in the committed schedule, in New York wall-clock time, must show the strip's checkpoints.
const SCHED = JSON.parse(readFileSync(new URL("../../../py/schedule/closures_upcoming.json", import.meta.url), "utf8"));
const closures: { type: string; dropped_checkpoints: string[]; freeze_utc: string; resume_utc: string; checkpoints: Record<string, string> }[] =
  SCHED.closures ?? SCHED;
const et = (iso: string) =>
  new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .format(new Date(iso))
    .replace(",", "");

describe("gap strip checkpoints = F02 definitions (closures_upcoming.json)", () => {
  const weekends = closures.filter((c) => c.type === "WEEKEND" && c.dropped_checkpoints.length === 0);
  it("has weekend closures to check", () => expect(weekends.length).toBeGreaterThan(30));
  it("each checkpoint's ET day and time equals the strip's tick", () => {
    for (const c of weekends) for (const t of TICKS) expect(`${c.checkpoints[t.name] && et(c.checkpoints[t.name])}`, c.freeze_utc).toBe(t.when);
  });
  it("the freeze spans Fri 20:00 → Sun 20:00 ET", () => {
    for (const c of weekends) {
      expect(et(c.freeze_utc)).toBe("Fri 20:00");
      expect(et(c.resume_utc)).toBe("Sun 20:00");
    }
    expect(FREEZE.to - FREEZE.from).toBe(48);
  });
  it("labels: each tick is F02's checkpoint name and its ET time; the freeze line is the oracle's own times", () => {
    expect(TICKS.map(tickLabel)).toEqual(["freeze Fri 20:00", "mid Sat 20:00", "late Sun 12:00", "resume Sun 19:59"]);
    for (const c of weekends) {
      for (const t of TICKS) expect(tickLabel(t)).toBe(`${t.name} ${et(c.checkpoints[t.name])}`);
      expect(FREEZE_LABEL).toBe(`equity oracles frozen ${et(c.freeze_utc)} → ${et(c.resume_utc)} ET`);
    }
    expect(FREEZE_LABEL).not.toMatch(/19:59/);
    expect(STRIP_DESC).toContain("resume Sun 19:59");
  });
  it("ticks sit inside the strip, in order", () => {
    const hs = TICKS.map((t) => t.h);
    expect([...hs].sort((a, b) => a - b)).toEqual(hs);
    expect(hs[0]).toBe(FREEZE.from);
    expect(FREEZE.to - hs[3]).toBeCloseTo(1 / 60, 9);
    expect(Math.max(...hs)).toBeLessThan(STRIP_HOURS);
    expect(pct(32)).toBe("50.000%");
  });
});

describe("the strip models", () => {
  it("the generic weekend draws the freeze and F02's four checkpoints at their hours", () => {
    const m = weekendStrip();
    expect(m.band.from).toBeCloseTo(12.5);
    expect(m.band.to).toBeCloseTo(87.5);
    expect(m.ticks.map((t) => t.label)).toEqual(TICKS.map(tickLabel));
    expect(m.now).toBeNull();
  });
  it("a real window is drawn in UTC from its own boundaries and labelled as the demo window", () => {
    // window 90000006 shape: freeze T+5, resume T+25, crossEnds T+45, settleBuffer 600 s
    const T = 1797600000;
    const w = { closureId: 90000006n, freezeStart: T + 300, resumeAt: T + 1500, crossEndsAt: T + 2700 };
    const m = windowStrip(w, 600, T + 900, true);
    expect(m.ticks.map((t) => t.name)).toEqual(["freeze", "resume", "clearAt", "cross ends"]);
    expect(m.ticks.map((t) => t.at)).toEqual([...m.ticks.map((t) => t.at)].sort((a, b) => a - b));
    expect(m.band.from).toBe(m.ticks[0].at);
    expect(m.band.to).toBe(m.ticks[1].at);
    const hm = (x: number) => new Date(x * 1000).toISOString().slice(11, 16);
    expect(m.ticks[2].label).toBe(`clearAt ${hm(w.crossEndsAt - 600)}`);
    expect(m.bandLabel).toBe(`window 90000006 · oracle frozen ${hm(w.freezeStart)} → ${hm(w.resumeAt)} UTC`);
    expect(m.key).toBe("testnet time (UTC)");
    expect(m.desc).toContain("Demo window 90000006");
    expect(m.now).not.toBeNull();
    expect(m.now!).toBeGreaterThan(m.band.from);
    expect(m.now!).toBeLessThan(m.band.to);
  });
  it("/timeline: a past window named as itself, with its own source and a mark per step; without options nothing changes", () => {
    const w = { closureId: 90000006n, freezeStart: 1000, resumeAt: 2200, crossEndsAt: 3400 };
    const m = windowStrip(w, 600, NaN, false, { label: "Testnet window", source: "from the committed run files", marks: [{ name: "1", t: 1000 }, { name: "5", t: 2200 }] });
    expect(m.bandLabel.startsWith("window 90000006")).toBe(true);
    expect(m.desc).toMatch(/^Testnet window 90000006 on Robinhood Chain testnet, from the committed run files, in UTC/);
    expect(m.now).toBeNull();
    expect(m.marks).toEqual([{ name: "1", at: m.band.from }, { name: "5", at: m.band.to }]);
    expect("marks" in windowStrip(w, 600, 1000, false)).toBe(false);
  });
  it("an ended window says last window, has no now tick past its end, and no clearAt without the settle buffer", () => {
    const w = { closureId: 90000006n, freezeStart: 1000, resumeAt: 2200, crossEndsAt: 3400 };
    const m = windowStrip(w, null, 999999, false);
    expect(m.bandLabel.startsWith("last window 90000006")).toBe(true);
    expect(m.desc).toContain("Last demo window");
    expect(m.now).toBeNull();
    expect(m.ticks.map((t) => t.name)).toEqual(["freeze", "resume", "cross ends"]);
  });
});
