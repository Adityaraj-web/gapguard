// T-S1..T-S3 + Q5 + T-Y1: the schedule bundled into the workflow equals py/schedule/closures_upcoming.json and the
// windows F04/F09 put on-chain; phase and checkpoint lookup at the boundaries; the cron slots fit every window.
import { describe, expect, test } from "bun:test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { SCHEDULE, SCHEDULE_SHA256 } from "../generated/schedule";
import { PARAMS_JSON, PARAMS_SHA256 } from "../generated/params";
import { checkpointAt, closureAt, encodeWindows, phaseAt, CHECKPOINT_INDEX, SLOT_MINUTES } from "../lib/schedule";

const REPO = join(import.meta.dir, "..", "..", "..");
const pyText = readFileSync(join(REPO, "py/schedule/closures_upcoming.json"), "utf8");
const py = JSON.parse(pyText);
const iso = (s: string) => Date.parse(s) / 1000;
const SETTLE_BUFFER = 600; // OpeningCross default (contracts/src/cross/OpeningCross.sol); read on-chain at run time

describe("T-S1 parity with py/schedule/closures_upcoming.json", () => {
  test("58 closures, same sha256", () => {
    expect(SCHEDULE.length).toBe(58);
    expect(py.closures.length).toBe(58);
    expect(SCHEDULE_SHA256).toBe(createHash("sha256").update(pyText).digest("hex"));
  });
  test("every field converted exactly", () => {
    py.closures.forEach((c: any, i: number) => {
      const s = SCHEDULE[i]!;
      expect(s.id).toBe(c.closure_id);
      expect(s.closureId).toBe(Number(c.d_prev.replaceAll("-", "")));
      expect(s.freezeStart).toBe(iso(c.freeze_utc));
      expect(s.resumeAt).toBe(iso(c.resume_utc));
      expect(s.crossEndsAt).toBe(iso(c.cross_ends_utc));
      expect(s.hlCloseAt).toBe(s.freezeStart - 4 * 3600); // HL_close = d_prev 16:00 ET, freeze = d_prev 20:00 ET
      expect(s.checkpoints).toEqual(
        Object.entries(c.checkpoints as Record<string, string>).map(([name, t]) => ({ name, t: iso(t) })),
      );
    });
  });
});

describe("T-S2 windows golden", () => {
  test("abi.encode(Window[58]) = contracts/test/fixtures/windows_58.hex (= F04 Schedule.load())", () => {
    const fx = readFileSync(join(REPO, "contracts/test/fixtures/windows_58.hex"), "utf8").trim().toLowerCase();
    expect(encodeWindows(SCHEDULE)).toBe(fx);
  });
});

describe("T-S3 phase and checkpoint boundaries", () => {
  const byId = (id: string) => SCHEDULE.find((c) => c.id === id)!;
  for (const id of ["2026-12-04_2026-12-07", "2027-11-24_2027-11-26", "2027-03-12_2027-03-15", "2026-12-24_2026-12-28"]) {
    test(id, () => {
      const c = byId(id);
      expect(phaseAt(SCHEDULE, c.freezeStart - 1).phase).toBe("OPEN");
      expect(phaseAt(SCHEDULE, c.freezeStart).phase).toBe("FROZEN");
      expect(phaseAt(SCHEDULE, c.resumeAt - 1).phase).toBe("FROZEN");
      expect(phaseAt(SCHEDULE, c.resumeAt).phase).toBe("RESUMING");
      expect(phaseAt(SCHEDULE, c.crossEndsAt - 1).phase).toBe("RESUMING");
      expect(phaseAt(SCHEDULE, c.crossEndsAt).phase).toBe("OPEN");
      expect(closureAt(SCHEDULE, c.freezeStart)!.id).toBe(id);
      expect(checkpointAt(c, c.freezeStart)).toBe("freeze");
      expect(checkpointAt(c, c.resumeAt - 1)).toBe("resume");
      expect(checkpointAt(c, c.resumeAt)).toBeNull();
    });
  }
  test("MIDWEEK closure has no mid checkpoint", () => {
    const c = byId("2027-11-24_2027-11-26");
    expect(c.checkpoints.map((k) => k.name)).toEqual(["freeze", "late", "resume"]);
    expect(checkpointAt(c, c.freezeStart + 3600 * 16 - 1)).toBe("freeze"); // late = Thu 12:00 ET = freeze + 16 h
    expect(checkpointAt(c, c.freezeStart + 3600 * 16)).toBe("late");
  });
  test("checkpoint indices match Types.sol (freeze 0, mid 1, late 2, resume 3)", () => {
    expect(CHECKPOINT_INDEX).toEqual({ freeze: 0, mid: 1, late: 2, resume: 3 });
  });
});

describe("Q5 cron slots (:05 and :52)", () => {
  test("the :52 slot falls inside [clearAt, crossEndsAt) and the :05 slot inside [resumeAt, clearAt) for all 58 windows", () => {
    expect(SLOT_MINUTES).toEqual([5, 52]);
    // :52 ≥ clearAt needs crossEndsAt − settleBuffer ≤ crossEndsAt − 8 min, i.e. settleBuffer ≥ 480 s;
    // :05 < clearAt needs settleBuffer < 55 min (crossEndsAt = resumeAt + 60 min). D-023 records this (the
    // amendment's "≤ 480 s" wording had the inequality reversed).
    expect(SETTLE_BUFFER).toBeGreaterThanOrEqual(480);
    expect(SETTLE_BUFFER).toBeLessThan(3300);
    for (const c of SCHEDULE) {
      const clearAt = c.crossEndsAt - SETTLE_BUFFER;
      const hour = Math.floor(c.resumeAt / 3600) * 3600;
      const s05 = hour + 5 * 60;
      const s52 = hour + 52 * 60;
      expect(s05 >= c.resumeAt && s05 < clearAt).toBe(true);
      expect(s52 >= clearAt && s52 < c.crossEndsAt).toBe(true);
    }
  });
  test("every FROZEN hour has a :05 slot, so a band is sent at least hourly (maxBandAge 2 h)", () => {
    for (const c of SCHEDULE) {
      const first = Math.ceil((c.freezeStart - 300) / 3600) * 3600 + 300;
      expect(first - c.freezeStart).toBeLessThanOrEqual(300);
      expect(checkpointAt(c, first)).toBe("freeze");
    }
  });
});

describe("T-Y1 generated files are in sync with their sources", () => {
  test("params: sha256 of the bundled text = vectors' params_sha256", () => {
    const vectors = JSON.parse(readFileSync(join(REPO, "py/params/band_vectors.json"), "utf8"));
    expect(PARAMS_SHA256).toBe(vectors.params_sha256);
    expect(createHash("sha256").update(PARAMS_JSON).digest("hex")).toBe(PARAMS_SHA256);
  });
  test("bun run scripts/sync.ts --check exits 0", () => {
    const r = spawnSync(process.execPath, ["run", "scripts/sync.ts", "--check"], { cwd: join(import.meta.dir, ".."), encoding: "utf8" });
    if (r.status !== 0) console.error(r.stdout, r.stderr);
    expect(r.status).toBe(0);
  });
});
