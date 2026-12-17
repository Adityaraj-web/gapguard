// F09: the committed configs and a runner-written demo config (closure list, Q2/Q14) pass parseConfig.
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { parseConfig } from "../lib/config";

const load = (f: string) => JSON.parse(readFileSync(new URL(`../config/${f}`, import.meta.url), "utf8"));
const addr = (i: number) => `0x${i.toString(16).padStart(40, "0")}`;

describe("F09 configs", () => {
  // demo.json is rewritten per run by `gg demo run` (py/src/gapguard/demo/wconfig.py GAS_LIMIT, tested in
  // py/tests/test_demo_wallets_real.py); it records what each run used. shadow.json is static.
  test("shadow gas limits: band 10M (L1 posting gas on 46630, F09)", () => {
    for (const f of ["shadow.json"]) {
      const g = parseConfig(load(f)).gasLimit;
      expect(g.band).toBe("10000000");
      expect(g.enlist).toBe("10000000");
      expect(g.clear).toBe("10000000");
    }
  });

  test("committed demo.json and shadow.json parse", () => {
    expect(parseConfig(load("demo.json")).target).toBe("demo");
    expect(parseConfig(load("shadow.json")).target).toBe("shadow");
  });

  test("a demo config with one demo closure (gg demo run) parses", () => {
    const now = 1_800_000_000;
    const c = {
      ...load("demo.json"),
      schedule: [{
        id: "demo-90000001", closureId: 90000001, freezeStart: now + 300, resumeAt: now + 1500, crossEndsAt: now + 2700,
        hlCloseAt: now + 300 - 4 * 3600,
        checkpoints: [{ name: "freeze", t: now + 300 }, { name: "mid", t: now + 600 }, { name: "late", t: now + 900 },
          { name: "resume", t: now + 1200 }],
      }],
      registry: addr(1), bandReceiver: addr(1), oracle: addr(2),
      keeper: { market: addr(3), cross: addr(4), keeper: addr(5), maxBorrowers: 32, nEnlist: 20 },
    };
    const p = parseConfig(c);
    expect(Array.isArray(p.schedule) && p.schedule.length).toBe(1);
    expect(p.keeper!.nEnlist).toBe(20);
  });

  test("a schedule out of order is refused", () => {
    const c = { ...load("demo.json"), schedule: [{ id: "x", closureId: 1, freezeStart: 10, resumeAt: 5, crossEndsAt: 20,
      hlCloseAt: 0, checkpoints: [] }] };
    expect(() => parseConfig(c)).toThrow();
  });
});
