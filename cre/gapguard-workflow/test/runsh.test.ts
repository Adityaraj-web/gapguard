// T-S4 (script half): run.sh refuses every unsafe --broadcast. Offline: unreachable RPCs, temp configs; it never
// reads cre/.env here (GG_ENV_FILE points at a temp file) and GG_RUN_PRINT=1 prints instead of running cre.
import { describe, expect, test } from "bun:test";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const RUN = join(import.meta.dir, "..", "..", "scripts", "run.sh");
const CFG = join(import.meta.dir, "..", "config");
const tmp = mkdtempSync(join(tmpdir(), "gg-run-"));
const envDead = join(tmp, "dead.env");
writeFileSync(envDead, "RH_TESTNET_RPC_URL=http://127.0.0.1:1\n");

function run(args: string[], env: Record<string, string> = {}) {
  const r = spawnSync("bash", [RUN, ...args], { env: { ...process.env, GG_RUN_PRINT: "1", GG_ENV_FILE: envDead, ...env }, encoding: "utf8" });
  return { code: r.status, out: r.stdout + r.stderr };
}
function cfgWith(base: string, over: Record<string, unknown>) {
  const p = join(tmp, `${base}-${Object.keys(over).join("-")}.json`);
  writeFileSync(p, JSON.stringify({ ...JSON.parse(readFileSync(join(CFG, `${base}.json`), "utf8")), ...over }));
  return p;
}

describe("run.sh guards", () => {
  test("shadow --broadcast refused while the receiver is unset", () => {
    const r = run(["shadow", "now", "--broadcast"], { GG_RUN_CONFIG: cfgWith("shadow", { bandReceiver: null, registry: null }) });
    expect(r.code).toBe(2);
    expect(r.out).toContain("no shadow receiver");
  });
  test("local --broadcast refused", () => {
    const r = run(["local", "now", "--broadcast"], { GG_RUN_CONFIG: join(CFG, "demo.json") });
    expect(r.code).toBe(2);
    expect(r.out).toContain("refusing --broadcast for local");
  });
  test("a write chain other than robinhood-testnet is refused (demo and shadow)", () => {
    for (const t of ["demo", "shadow"]) {
      const r = run([t, "now", "--broadcast"], { GG_RUN_CONFIG: cfgWith(t, { writeChain: "ethereum-mainnet-base-1", bandReceiver: "0x00000000000000000000000000000000000000e1" }) });
      expect(r.code).toBe(2);
      expect(r.out).toContain("is not robinhood-testnet");
    }
  });
  test("demo --broadcast refused when the RPC does not answer 46630", () => {
    const r = run(["demo", "now", "--broadcast"]);
    expect(r.code).toBe(2);
    expect(r.out).toContain("could not read the chain id");
  }, 20_000);
  test("shadow with a receiver still needs the 46630 chain id check", () => {
    const r = run(["shadow", "now", "--broadcast"], { GG_RUN_CONFIG: cfgWith("shadow", { bandReceiver: "0x00000000000000000000000000000000000000e1" }) });
    expect(r.code).toBe(2);
    expect(r.out).toContain("could not read the chain id");
  }, 20_000);
  test("selftest --broadcast refused", () => expect(run(["demo", "selftest", "--broadcast"]).code).toBe(2));
  test("dry runs print the simulate command without --broadcast", () => {
    expect(run(["shadow", "cron"]).out.trim()).toBe(`cre workflow simulate gapguard-workflow -T shadow --non-interactive --trigger-index 0 -e ${envDead}`);
    expect(run(["demo", "at", "1796432700"]).out).toContain(`--trigger-index 2 --http-payload {"at":1796432700}`);
    expect(run(["demo", "selftest"]).out).toContain(`{"mode":"selftest"}`);
    expect(run(["demo", "clear"]).out).toContain("--trigger-index 1");
  });
  test("bad arguments", () => {
    expect(run(["mainnet", "now"]).code).toBe(2);
    expect(run(["demo", "at", "soon"]).code).toBe(2);
    expect(run(["demo", "now", "--yes"]).code).toBe(2);
  });
});
