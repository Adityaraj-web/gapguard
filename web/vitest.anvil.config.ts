import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

// Opt-in: needs the F09 local fixture (Anvil at 127.0.0.1:8545); refuses any other RPC.
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: { include: ["test/anvil/**/*.test.ts"], environment: "node", testTimeout: 120_000, fileParallelism: false },
});
