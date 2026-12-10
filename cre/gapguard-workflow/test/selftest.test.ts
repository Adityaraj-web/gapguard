import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { runSelftest } from "../handlers/selftest";
import { isoToUnix } from "../lib/isotime";

describe("selftest (T-B4, host run; the WASM run is in cre/README.md)", () => {
  test("85/85 28/28", () => {
    const lines: string[] = [];
    expect(runSelftest((s) => lines.push(s))).toBe("selftest 85/85 28/28");
    expect(lines).toEqual(["selftest 85/85 28/28"]);
  });
  test("isoToUnix = Date.parse for every ISO time in the vectors and edge dates", () => {
    const v = JSON.parse(readFileSync(join(import.meta.dir, "..", "..", "..", "py/params/band_vectors.json"), "utf8"));
    const xs: string[] = ["1970-01-01T00:00:00Z", "2000-02-29T23:59:59Z", "2100-03-01T00:00:00+00:00", "2027-12-31T23:59:59Z"];
    for (const s of v.selection_cases) xs.push(s.tau, s.freeze_utc, s.resume_utc, ...Object.values(s.checkpoints as Record<string, string>));
    for (const x of xs) expect(isoToUnix(x)).toBe(Date.parse(x) / 1000);
    expect(() => isoToUnix("2026-12-05T01:00:00-05:00")).toThrow();
  });
});
