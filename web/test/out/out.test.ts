// Post-build checks on web/out (npm run build && npm run test:out). Offline: reads files only.
//  1. Every headline number on / equals headline.json: its value attribute is the exact JSON value and its text is
//     money(value) (as REPORT.md rounds it).
//  2. The full statement on / equals REPORT.md line 7 without markdown; the replay label is visible above the first h2.
//  3. Secret scan: no env names, no private RPC host, F09's SECRET_PATTERNS, and no bare 32-byte hex outside the
//     owner-reviewed allowlist (test/out/hex-allowlist.json, A9).
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { HEADLINE_JSON } from "@/generated/headline";
import { money } from "@/lib/format";

const OUT = fileURLToPath(new URL("../../out", import.meta.url));
const REPO = fileURLToPath(new URL("../../..", import.meta.url));
const ALLOW = fileURLToPath(new URL("./hex-allowlist.json", import.meta.url));

const walk = (d: string): string[] => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]));
const TEXT = /\.(html|js|css|txt|json|svg|xml|map)$/;
const decode = (s: string) =>
  s.replace(/&#x27;/g, "'").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const textOf = (html: string) => decode(html.replace(/<!-- -->/g, "").replace(/<[^>]+>/g, ""));

function field(path: string): unknown {
  let v: unknown = JSON.parse(HEADLINE_JSON);
  for (const k of path.split(".")) v = (v as Record<string, unknown>)[k];
  return v;
}

describe("out/ exists", () => {
  it("was built", () => expect(existsSync(join(OUT, "index.html"))).toBe(true));
});

describe("/ numbers equal headline.json", () => {
  const html = readFileSync(join(OUT, "index.html"), "utf8");
  const nums = [...html.matchAll(/<data value="([^"]*)" data-src="headline\.([^"]+)"[^>]*>([\s\S]*?)<\/data>/g)];
  it("at least 20 numbers carry their source field", () => expect(nums.length).toBeGreaterThanOrEqual(20));
  it("each one's value is the exact JSON value and its text is money(value)", () => {
    for (const [, value, path, text] of nums) {
      const v = field(path);
      expect(typeof v, path).toBe("number");
      expect(value, path).toBe(String(v));
      expect(textOf(text), path).toBe(money(v as number));
    }
  });
  it("the full statement equals REPORT.md line 7 without markdown", () => {
    const line7 = readFileSync(join(REPO, "py/results/f08/REPORT.md"), "utf8").split("\n")[6];
    const m = html.match(/<p[^>]*id="full-statement"[^>]*>([\s\S]*?)<\/p>/);
    expect(m).not.toBeNull();
    expect(textOf(m![1])).toBe(line7.replace(/\*\*|`/g, ""));
  });
  it("the replay label is visible above the first section heading", () => {
    const label = html.indexOf("Labelled historical replay · a model");
    expect(label).toBeGreaterThan(-1);
    expect(label).toBeLessThan(html.indexOf("<h2"));
  });
  it("the lead names the M2a verdict beside the figures", () => {
    const rendered = html.replace(/<script[\s\S]*?<\/script>/g, "");
    const lead = rendered.slice(0, rendered.indexOf("<h2"));
    expect(textOf(lead)).toContain("Gapguard not better on M2a");
  });
  it("M2a carries the 'Gapguard not better' tag", () => {
    const rendered = html.replace(/<script[\s\S]*?<\/script>/g, ""); // drop the RSC payload that repeats the text
    // The measures table only: the lead also says "Gapguard not better on M2a", beside the figures (F10-design).
    const table = rendered.slice(rendered.indexOf('id="measures"'));
    const rows = table.slice(table.indexOf("<tbody"), table.indexOf("</tbody>")).split("<tr").map(textOf);
    const m2a = rows.filter((t) => t.includes("M2a · Stuck at resume"));
    expect(m2a).toHaveLength(1);
    expect(m2a[0]).toContain("Gapguard not better");
    expect(rows.filter((t) => t.includes("Gapguard not better"))).toHaveLength(1);
  });
});

// ---------------------------------------------------------------- secret scan

// F09 SECRET_PATTERNS (py/tests/test_demo_model.py), as regular expressions.
const SECRET_PATTERNS = [/private[_-]?key\s*[:=]/i, /mnemonic/i, /password\s*[:=]/i, /api[_-]?key\s*[:=]/i, /https?:\/\/[^\s"']*\?[^\s"']*key=/, /BEGIN [A-Z ]*PRIVATE KEY/i];
// In minified JS the three "name = value" patterns also match field assignments of URL/form libraries (the URL polyfill
// Next bundles writes s.password="" and s.password=r.password); there they require a non-empty string literal value.
const JS_PATTERNS = [
  /\bprivate[_-]?key\s*[:=]\s*["'`][^"'`]+["'`]/i,
  /\bmnemonic\s*[:=]\s*["'`][^"'`]+["'`]/i,
  /\bpassword\s*[:=]\s*["'`][^"'`]+["'`]/i,
  /\bapi[_-]?key\s*[:=]\s*["'`][^"'`]+["'`]/i,
  SECRET_PATTERNS[4],
  SECRET_PATTERNS[5],
];
const NAMES = ["RH_TESTNET" + "_RPC_URL", "BASE" + "_RPC_URL", "CRE_ETH" + "_PRIVATE_KEY", "ETH" + "_PASSWORD", "NEXT" + "_PUBLIC_", "alchemy" + ".com", "alchemy" + "api"];
const HEX64 = /(?<![0-9a-fA-F])(?:0x)?[0-9a-fA-F]{64}(?![0-9a-fA-F])/g;

/** Every bare 64-hex string in out/, normalised (lowercase, no 0x), with the files it is in. */
function hexInOut(): Map<string, string[]> {
  const m = new Map<string, string[]>();
  for (const f of walk(OUT).filter((f) => TEXT.test(f))) {
    for (const [h] of readFileSync(f, "utf8").matchAll(HEX64)) {
      const k = h.toLowerCase().replace(/^0x/, "");
      const fs = m.get(k) ?? [];
      const rel = f.slice(OUT.length + 1);
      if (!fs.includes(rel)) fs.push(rel);
      m.set(k, fs);
    }
  }
  return m;
}

describe("secret scan of out/", () => {
  const files = walk(OUT).filter((f) => TEXT.test(f));
  it("no env names or private RPC hosts", () => {
    for (const f of files) {
      const s = readFileSync(f, "utf8");
      for (const n of NAMES) expect(s.includes(n), `${f}: ${n}`).toBe(false);
    }
  });
  it("no F09 secret pattern (JS: with a non-empty literal value)", () => {
    for (const f of files) {
      const s = readFileSync(f, "utf8");
      for (const p of f.endsWith(".js") ? JS_PATTERNS : SECRET_PATTERNS) expect(p.test(s), `${f}: ${p}`).toBe(false);
    }
  });
  it("the only RPC URL is the public one", () => {
    const urls = new Set<string>();
    for (const f of files) for (const [u] of readFileSync(f, "utf8").matchAll(/https?:\/\/[a-z0-9.-]*rpc[a-z0-9.-]*/gi)) urls.add(u);
    expect([...urls].sort()).toEqual(["https://rpc.testnet.chain.robinhood.com"]);
  });
  it("every bare 32-byte hex is on the owner-reviewed allowlist (A9)", () => {
    expect(existsSync(ALLOW), "test/out/hex-allowlist.json missing: run node scripts/hex-candidates.ts").toBe(true);
    const allow = new Set((JSON.parse(readFileSync(ALLOW, "utf8")).entries as { hex: string }[]).map((e) => e.hex));
    const extra = [...hexInOut().entries()].filter(([h]) => !allow.has(h));
    expect(extra.map(([h, fs]) => `${h} in ${fs.join(", ")}`)).toEqual([]);
  });
});
