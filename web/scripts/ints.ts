// Reads JSON whose integers may exceed 2^53 (the demo's run files hold token amounts as bare integers). JSON.parse
// would round them, so every bare integer becomes a string of its own digits before parsing; strings, decimals and
// exponents are left alone (docs/specs/F10b-plan.md §1).
const TOKEN = /"(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;
const INT = /^-?\d+$/;

/** Every bare integer token of a JSON text, in order. */
export const intTokens = (text: string): string[] => [...text.matchAll(TOKEN)].map((m) => m[0]).filter((t) => INT.test(t));

/** JSON.parse with every bare integer as a string of its exact digits. */
export const parseExact = (text: string): any => JSON.parse(text.replace(TOKEN, (t) => (INT.test(t) ? `"${t}"` : t)));

/** An amount or price from parseExact, as a bigint. */
export function big(s: unknown): bigint {
  if (typeof s !== "string" || !INT.test(s)) throw new Error(`not an integer: ${JSON.stringify(s)}`);
  return BigInt(s);
}

/** A tick, mode, block, time or status from parseExact, as a number. */
export function small(s: unknown): number {
  const n = Number(big(s));
  if (!Number.isSafeInteger(n)) throw new Error(`not a safe integer: ${String(s)}`);
  return n;
}

/** A value as TypeScript source: bigints as literals with their exact digits, the rest as JSON. */
export function literal(v: unknown, pad = ""): string {
  if (typeof v === "bigint") return `${v}n`;
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  const inner = pad + " ";
  if (Array.isArray(v)) return v.length ? `[\n${v.map((x) => inner + literal(x, inner)).join(",\n")}\n${pad}]` : "[]";
  const e = Object.entries(v).filter(([, x]) => x !== undefined);
  return `{\n${e.map(([k, x]) => `${inner}${JSON.stringify(k)}: ${literal(x, inner)}`).join(",\n")}\n${pad}}`;
}
