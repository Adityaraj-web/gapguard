import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { FREEZE, FREEZE_LABEL, STRIP_DESC, STRIP_HOURS, TICKS, pct, tickLabel } from "../../src/lib/gapstrip";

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
