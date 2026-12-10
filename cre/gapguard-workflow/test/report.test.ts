// T-R1..T-R4: the TypeScript report encoder produces the exact bytes F04/F06 decode (golden fixtures made with
// `cast abi-encode`, rebuilt and delivered by contracts/test/cre/F07Fixtures.t.sol and test/BandRegistry.t.sol).
import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { decodeAbiParameters, keccak256, type Address, type Hex } from "viem";
import {
  KIND_BAND, KIND_CLEAR, KIND_ENLIST, MAX_BAND_UPDATES, MAX_ENLIST_USERS, MIN_REPORT_LENGTH,
  encodeBandReport, encodeClearReport, encodeEnlistReport, type BandUpdate,
} from "../lib/report";

const FIX = join(import.meta.dir, "..", "..", "..", "contracts", "test", "fixtures");
const fx = JSON.parse(readFileSync(join(FIX, "f07_reports.json"), "utf8"));
const hex = (f: string) => readFileSync(join(FIX, f), "utf8").trim().toLowerCase() as Hex;
const SEL = BigInt(fx.chainSelector);
const bytes = (h: Hex) => (h.length - 2) / 2;
const word = (h: Hex, i: number) => BigInt("0x" + h.slice(2 + 64 * i, 2 + 64 * (i + 1)));

const bandUpdates = (): BandUpdate[] =>
  fx.band.updates.map((u: any) => ({
    asset: u.asset as Address, closureId: BigInt(u.closureId), anchor: BigInt(u.anchor), lo: BigInt(u.lo), hi: BigInt(u.hi),
    fallbackLo: BigInt(u.fallbackLo), mode: u.mode, checkpoint: u.checkpoint, signalUsed: u.signalUsed,
  }));

describe("golden bytes", () => {
  test("T-R1 band report = band_report_example.hex (F04)", () => {
    const h = encodeBandReport(SEL, BigInt(fx.band.scheduledAt), bandUpdates());
    expect(h).toBe(hex(fx.band.file));
    expect(bytes(h)).toBe(512);
    expect(keccak256(h)).toBe("0x42d84d47708755b92eaddd6c9e68227f285b139ffbd84f9c063606e7eae46dc5");
  });
  test("T-R2 enlist report = enlist_report_example.hex (F06 CrossKeeper kind 2)", () => {
    const h = encodeEnlistReport(SEL, BigInt(fx.enlist.scheduledAt), fx.enlist.asset, fx.enlist.users);
    expect(h).toBe(hex(fx.enlist.file));
    expect(bytes(h)).toBe(352);
  });
  test("T-R3 clear report = clear_report_example.hex (F06 CrossKeeper kind 3)", () => {
    const h = encodeClearReport(SEL, BigInt(fx.clear.scheduledAt), fx.clear.asset, BigInt(fx.clear.closureId));
    expect(h).toBe(hex(fx.clear.file));
    expect(bytes(h)).toBe(224);
  });
});

describe("T-R4 layout", () => {
  test("envelope words: kind, selector, scheduledAt, 0x80, payload length; ≥ 160 bytes for every kind", () => {
    const at = 1_796_432_400n;
    const reps: [number, Hex][] = [
      [KIND_BAND, encodeBandReport(SEL, at, bandUpdates())],
      [KIND_ENLIST, encodeEnlistReport(SEL, at, fx.enlist.asset, fx.enlist.users)],
      [KIND_CLEAR, encodeClearReport(SEL, at, fx.clear.asset, 20261204n)],
    ];
    for (const [kind, h] of reps) {
      expect(bytes(h)).toBeGreaterThanOrEqual(MIN_REPORT_LENGTH);
      expect(word(h, 0)).toBe(BigInt(kind));
      expect(word(h, 1)).toBe(SEL);
      expect(word(h, 2)).toBe(at);
      expect(word(h, 3)).toBe(0x80n);
      expect(word(h, 4)).toBe(BigInt(bytes(h) - 0xa0));
    }
  });
  test("band payload: 0x20, n, then 9 static words per update", () => {
    const us = [...bandUpdates(), { ...bandUpdates()[0]!, mode: 1, checkpoint: 3, signalUsed: true }];
    const h = encodeBandReport(SEL, 1n, us);
    expect(word(h, 4)).toBe(BigInt(32 + 32 + 288 * 2));
    expect(word(h, 5)).toBe(0x20n);
    expect(word(h, 6)).toBe(2n);
    expect(word(h, 7 + 9 + 6)).toBe(1n); // mode of update 2
    expect(word(h, 7 + 9 + 7)).toBe(3n); // checkpoint
    expect(word(h, 7 + 9 + 8)).toBe(1n); // signalUsed
  });
  test("enlist payload decodes as (address, address[])", () => {
    const h = encodeEnlistReport(SEL, 1n, fx.enlist.asset, fx.enlist.users);
    const [, , , payload] = decodeAbiParameters([{ type: "uint8" }, { type: "uint64" }, { type: "uint64" }, { type: "bytes" }], h);
    const [asset, users] = decodeAbiParameters([{ type: "address" }, { type: "address[]" }], payload);
    expect(asset.toLowerCase()).toBe(fx.enlist.asset.toLowerCase());
    expect(users.map((u) => u.toLowerCase())).toEqual(fx.enlist.users.map((u: string) => u.toLowerCase()));
  });
});

describe("batch bounds (as the contracts enforce)", () => {
  test("band: 1..16 updates", () => {
    expect(() => encodeBandReport(SEL, 1n, [])).toThrow();
    const u = bandUpdates()[0]!;
    expect(() => encodeBandReport(SEL, 1n, Array(MAX_BAND_UPDATES + 1).fill(u))).toThrow();
    expect(() => encodeBandReport(SEL, 1n, Array(MAX_BAND_UPDATES).fill(u))).not.toThrow();
  });
  test("enlist: 1..32 users", () => {
    expect(() => encodeEnlistReport(SEL, 1n, fx.enlist.asset, [])).toThrow();
    expect(() => encodeEnlistReport(SEL, 1n, fx.enlist.asset, Array(MAX_ENLIST_USERS + 1).fill(fx.enlist.asset))).toThrow();
  });
  test("band field ranges: mode ≤ 1, checkpoint ≤ 3, lo < hi, nonzero prices", () => {
    const u = bandUpdates()[0]!;
    expect(() => encodeBandReport(SEL, 1n, [{ ...u, mode: 2 }])).toThrow();
    expect(() => encodeBandReport(SEL, 1n, [{ ...u, checkpoint: 255 }])).toThrow();
    expect(() => encodeBandReport(SEL, 1n, [{ ...u, lo: u.hi }])).toThrow();
    expect(() => encodeBandReport(SEL, 1n, [{ ...u, fallbackLo: 0n }])).toThrow();
  });
});
