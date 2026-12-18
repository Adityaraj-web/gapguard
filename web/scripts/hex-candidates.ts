// Lists every bare 32-byte hex string in web/out with where it occurs, a short context and a source if it is one of
// ours (generated files, headline/manifest/csv sha256). For the owner's A9 review before hex-allowlist.json is written.
// `node scripts/hex-candidates.ts` (prints) · `node scripts/hex-candidates.ts --write <reviewed sources JSON>` is not
// offered: the allowlist is written by hand from this output after review.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const OUT = new URL("../out", import.meta.url).pathname;
const GEN = new URL("../src/generated", import.meta.url).pathname;
const walk = (d: string): string[] => readdirSync(d).flatMap((f) => (statSync(join(d, f)).isDirectory() ? walk(join(d, f)) : [join(d, f)]));
const HEX64 = /(?<![0-9a-fA-F])(?:0x)?[0-9a-fA-F]{64}(?![0-9a-fA-F])/g;

const ours = new Map<string, string>();
for (const f of walk(GEN)) {
  const s = readFileSync(f, "utf8");
  for (const m of s.matchAll(HEX64)) {
    const h = m[0].toLowerCase().replace(/^0x/, "");
    if (ours.has(h)) continue;
    const ctx = s.slice(Math.max(0, m.index! - 50), m.index!).replace(/\s+/g, " ");
    ours.set(h, `src/generated/${f.slice(GEN.length + 1)} …${ctx.slice(-50)}`);
  }
}

const found = new Map<string, { files: Set<string>; ctx: string }>();
for (const f of walk(OUT).filter((f) => /\.(html|js|css|txt|json|svg|xml|map)$/.test(f))) {
  const s = readFileSync(f, "utf8");
  for (const m of s.matchAll(HEX64)) {
    const h = m[0].toLowerCase().replace(/^0x/, "");
    const e = found.get(h) ?? { files: new Set<string>(), ctx: s.slice(Math.max(0, m.index! - 60), m.index!).replace(/\s+/g, " ") };
    e.files.add(f.slice(OUT.length + 1).replace(/_next\/static\/chunks\/[^/]+$/, "_next/static/chunks/*"));
    found.set(h, e);
  }
}
for (const [h, e] of [...found.entries()].sort()) {
  console.log(`${h}\n  files: ${[...e.files].join(", ")}\n  before: …${e.ctx.slice(-60)}\n  ours: ${ours.get(h) ?? "no (library constant? check)"}\n`);
}
console.log(`${found.size} distinct 32-byte hex strings`);
