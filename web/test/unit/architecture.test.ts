import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { architectureSvg, BOXES, TITLE } from "@/lib/architecture";

describe("architecture figure (Q6): one source for /method and public/architecture.svg", () => {
  it("the committed public/architecture.svg equals architectureSvg(true) (run node scripts/figures.ts)", () => {
    expect(readFileSync(new URL("../../public/architecture.svg", import.meta.url), "utf8")).toBe(architectureSvg(true) + "\n");
  });
  it("both versions name every box in text, with a title and a description", () => {
    for (const s of [architectureSvg(true), architectureSvg(false), architectureSvg(false, "narrow")]) {
      expect(s).toMatch(new RegExp(`<title id="gg-arch(-n)?-title">${TITLE}</title>`));
      expect(s).toMatch(/<desc id="gg-arch(-n)?-desc">.+<\/desc>/);
      for (const b of BOXES) expect(s).toContain(`>${b.title}</text>`);
    }
  });
  it("standalone carries its own colours for both themes; inline uses only the page tokens", () => {
    expect(architectureSvg(true)).toMatch(/prefers-color-scheme: dark/);
    expect(architectureSvg(false)).not.toMatch(/#[0-9a-f]{6}/i);
    expect(architectureSvg(true) + architectureSvg(false)).not.toMatch(/gradient|filter|shadow/i);
  });
  it("the two layouts use distinct ids (both are in the /method DOM)", () => {
    const ids = (s: string) => [...s.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]);
    const a = ids(architectureSvg(false)), b = ids(architectureSvg(false, "narrow"));
    expect(a.filter((x) => b.includes(x))).toEqual([]);
  });
});
