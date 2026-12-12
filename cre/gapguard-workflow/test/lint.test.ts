// T-L1: workflow sources use no clock, randomness, ambient I/O or Node APIs; configs hold no keys or keyed URLs.
import { describe, expect, test } from "bun:test";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { EVMClient } from "@chainlink/cre-sdk";
import { CHAIN_SELECTORS } from "../lib/chains";

const ROOT = join(import.meta.dir, "..");
const files = (d: string): string[] =>
  readdirSync(join(ROOT, d)).flatMap((f) => (statSync(join(ROOT, d, f)).isDirectory() ? files(join(d, f)) : f.endsWith(".ts") ? [join(d, f)] : []));
const SRC = ["main.ts", ...files("handlers"), ...files("lib"), ...files("generated")];
const strip = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");

describe("T-L1 workflow source", () => {
  test(`${SRC.length} files scanned`, () => expect(SRC.length).toBeGreaterThan(10));
  for (const f of SRC) {
    test(f, () => {
      const s = strip(readFileSync(join(ROOT, f), "utf8"));
      for (const re of [/\bDate\b/, /Math\.random/, /\bfetch\s*\(/, /["']node:/, /\bprocess\./, /\brequire\s*\(/, /setTimeout|setInterval/, /performance\.now/]) {
        expect({ f, hit: re.test(s) ? re.source : null }).toEqual({ f, hit: null });
      }
    });
  }
});

describe("T-L1 configs", () => {
  const cfgs = [...readdirSync(join(ROOT, "config")).filter((f) => f.endsWith(".json") && f !== "demo.local.json").map((f) => join(ROOT, "config", f)), join(ROOT, "..", "project.yaml")];
  for (const f of cfgs) {
    test(f.slice(ROOT.length - 17), () => {
      const s = readFileSync(f, "utf8");
      expect(/(?<![0-9a-fA-Fx])(0x)?[0-9a-fA-F]{64}(?![0-9a-fA-F])/.test(s)).toBe(false); // no 32-byte hex (keys)
      expect(/https?:\/\/[^\s"'$]*(alchemy|infura|drpc|quiknode|ankr|blast|\/v2\/|\/v3\/|api[_-]?key|token=)/i.test(s)).toBe(false);
      expect(/https?:\/\/(?!127\.0\.0\.1|api\.hyperliquid\.xyz)/.test(s)).toBe(false); // RPCs only as ${VAR}
    });
  }
});

describe("chain selectors", () => {
  test("lib/chains.ts = SDK SUPPORTED_CHAIN_SELECTORS", () => {
    const sdk = (EVMClient as unknown as { SUPPORTED_CHAIN_SELECTORS: Record<string, bigint> }).SUPPORTED_CHAIN_SELECTORS;
    for (const [k, v] of Object.entries(CHAIN_SELECTORS)) expect(sdk[k]).toBe(v);
    expect(CHAIN_SELECTORS["robinhood-testnet"]).toBe(2032988798112970440n);
  });
});
