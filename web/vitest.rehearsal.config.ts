import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

// Opt-in, owner-approved: the option-A rehearsal's outside bid, beside `gg demo run --dry-run` (Anvil 127.0.0.1:8545 only).
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: { include: ["test/anvil/rehearsal.rehearse.ts"], environment: "node", testTimeout: 50 * 60_000, fileParallelism: false },
});
