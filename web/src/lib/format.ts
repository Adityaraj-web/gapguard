// Number and time formatting (F10 plan §5). Pure. Every value shown on the site goes through here.

const group = (digits: string) => digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");

/** True iff |x|·10^dp lies exactly halfway between two integers (checked on the double's exact binary value). */
function exactTie(x: number, dp: number): boolean {
  if (!Number.isFinite(x)) return false;
  const buf = new DataView(new ArrayBuffer(8));
  buf.setFloat64(0, Math.abs(x));
  const bits = buf.getBigUint64(0);
  const expBits = Number((bits >> 52n) & 0x7ffn);
  let mant = bits & ((1n << 52n) - 1n);
  if (expBits !== 0) mant |= 1n << 52n;
  const e = (expBits === 0 ? 1 : expBits) - 1075; // x = mant · 2^e
  // x·10^dp = mant·10^dp·2^e. Tie iff the fractional part is exactly 1/2.
  const num = mant * 10n ** BigInt(dp);
  if (e >= 0) return false; // integer
  const den = 1n << BigInt(-e);
  return (num % den) * 2n === den;
}

/** Python's f"{x:,.{dp}f}" (round half to even on the exact double value), without the sign. */
function pyFixed(a: number, dp: number): string {
  let s = a.toFixed(dp); // ties go to the larger magnitude
  if (exactTie(a, dp)) {
    const digits = s.replace(".", "");
    const last = Number(digits[digits.length - 1]);
    if (last % 2 === 1) {
      const n = BigInt(digits) - 1n;
      const t = n.toString().padStart(dp + 1, "0");
      s = dp ? `${t.slice(0, -dp)}.${t.slice(-dp)}` : t;
    }
  }
  const [w, f] = s.split(".");
  return f === undefined ? group(w) : `${group(w)}.${f}`;
}

/** Port of py/src/gapguard/replay/report.py money(): $X, $X.Xk, $X.XXM (as in REPORT.md). */
export function money(x: number | null): string {
  if (x === null) return "n/a";
  if (Number.isNaN(x)) return "—";
  const a = Math.abs(x);
  const s = x < 0 ? "-" : "";
  if (a >= 1e6) return `${s}$${pyFixed(a / 1e6, 2)}M`;
  if (a >= 1e3) return `${s}$${pyFixed(a / 1e3, 1)}k`;
  return `${s}$${pyFixed(a, 0)}`;
}

/** Exact USD with cents, for the title attribute (the exact value stays reachable). */
export const moneyExact = (x: number): string =>
  `${x < 0 ? "-" : ""}$${pyFixed(Math.abs(x), 2)} (${x})`;

// ---------------------------------------------------------------- fixed point (bigint)

/** A fixed-point bigint with `decimals` shown to `dp` places, rounded toward zero, grouped. */
export function fixed(v: bigint, decimals: number, dp: number): string {
  const neg = v < 0n;
  const a = neg ? -v : v;
  const base = 10n ** BigInt(decimals);
  const whole = a / base;
  const frac = (a % base).toString().padStart(decimals, "0").slice(0, dp);
  return `${neg ? "-" : ""}${group(whole.toString())}${dp ? "." + frac : ""}`;
}

export const usd8 = (p: bigint): string => `$${fixed(p, 8, 2)}`;
export const usd8Exact = (p: bigint): string => `$${fixed(p, 8, 8)}`;
export const gtusdc = (u: bigint, symbol = "gtUSDC"): string => `${fixed(u, 6, 6)} ${symbol}`;
export const tokenAmt = (q: bigint, ticker: string, decimals = 18): string => `${fixed(q, decimals, 4)} ${ticker}`;
export const tokenExact = (q: bigint, decimals = 18): string => fixed(q, decimals, decimals);

/** An amount cut to `dp` places with its unit; a non-zero amount that would show as zero says so (F10b H2). */
export function cut(v: bigint, decimals: number, dp: number, unit: string): string {
  const a = v < 0n ? -v : v;
  if (a > 0n && a < 10n ** BigInt(decimals - dp)) return `less than ${fixed(10n ** BigInt(decimals - dp), decimals, dp)} ${unit}`;
  return `${fixed(v, decimals, dp)} ${unit}`;
}

/** num / den (den > 0, num ≥ 0) as a percentage to two decimals, half up, in bigint; never zero for a non-zero ratio (H2). */
export function pct2(num: bigint, den: bigint): string {
  const h = (2n * num * 10_000n + den) / (2n * den);
  if (num > 0n && h === 0n) return "less than 0.01%";
  return `${fixed(h, 2, 2)}%`;
}

/** The exact decimal, no grouping: what a price or budget field holds. */
export function plain(v: bigint, decimals: number): string {
  const s = v.toString().padStart(decimals + 1, "0");
  return `${s.slice(0, -decimals)}.${s.slice(-decimals)}`;
}

// ---------------------------------------------------------------- health factors (A2)

export const WAD = 10n ** 18n;
export const HF_NO_DEBT = (1n << 256n) - 1n; // GapguardMarket returns type(uint256).max with no debt

/** 4 decimals, rounded down, never to nearest (A2). */
export function hf4(hf: bigint): string {
  if (hf === HF_NO_DEBT) return "no debt";
  return fixed(hf, 18, 4);
}

/** From the raw value, never from the formatted string (A2). */
export const isLiquidatable = (hf: bigint): boolean => hf < WAD;

// ---------------------------------------------------------------- misc

/** Basis points (integer) as a percentage to one decimal, half up on the tenth. */
export function bps1(bps: number): string {
  const tenths = Math.floor((bps + 5) / 10);
  return `${Math.floor(tenths / 10)}.${tenths % 10}%`;
}

/** num / den as a percentage to one decimal, half up on the tenth, in bigint (no float). */
export function ratio1(num: bigint, den: bigint): string {
  if (den <= 0n) return "—";
  const tenths = (2n * num * 1000n + den) / (2n * den);
  return `${tenths / 10n}.${tenths % 10n}%`;
}

export const pct1 = (x: number): string => `${(x * 100).toFixed(1)}%`;
export const shortAddr = (a: string): string => `${a.slice(0, 6)}…${a.slice(-4)}`;
export const intGroup = (n: number | bigint): string => group(n.toString());

const pad = (n: number) => String(n).padStart(2, "0");
export function utc(ts: number): string {
  const d = new Date(ts * 1000);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())} UTC`;
}

export function et(ts: number): string {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    }).formatToParts(new Date(ts * 1000)).map((x) => [x.type, x.value]),
  );
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second} ET`;
}

/** "1 h 05 min 09 s" style countdown; negative → "0 s". */
export function duration(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h) return `${h} h ${pad(m)} min ${pad(r)} s`;
  if (m) return `${m} min ${pad(r)} s`;
  return `${r} s`;
}
