import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

// Post-build checks on out/ (run after `npm run build`).
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: { include: ["test/out/**/*.test.ts"], environment: "node" },
});
