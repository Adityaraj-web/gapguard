// Keeper handler (RESUMING): built in the next commits.
import type { Closure } from "../lib/schedule";
import type { Ctx, Planned } from "./dispatch";

export function planKeeper(ctx: Ctx, _at: number, _c: Closure): Planned[] {
  ctx.log("keeper: not built yet");
  return [];
}
