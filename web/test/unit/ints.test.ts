import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { big, intTokens, literal, parseExact, small } from "../../scripts/ints";

// F10b §6: the run files hold integers above 2^53, which JSON.parse rounds. Read as text, every digit survives.
const RUNS = new URL("../../../py/demo/runs/testnet/", import.meta.url);
const text = (p: string) => readFileSync(new URL(p, RUNS), "utf8");
const FILES = ["2020-03-13", "2025-04-04", "f10-acceptance-2025-04-04"].flatMap((d) => [`${d}/prediction.json`, `${d}/observed.json`]);
const LIMIT = 2n ** 53n;

/** Every string leaf of a parsed value, in document order. */
const leaves = (v: unknown): string[] => (typeof v === "string" ? [v] : v && typeof v === "object" ? Object.values(v).flatMap(leaves) : []);
/** An independent reading of the raw tokens: JSON.parse's own source text (Node 22). */
function viaReviver(t: string): string[] {
  const out: string[] = [];
  (JSON.parse as (t: string, r: (k: string, v: unknown, c: { source?: string }) => unknown) => unknown)(t, (_k, v, c) => {
    if (typeof v === "number" && /^-?\d+$/.test(c.source!)) out.push(c.source!);
    return v;
  });
  return out;
}

describe("integers as text", () => {
  for (const f of FILES) {
    it(`${f}: every integer keeps its digits, by two independent readings`, () => {
      const t = text(f);
      const tokens = intTokens(t);
      expect(tokens.length).toBeGreaterThan(20);
      expect([...tokens].sort()).toEqual(viaReviver(t).sort());
      const parsed = leaves(parseExact(t)).filter((s) => /^-?\d+$/.test(s));
      expect(parsed.map((s) => BigInt(s).toString())).toEqual(tokens);
      expect(tokens.some((x) => BigInt(x) > LIMIT)).toBe(true);
    });
  }
  it("JSON.parse alone would change 37 of the 49 large integers of the 2020-03-13 prediction", () => {
    const large = intTokens(text("2020-03-13/prediction.json")).filter((x) => BigInt(x) > LIMIT);
    expect(large).toHaveLength(49);
    expect(large.filter((x) => BigInt(Number(x)).toString() !== x)).toHaveLength(37);
  });
  it("strings, decimals and exponents are left alone", () => {
    expect(parseExact('{"a 12":"9007199254740993","b":-1.5,"c":1e3,"d":9007199254740993,"e":"x\\"7","f":[0,true,null]}')).toEqual({
      "a 12": "9007199254740993", b: -1.5, c: 1000, d: "9007199254740993", e: 'x"7', f: ["0", true, null],
    });
  });
  it("small refuses what a number cannot hold; big refuses what is not an integer", () => {
    expect(small("511")).toBe(511);
    expect(() => small("9007199254740993")).toThrow(/safe/);
    for (const x of [1, "1.5", "", null, "0x1"]) expect(() => big(x)).toThrow(/integer/);
  });
  it("literals carry the exact digits", () => {
    expect(literal({ a: 1064961610233482096n, b: [1, "x"], c: [] })).toBe('{\n "a": 1064961610233482096n,\n "b": [\n  1,\n  "x"\n ],\n "c": []\n}');
  });
});
