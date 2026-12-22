import { existsSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

// F10b §4: nothing the static pages import may reach the chain, the poller, the wallet or viem. Follows every import
// that survives compilation (type-only imports are erased) from the page and the root layout.
const SRC = resolve(__dirname, "../../src");
const BANNED = ["lib/chain.ts", "lib/reads.ts", "lib/poller.ts", "lib/wallet.ts", "lib/bid.ts"];
const PACKAGES = new Set(["react", "react-dom", "next"]);

function valueImports(file: string): string[] {
  const src = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.ES2022, true, ts.ScriptKind.TSX);
  const out: string[] = [];
  const visit = (n: ts.Node) => {
    if (ts.isImportDeclaration(n)) {
      const c = n.importClause;
      const named = c?.namedBindings && ts.isNamedImports(c.namedBindings) ? c.namedBindings.elements : null;
      const typeOnly = !!c && (c.isTypeOnly || (!c.name && !!named && named.length > 0 && named.every((e) => e.isTypeOnly)));
      if (!typeOnly) out.push((n.moduleSpecifier as ts.StringLiteral).text);
    } else if (ts.isExportDeclaration(n) && n.moduleSpecifier && !n.isTypeOnly) out.push((n.moduleSpecifier as ts.StringLiteral).text);
    else if (ts.isCallExpression(n) && (n.expression.kind === ts.SyntaxKind.ImportKeyword || n.expression.getText() === "require")) {
      if (!ts.isStringLiteral(n.arguments[0])) throw new Error(`${file}: computed import`);
      out.push((n.arguments[0] as ts.StringLiteral).text);
    }
    ts.forEachChild(n, visit);
  };
  visit(src);
  return out;
}

function reach(entry: string): { files: Set<string>; packages: Set<string> } {
  const files = new Set<string>();
  const packages = new Set<string>();
  const todo = [join(SRC, entry), join(SRC, "app/layout.tsx")];
  while (todo.length) {
    const f = todo.pop()!;
    const rel = relative(SRC, f);
    if (files.has(rel)) continue;
    files.add(rel);
    if (!/\.tsx?$/.test(f)) continue;
    for (const spec of valueImports(f)) {
      if (!spec.startsWith(".") && !spec.startsWith("@/")) {
        packages.add(spec.split("/")[0]);
        continue;
      }
      const base = spec.startsWith("@/") ? join(SRC, spec.slice(2)) : resolve(dirname(f), spec);
      const hit = [base, `${base}.ts`, `${base}.tsx`, join(base, "index.ts")].find((p) => existsSync(p) && /\.\w+$/.test(p));
      if (!hit) throw new Error(`${rel}: cannot resolve ${spec}`);
      todo.push(hit);
    }
  }
  return { files, packages };
}

describe("module boundaries of the static pages", () => {
  it("control: the same walk from /cross reaches all five chain and wallet modules and viem", () => {
    const r = reach("app/cross/page.tsx");
    for (const b of BANNED) expect(r.files.has(b), b).toBe(true);
    expect(r.packages.has("viem")).toBe(true);
  });
  for (const page of ["app/simulator/page.tsx", "app/timeline/page.tsx"])
    it(`${page} reaches none of them, nor viem, the ABIs or any package but React and Next`, () => {
      const r = reach(page);
      expect(r.files.size).toBeGreaterThan(8);
      for (const b of [...BANNED, "config/chain.ts", "generated/abi.ts"]) expect(r.files.has(b), b).toBe(false);
      expect([...r.packages].filter((p) => !PACKAGES.has(p))).toEqual([]);
    });
});
