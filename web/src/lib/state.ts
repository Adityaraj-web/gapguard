// One on-chain value's display state (F10 plan §5): a value, a plain "absent" (the chain answered: there is nothing,
// e.g. "no band in this window"), or "failed" (the read itself failed). Never a placeholder that looks like data.

export type Read<T> =
  | { status: "ok"; value: T }
  | { status: "absent"; reason: string }
  | { status: "failed"; error: string };

export type CallResult<T> = { status: "success"; result: T } | { status: "failure"; error: unknown };

const msg = (e: unknown): string => {
  if (e && typeof e === "object" && "shortMessage" in e && typeof e.shortMessage === "string") return e.shortMessage;
  if (e instanceof Error) return e.message;
  return String(e);
};

/** From a viem multicall (allowFailure) entry; `absentIf` returns a reason when the answer means "nothing there". */
export function fromCall<T>(c: CallResult<T>, absentIf?: (v: T) => string | null): Read<T> {
  if (c.status === "failure") return { status: "failed", error: msg(c.error) };
  const why = absentIf?.(c.result) ?? null;
  return why ? { status: "absent", reason: why } : { status: "ok", value: c.result };
}

export const failed = (e: unknown): { status: "failed"; error: string } => ({ status: "failed", error: msg(e) });
export const errorText = msg;
