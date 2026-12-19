// Writes web/public/architecture.svg from src/lib/architecture.ts (the one source of the /method figure).
// `node scripts/figures.ts`; test/unit/architecture.test.ts fails if the committed file differs.
import { writeFileSync } from "node:fs";
import { architectureSvg } from "../src/lib/architecture.ts";

writeFileSync(new URL("../public/architecture.svg", import.meta.url), architectureSvg(true) + "\n");
console.log("wrote public/architecture.svg");
