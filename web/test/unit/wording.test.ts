import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { MODE } from "@/lib/cross";
import { MODE_WORDS } from "@/lib/crossview";
import { modeWords } from "@/lib/simulator";

describe("H19: plain words for a pro-rata clear on /simulator and /timeline", () => {
  it("one bid at the clearing price buys what is left; several share it by budget", () => {
    expect(modeWords(MODE.PRO_RATA, 1)).toBe("the one bid at the clearing price buys what is left");
    expect(modeWords(MODE.PRO_RATA, 2)).toBe("bids at the clearing price share what is left in proportion to their budgets");
  });
  it("other modes, and /cross's own words, are unchanged", () => {
    for (const m of [MODE.NO_SUPPLY, MODE.NO_DEMAND, MODE.BETWEEN, MODE.EXACT, MODE.UNDER]) expect(modeWords(m, 1)).toBe(MODE_WORDS[m]);
    expect(MODE_WORDS[MODE.PRO_RATA]).toBe("the marginal tick fills pro rata");
  });
});

describe("H20: the footnote marker stays inside its own line", () => {
  it("is raised by a relative offset, not by vertical-align: super", () => {
    const rule = readFileSync(new URL("../../src/app/globals.css", import.meta.url), "utf8").match(/\.rn \.fn \{[^}]*\}/)![0];
    expect(rule).not.toContain("super");
    expect(rule).toContain("position: relative");
    expect(rule).toContain("line-height: 0");
  });
});

describe("H21: /weekend and /method do not call the frozen price a close", () => {
  for (const [file, says] of [["weekend/WeekendView.tsx", "<dt>Frozen price (replayed USD)</dt>"], ["method/page.tsx", "frozen price to the BandRegistry"]]) {
    it(file, () => {
      const src = readFileSync(new URL(`../../src/app/${file}`, import.meta.url), "utf8").replace(/\s+/g, " ");
      expect(src).not.toMatch(/last clos|closing price/i);
      expect(src).toContain(says);
    });
  }
});
