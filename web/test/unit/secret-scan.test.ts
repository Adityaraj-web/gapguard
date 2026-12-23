import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { TX_RUNS, txHashes, txsPath, unexplained } from "../out/secret-scan";

const REPO = fileURLToPath(new URL("../../..", import.meta.url));
const show = (p: string) => execFileSync("git", ["show", `HEAD:${p}`], { cwd: REPO, encoding: "utf8", maxBuffer: 1 << 26 });
const TXS = new Set(TX_RUNS.flatMap((r) => txHashes(show(txsPath(r)))));
const NONE = new Set<string>();
const one = [...TXS][5];

describe("the 32-byte hex rule (A9, amended by D-028)", () => {
  it("the three runs give 59 + 82 + 86 hashes, all different", () => expect(TXS.size).toBe(227));
  it("a listed transaction hash passes, also in upper case or with 0x; an allowlisted value passes", () => {
    expect(unexplained([one, one.toUpperCase(), `0x${one}`], NONE, TXS)).toEqual([]);
    expect(unexplained(["ab".repeat(32)], new Set(["ab".repeat(32)]), TXS)).toEqual([]);
  });
  it("the same hash with its last digit changed fails", () => {
    const bad = one.slice(0, -1) + (one.endsWith("0") ? "1" : "0");
    expect(unexplained([bad], NONE, TXS)).toEqual([bad]);
  });
  it("an unknown 32-byte value fails, as a private key would", () => {
    const key = "4c0883a69102937d6231471b5dbb6204fe5129617082792ae468d01a3f362318"; // the example key of the web3.js docs
    expect(unexplained([key], NONE, TXS)).toEqual([key]);
  });
  it("a real transaction of a run that is not listed fails", () => {
    for (const r of ["2026-11-20", "deploy"]) {
      const h = txHashes(show(txsPath(r)));
      expect(unexplained(h, NONE, TXS)).toEqual(h);
    }
  });
  it("only the hash field of txs.json counts, and it must look like one", () => {
    const h = `0x${"12".repeat(32)}`;
    expect(txHashes(JSON.stringify([{ hash: `0x${one}`, note: h }]))).toEqual([one]);
    expect(() => txHashes(JSON.stringify([{ hash: "0x12" }]))).toThrow(/not a transaction hash/);
  });
});
