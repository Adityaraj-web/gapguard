// Post-build checks on web/out (npm run build && npm run test:out). Offline: reads files only.
//  1. Every headline number on / equals headline.json: its value attribute is the exact JSON value and its text is
//     money(value) (as REPORT.md rounds it).
//  2. The full statement on / equals REPORT.md line 7 without markdown; the replay label is on the first screen; the
//     scorecard's verdicts are the JSON's; every number resolves to a Sources entry through its section's marker
//     or its own; the Sources list shows no hex but run ids outside its verification details;
//     no raw field name is visible outside the Sources list.
//  3. Secret scan: no env names, no private RPC host, F09's SECRET_PATTERNS, and no bare 32-byte hex outside the
//     owner-reviewed allowlist (test/out/hex-allowlist.json, A9), except the transaction hashes of the three runs the
//     F10b pages show, read from the committed txs.json (D-028; test/out/secret-scan.ts).
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { HEADLINE_JSON } from "@/generated/headline";
import { money } from "@/lib/format";
import { TX_RUNS, txHashes, txsPath, unexplained } from "./secret-scan";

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
  const rendered = html.replace(/<script[\s\S]*?<\/script>/g, ""); // drop the RSC payload that repeats the text
  const J = JSON.parse(HEADLINE_JSON);
  it("the replay label is on the first screen, links to /method and names the closures and the run", () => {
    const m = rendered.match(/<p class="label"><a href="\/method\/">([\s\S]*?)<\/a><\/p>/);
    expect(m).not.toBeNull();
    expect(textOf(m![1])).toBe(`Historical replay of ${J.n_closures} weekend and holiday closures, 2015–2026 · a model, not live evidence · run ${J.primary_run_id}`);
    expect(rendered.indexOf('class="label"')).toBeLessThan(rendered.indexOf('id="statement"'));
  });
  it("one line after the replay label links to the simulator and the timeline, with plain links", () => {
    const m = rendered.match(/<p class="label">[\s\S]*?<\/p><p class="try">([\s\S]*?)<\/p>/);
    expect(m).not.toBeNull();
    expect(textOf(m![1])).toBe("Try it: clear a real closure's cross with your own bids in the simulator, or follow one testnet window in the timeline.");
    expect([...m![1].matchAll(/<a href="([^"]+)">/g)].map((x) => x[1])).toEqual(["/simulator/", "/timeline/"]);
  });
  it("the scorecard's verdicts are the JSON's: M3 better, M4 and M2b equal, M2a not better, M5 a cost", () => {
    const v = Object.fromEntries([...rendered.matchAll(/data-verdict="([^"]+)">([\s\S]*?)<\/td>/g)].map(([, id, t]) => [id, textOf(t)]));
    expect(v).toEqual({ M3: "better", M4: "equal", M2b: "equal", M2a: "not better", M5: "cost" });
    expect(J.H_gg_borrower_cost_usd).toBeLessThan(J.G_sq_borrower_cost_usd);
    expect(J.equal_on).toEqual(expect.arrayContaining(["M4", "M2b"]));
    expect(J.not_better_on).toContain("M2a");
  });
  it("M2a in the detailed table carries 'not better', the only such row", () => {
    const table = rendered.slice(rendered.indexOf('id="measures"'));
    const rows = table.slice(table.indexOf("<tbody"), table.indexOf("</tbody>")).split("<tr").map(textOf);
    const m2a = rows.filter((t) => t.includes("M2a · Stuck at resume"));
    expect(m2a).toHaveLength(1);
    expect(m2a[0]).toContain("not better");
    expect(rows.filter((t) => t.includes("not better"))).toHaveLength(1);
  });
  it("every number resolves to source 1 (headline.json) through its section's marker or its own", () => {
    const nums = [...rendered.matchAll(/data-src="headline\.([^"]+)"[^>]*>[^<]*<\/data>(<sup class="fn"><a href="#src-(\d+)")?/g)];
    expect(nums.length).toBeGreaterThanOrEqual(20);
    for (const m of nums) {
      if (m[3]) {
        expect(m[3], m[1]).toBe("1");
        continue;
      }
      const at = m.index!;
      const open = rendered.lastIndexOf("<section", at);
      expect(open, m[1]).toBeGreaterThan(-1);
      expect(rendered.indexOf("</section>", open), m[1]).toBeGreaterThan(at); // the number is inside that section
      const tag = rendered.slice(open, rendered.indexOf(">", open) + 1);
      expect(tag, m[1]).toContain('data-fn="1"');
      const head = rendered.slice(open, rendered.indexOf("</h2>", open));
      expect(head, m[1]).toContain('<sup class="fn"><a href="#src-1"');
    }
  });
  it("source 1 names the replay results, headline.json and its sha256 (in the verification details)", () => {
    const src1 = rendered.match(/<li id="src-1">([\s\S]*?)<\/li>/);
    expect(src1).not.toBeNull();
    const headlineSha = createHash("sha256").update(readFileSync(join(REPO, "py/results/f08/headline.json"))).digest("hex");
    expect(textOf(src1![1])).toContain("headline.json");
    expect(src1![1]).toContain(`title="${headlineSha}"`);
    expect(textOf(src1![1])).toContain(J.primary_run_id);
  });
  it("the Sources list shows no hex outside its verification details, except run ids", () => {
    const list = rendered.slice(rendered.indexOf('<ol class="sources">'), rendered.indexOf("</ol>", rendered.indexOf('<ol class="sources">')));
    const visible = textOf(list.replace(/<details>[\s\S]*?<\/details>/g, ""));
    const hex = visible.match(/\b[0-9a-f]{7,}\b/g) ?? [];
    expect(hex.length).toBeGreaterThan(0);
    for (const x of hex) expect([J.primary_run_id], x).toContain(x);
  });
  it("every footnote marker points at a Sources entry", () => {
    const ids = new Set([...rendered.matchAll(/<li id="(src-\d+)">/g)].map((m) => m[1]));
    const refs = [...rendered.matchAll(/<sup class="fn"><a href="#(src-\d+)"/g)].map((m) => m[1]);
    expect(refs.length).toBeGreaterThanOrEqual(4);
    for (const r of refs) expect(ids.has(r), r).toBe(true);
    expect(ids).toEqual(new Set(["src-1", "src-2", "src-3"]));
    expect(new Set(refs)).toEqual(ids);
  });
  it("no raw headline.json field name is visible above the Sources list", () => {
    const visible = textOf(rendered.slice(0, rendered.indexOf('id="sources"')));
    const names = Object.keys(J).filter((k) => k.includes("_"));
    for (const n of names) expect(visible.includes(n), n).toBe(false);
  });
});

