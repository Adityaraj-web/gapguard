// Gapguard CRE workflow (F07). Scaffold: handlers are added in later commits.
import { CronCapability, handler, Runner, type Runtime, type CronPayload } from "@chainlink/cre-sdk";

export type Config = Record<string, unknown>;

const onCron = (runtime: Runtime<Config>, _p: CronPayload): string => {
  runtime.log("gapguard scaffold");
  return "scaffold";
};

export const initWorkflow = (_config: Config) => [handler(new CronCapability().trigger({ schedule: "0 5 * * * *" }), onCron)];

export async function main() {
  const runner = await Runner.newRunner<Config>();
  await runner.run(initWorkflow);
}
