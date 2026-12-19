import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

// Unit tests: offline, no network, no Anvil (F10 plan §6).
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: { include: ["test/unit/**/*.test.ts"], environment: "node" },
});
