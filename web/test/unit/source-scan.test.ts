import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Plan §6: nothing in web/src reads env or .env, no NEXT_PUBLIC_, no import from outside web/, one RPC URL.
const WEB = resolve(__dirname, "../..");
const SRC = join(WEB, "src");
const files = (d: string): string[] =>
  readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? files(join(d, f)) : [join(d, f)]));
const code = files(SRC).filter((f) => /\.(ts|tsx|css|json)$/.test(f));
const text = (f: string) => readFileSync(f, "utf8");

describe("web/src source scan", () => {
  it("has sources to scan", () => expect(code.length).toBeGreaterThan(5));

  it("no process.env (except NODE_ENV), no import.meta.env, no NEXT_PUBLIC_, no .env reads", () => {
    for (const f of code) {
      const t = text(f);
      expect(t.replace(/process\.env\.NODE_ENV/g, ""), relative(WEB, f)).not.toMatch(/process\.env/);
      expect(t, relative(WEB, f)).not.toMatch(/import\.meta\.env|NEXT_PUBLIC_|dotenv|["'`][^"'`]*\.env["'`]/);
    }
  });

  it("no import resolves outside web/", () => {
    const re = /(?:from\s+|import\s*\(\s*|require\s*\(\s*)["'](\.[^"']+)["']/g;
    for (const f of code) {
      for (const m of text(f).matchAll(re)) {
        const target = resolve(f, "..", m[1]);
        expect(target.startsWith(WEB + "/"), `${relative(WEB, f)} imports ${m[1]}`).toBe(true);
      }
    }
  });

  it("the only RPC endpoint is the committed public one; no provider hosts or key-shaped URLs", () => {
    for (const f of code) {
      const t = text(f);
      expect(t, relative(WEB, f)).not.toMatch(/alchemy|infura|quicknode|drpc|ankr|\/v2\/[A-Za-z0-9_-]{16,}/i);
      for (const m of t.matchAll(/https?:\/\/rpc[.\w-]*/g)) expect(m[0]).toBe("https://rpc.testnet.chain.robinhood.com");
    }
  });
});
