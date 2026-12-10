// T-B1..T-B3 + Q4: the TypeScript band maths against F03's committed vectors (py/params/band_vectors.json).
// HARD GATE: any mismatch fails; the TS or the vectors are never tuned to make it pass.
import { describe, expect, test } from "bun:test";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { compute, modeFor, selectCheckpoint, MAX_SAFE_PRICE, type BandParams } from "../lib/bandmath";

const REPO = join(import.meta.dir, "..", "..", "..");
const paramsText = readFileSync(join(REPO, "py/params/band_params.json"), "utf8");
const vectorsText = readFileSync(join(REPO, "py/params/band_vectors.json"), "utf8");
const shipped = JSON.parse(paramsText) as BandParams;
const vectors = JSON.parse(vectorsText);
const iso = (s: string) => Date.parse(s) / 1000;

describe("F03 band vectors (T-B1)", () => {
  test("85 cases, all integers within 2^53", () => {
    expect(vectors.cases.length).toBe(85);
    for (const c of vectors.cases) {
      for (const v of [c.P, c.D, c.expect.lo, c.expect.hi, c.expect.fallbackLo]) {
        if (v !== null) expect(Number.isSafeInteger(v)).toBe(true);
      }
    }
  });

  for (const c of vectors.cases) {
    test(c.id, () => {
      const params = (c.params === "shipped" ? shipped : vectors.synthetic_params) as BandParams;
      const b = compute(params, {
        P: BigInt(c.P),
        ticker: c.ticker,
        checkpoint: c.checkpoint,
        mode: c.mode,
        r: c.r,
        signalAgeMin: c.signal_age_min,
        D: c.D === null ? null : BigInt(c.D),
      });
      const e = c.expect;
      expect(b.lo).toBe(BigInt(e.lo));
      expect(b.hi).toBe(BigInt(e.hi));
      expect(b.fallbackLo).toBe(BigInt(e.fallbackLo));
      expect(b.loRet).toBe(e.lo_ret);
      expect(b.hiRet).toBe(e.hi_ret);
      expect(b.kind).toBe(e.kind);
      expect(b.reason).toBe(e.reason);
      expect(b.dex).toBe(e.dex);
      expect(b.minWidthClamped).toBe(e.min_width_clamped);
    });
  }
});

describe("F03 selection cases (T-B2)", () => {
  test("28 cases", () => expect(vectors.selection_cases.length).toBe(28));
  for (const s of vectors.selection_cases) {
    test(s.id, () => {
      const cps = Object.entries(s.checkpoints as Record<string, string>).map(([name, t]) => ({ name, t: iso(t) }));
      expect(selectCheckpoint(cps, iso(s.freeze_utc), iso(s.resume_utc), iso(s.tau))).toBe(s.expect);
    });
  }
});

describe("params (T-B3)", () => {
  test("sha256 of band_params.json equals the vectors' params_sha256, version f03-1", () => {
    expect(createHash("sha256").update(paramsText).digest("hex")).toBe(vectors.params_sha256);
    expect(shipped.version).toBe("f03-1");
  });
});

describe("guards", () => {
  test("P above 2^53 is refused", () => {
    expect(() =>
      compute(shipped, { P: MAX_SAFE_PRICE + 1n, ticker: "TSLA", checkpoint: "freeze", mode: "normal", r: null, signalAgeMin: null, D: null }),
    ).toThrow();
  });
  test("D above 2^53 is refused", () => {
    expect(() =>
      compute(shipped, { P: 1n, ticker: "TSLA", checkpoint: "freeze", mode: "normal", r: null, signalAgeMin: null, D: MAX_SAFE_PRICE + 1n }),
    ).toThrow();
  });
  test("unknown checkpoint is refused", () => {
    expect(() =>
      compute(shipped, { P: 1n, ticker: "TSLA", checkpoint: "noon", mode: "normal", r: null, signalAgeMin: null, D: null }),
    ).toThrow();
  });
});

describe("mode rule (Q4)", () => {
  test("every shipped-params case encodes mode 0", () => {
    let n = 0;
    for (const c of vectors.cases) {
      if (c.params !== "shipped") continue;
      n++;
      expect(modeFor(shipped, c.checkpoint, c.expect.reason)).toBe(0);
    }
    expect(n).toBe(36);
  });
  test("shipped params: missing or stale signal still mode 0 (use_signal=false everywhere)", () => {
    for (const k of Object.keys(shipped.checkpoints)) {
      for (const [r, age] of [[null, null], [0.01, 500]] as const) {
        const b = compute(shipped, { P: 40_588_400_000n, ticker: "TSLA", checkpoint: k, mode: "normal", r, signalAgeMin: age, D: null });
        expect(b.reason).toBe("use_signal_false");
        expect(modeFor(shipped, k, b.reason)).toBe(0);
      }
    }
  });
  test("synthetic params (use_signal=true): no_signal and stale are mode 1, ok is mode 0", () => {
    const syn = vectors.synthetic_params as BandParams;
    expect(modeFor(syn, "freeze", "no_signal")).toBe(1);
    expect(modeFor(syn, "freeze", "stale")).toBe(1);
    expect(modeFor(syn, "freeze", "ok")).toBe(0);
    expect(modeFor(syn, "freeze", "use_signal_false")).toBe(0);
  });
});