// ---------------------------------------------------------------- /simulator (F10b)
const page = (p: string) => readFileSync(join(OUT, p, "index.html"), "utf8");
/** The page's own scripts, joined. */
const scripts = (p: string) =>
  [...new Set([...page(p).matchAll(/\/_next\/static\/[^"'\\ ]+\.js/g)].map((m) => m[0]))].map((f) => readFileSync(join(OUT, f), "utf8")).join("\n");

describe("/simulator is complete without JavaScript", () => {
  const html = page("simulator").replace(/<script[\s\S]*?<\/script>/g, "");
  const text = textOf(html);
  const byId = (id: string) => textOf(html.match(new RegExp(`<p[^>]*id="${id}"[^>]*>([\\s\\S]*?)</p>`))![1]);
  it("the default is the testnet's own book: 2025-04-04, TSLA, equal in every compared integer", () => {
    expect(byId("equality")).toContain("Equal to the testnet result in all 24 integers.");
    expect(byId("equality")).toContain("window 90000002");
    expect(byId("verdict")).toBe("The cross clears at $327.32. It sells 1.0649 TSLA of 1.0649 TSLA and raises 348.58 test USDC; the one bid at the clearing price buys what is left.");
    expect(html).toContain("<noscript>");
  });
  it("the labels: a simulation, a replay on testnet time, the prices' day, a closure chosen by rule, a different book", () => {
    expect(text.split("Simulation using the same maths as the contracts. Nothing here is sent to a chain.")).toHaveLength(3); // title and result
    expect(text).toContain("The set-up is a historical replay on testnet time; testnet values are not mainnet evidence.");
    expect(text).toContain("its gap is applied to prices of 12 December 2026.");
    expect(byId("closure-label")).toBe("This closure was chosen by a stated rule to show the clearing path, not as evidence.");
    expect(text).toContain("A different book: the same closure in the main backtest (F08)");
    expect(text).toContain("The collateral of AMZN and TSLA was worth only $0.23 in total, less than the smallest bid the contract takes (10 USDC).");
  });
});

describe("H18-H19: wording of /simulator and /timeline", () => {
  for (const p of ["simulator", "timeline"]) {
    const html = page(p).replace(/<script[\s\S]*?<\/script>/g, "");
    it(`/${p}: the frozen price is never called a close or an anchor, in text or labels`, () => {
      expect(html).not.toMatch(/last clos|closing price|anchor(?!\w*=)/i);
    });
    it(`/${p}: no "pro rata" or "marginal tick", and F08 is first named as the main backtest`, () => {
      expect(html).not.toMatch(/pro rata|marginal/i);
      const t = textOf(html.slice(html.indexOf("<main")));
      if (t.includes("F08")) expect(t.indexOf("main backtest (F08)")).toBe(t.indexOf("F08") - "main backtest (".length);
    });
  }
  it("/timeline says Frozen price", () => {
    expect(textOf(page("timeline"))).toContain("Frozen price");
  });
});

describe("the static pages hold no chain code and load only the site's own files", () => {
  for (const p of ["simulator", "timeline"]) {
    it(`/${p}: no RPC host and no eth_call in its scripts; the control /cross holds both`, () => {
      for (const x of ["rpc.testnet.chain.robinhood.com", "eth_call"]) {
        expect(scripts("cross").includes(x), `control: ${x}`).toBe(true);
        expect(scripts(p).includes(x), x).toBe(false);
      }
    });
    it(`/${p}: every script, style, font and image is same-origin`, () => {
      const urls = [...page(p).matchAll(/<(?:script|img|source|iframe)\b[^>]*?\ssrc="([^"]+)"|<link\b[^>]*?\shref="([^"]+)"/g)].map((m) => m[1] ?? m[2]);
      expect(urls.length).toBeGreaterThan(3);
      for (const u of urls) expect(u).toMatch(/^\/(?!\/)/);
    });
  }
});

// ---------------------------------------------------------------- /timeline (F10b)
describe("/timeline is complete without JavaScript", () => {
  const html = page("timeline").replace(/<script[\s\S]*?<\/script>/g, "");
  const text = textOf(html);
  const RUN = "py/demo/runs/testnet/f10-acceptance-2025-04-04";
  const json = (f: string) => JSON.parse(readFileSync(join(REPO, RUN, `${f}.json`), "utf8"));
  it("the 86 hashes of txs.json, each linked once, in chain order, with their status", () => {
    const got = [...html.matchAll(/<li data-status="(\d)">[\s\S]*?href="https:\/\/explorer\.testnet\.chain\.robinhood\.com\/tx\/(0x[0-9a-f]{64})"/g)].map((m) => [m[2], Number(m[1])]);
    const want = (json("txs") as { hash: string; status: number }[]).map((t) => [t.hash, t.status]);
    expect(want).toHaveLength(86);
    expect(got).toEqual(want);
    expect(html.match(/\/tx\/0x/g)).toHaveLength(86);
    expect(html.match(/reverted, as expected/g)).toHaveLength(1);
  });
  it("eleven steps in order, each with its phase", () => {
    expect([...html.matchAll(/<li id="step-(\d+)">/g)].map((m) => Number(m[1]))).toEqual([...Array(11).keys()]);
    expect([...html.matchAll(/phase <b>([a-z]+)<\/b>/g)].map((m) => m[1])).toEqual(["open", ...Array(4).fill("frozen"), ...Array(6).fill("reopening")]);
  });
  it("H15: the stepper starts at step 0 with Previous disabled, and is hidden without JavaScript", () => {
    const at = html.indexOf('id="stepper"');
    const panel = textOf(html.slice(at, html.indexOf("</section>", at)));
    expect(at).toBeGreaterThan(-1);
    expect(panel).toContain("Step 0 of 10");
    expect(panel).not.toContain("First step");
    expect(html.slice(at)).toMatch(/aria-disabled="true"[^>]*>Previous</);
    expect(html.slice(at)).toMatch(/aria-disabled="false"[^>]*>Next</);
    expect(html).toContain("<noscript><style>#stepper-panel,.strip-current,.js-only{display:none}</style></noscript>");
  });
  it("the labels and the closing check, from the run's files", () => {
    expect(text).toContain("This is a historical replay on testnet time; testnet values are not mainnet evidence.");
    expect(text).toContain("applied to prices of 12 December 2026.");
    expect(text).toContain("chosen by a stated rule to show the clearing path, not as evidence.");
    const inv = json("invariants") as { ok: boolean }[];
    expect([json("compare").exact, json("compare").fields_compared, inv.length, inv.every((x) => x.ok)]).toEqual([true, 136, 28, true]);
    expect(textOf(html.match(/<p[^>]*id="closing"[^>]*>([\s\S]*?)<\/p>/)![1])).toBe(
      "EXACT means that the contracts did what our own model predicted, to the last unit: 136 fields compared, none different. It checks the implementation; it is not outside proof. 28 of 28 accounting checks held after the run. No outside bid was in this window.",
    );
  });
  it("H17: a plain link near the top jumps to the result", () => {
    const at = html.indexOf('<a href="#check">Jump to the result at the end</a>');
    expect(at).toBeGreaterThan(-1);
    expect(at).toBeLessThan(html.indexOf('id="stepper"'));
    expect(html).toMatch(/<h2 id="check">/);
  });
  it("'replay' appears only in the testnet label", () => {
    expect(text.replaceAll(/historical replay on testnet time/g, "")).not.toMatch(/replay/i);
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

describe("every page is set as the note: masthead, footnotes that resolve, the testnet label", () => {
  const PAGES = [
    ["/", "index.html"],
    ["/simulator/", "simulator/index.html"],
    ["/timeline/", "timeline/index.html"],
    ["/weekend/", "weekend/index.html"],
    ["/market/", "market/index.html"],
    ["/cross/", "cross/index.html"],
    ["/method/", "method/index.html"],
  ] as const;
  for (const [href, file] of PAGES) {
    const html = readFileSync(join(OUT, file), "utf8").replace(/<script[\s\S]*?<\/script>/g, "");
    it(`${href}: the masthead marks this page current, and only this one`, () => {
      const nav = html.match(/<nav aria-label="Pages" class="mast-nav">([\s\S]*?)<\/nav>/);
      expect(nav).not.toBeNull();
      const cur = [...nav![1].matchAll(/<a href="([^"]+)"[^>]*aria-current="page"/g)].map((m) => m[1]);
      expect(cur).toEqual([href]);
      expect(html).toContain('class="strip"');
    });
    it(`${href}: every footnote marker points at an entry of its Sources list, and every entry is used`, () => {
      const ids = new Set([...html.matchAll(/<li id="(src-\d+)">/g)].map((m) => m[1]));
      const refs = new Set([...html.matchAll(/<sup class="fn"><a href="#(src-\d+)"/g)].map((m) => m[1]));
      expect(ids.size).toBeGreaterThan(0);
      for (const r of refs) expect(ids.has(r), r).toBe(true);
      if (["/", "/simulator/", "/timeline/", "/method/"].includes(href)) expect(refs).toEqual(ids); // static pages: all markers render at build
    });
    it(`${href}: the footer carries the F09 testnet label; no old chrome`, () => {
      expect(textOf(html)).toContain("Testnet pages are a historical replay on testnet time; testnet values are not mainnet evidence.");
      expect(html).not.toContain("test tokens only");
      expect(html).toContain('<body class="rn ');
    });
  }
  it("/method: the closures in the band test are F03's on the replay's manifest, also after a weekly refit; no stale 651", () => {
    const html = readFileSync(join(OUT, "method/index.html"), "utf8").replace(/<script[\s\S]*?<\/script>/g, "");
    const bp = JSON.parse(readFileSync(join(REPO, "py/params/band_params.json"), "utf8"));
    const J = JSON.parse(HEADLINE_JSON);
    const m = html.match(/<data value="(\d+)" data-src="band_params\.fallback\.n_closures"[^>]*>(\d+)<\/data><sup class="fn"><a href="#(src-\d+)"/);
    expect(m).not.toBeNull();
    expect(Number(m![1])).toBe(J.n_closures);
    expect(Number(m![2])).toBe(J.n_closures);
    // F03 is refitted every week, the replay stays on its pinned manifest. So check the number on that manifest:
    // F03 was fitted on it (runs.jsonl), and the replay's closures are exactly F03's gaps up to its last closure.
    const text = (p: string) => readFileSync(join(REPO, p), "utf8").trim().split("\n");
    const closures = (p: string) => {
      const [head, ...rows] = text(p).map((l) => l.split(","));
      const [ci, gi] = [head!.indexOf("closure_id"), head!.indexOf("g")];
      expect(ci).toBeGreaterThanOrEqual(0);
      return [...new Set(rows.filter((r) => gi < 0 || r[gi] !== "").map((r) => r[ci]!))].sort();
    };
    const fits = text("py/results/f03/runs.jsonl").map((l) => JSON.parse(l).manifest_sha256);
    expect(fits).toContain(J.data_manifest_sha256);
    const replay = closures(`py/results/f08/runs/${J.primary_run_id}.csv`);
    const gaps = closures("py/data/gaps.csv");
    expect(replay.length).toBe(J.n_closures);
    expect(gaps.filter((c) => c <= replay.at(-1)!)).toEqual(replay);
    // The current fit: on its own manifest, which is the committed data, and never fewer closures than the replay.
    expect(bp.data_manifest_sha256).toBe(createHash("sha256").update(readFileSync(join(REPO, "py/data/manifest.json"))).digest("hex"));
    expect(fits).toContain(bp.data_manifest_sha256);
    expect(bp.fallback.n_closures).toBe(gaps.length);
    expect(bp.fallback.n_closures).toBeGreaterThanOrEqual(J.n_closures);
    if (bp.data_manifest_sha256 === J.data_manifest_sha256) expect(bp.fallback.n_closures).toBe(J.n_closures);
    const src = html.match(new RegExp(`<li id="${m![3]}">([\\s\\S]*?)</li>`));
    expect(textOf(src![1])).toContain("band_params.json");
    expect(textOf(html)).not.toMatch(/\b651\b/);
    // The linked files are the ones on the replay's manifest: read them at the linked commit.
    const linked = (path: string) => {
      const l = html.match(new RegExp(`href="https://github\\.com/Adityaraj-web/gapguard/blob/([0-9a-f]{7,40})/${path.replaceAll(".", "\\.")}"`));
      expect(l, `${path}: permalink`).not.toBeNull();
      return execFileSync("git", ["show", `${l![1]}:${path}`], { cwd: REPO, encoding: "utf8" });
    };
    const pinned = JSON.parse(linked("py/params/band_params.json"));
    expect(pinned.data_manifest_sha256).toBe(J.data_manifest_sha256);
    expect(pinned.fallback.n_closures).toBe(J.n_closures);
    expect(src![1]).toMatch(/\/blob\/[0-9a-f]{7,40}\/py\/params\/band_params\.json"/);
    expect(linked("py/results/f03/REPORT.md")).toContain(`all ${J.n_closures} closures`);
  });
  it("no page links to a weekly-changing file on main", () => {
    const weekly = /\/blob\/main\/(py\/(data|params|results\/f03)|research\/spike\/data|cre\/gapguard-workflow\/generated)\//;
    for (const f of walk(OUT).filter((f) => f.endsWith(".html"))) expect(readFileSync(f, "utf8"), f).not.toMatch(weekly);
  });
});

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
  it("every bare 32-byte hex is on the owner-reviewed allowlist, or a committed transaction hash of the three runs (A9, D-028)", () => {
    expect(existsSync(ALLOW), "test/out/hex-allowlist.json missing: run node scripts/hex-candidates.ts").toBe(true);
    const allow = new Set((JSON.parse(readFileSync(ALLOW, "utf8")).entries as { hex: string }[]).map((e) => e.hex));
    // from HEAD, so an uncommitted edit of a txs.json cannot widen the rule
    const show = (p: string) => execFileSync("git", ["show", `HEAD:${p}`], { cwd: REPO, encoding: "utf8", maxBuffer: 1 << 26 });
    const txs = new Set(TX_RUNS.flatMap((r) => txHashes(show(txsPath(r)))));
    const found = hexInOut();
    expect(unexplained(found.keys(), allow, txs).map((h) => `${h} in ${found.get(h)!.join(", ")}`)).toEqual([]);
  });
});
