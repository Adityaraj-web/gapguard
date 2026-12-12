// "YYYY-MM-DDTHH:MM:SSZ" (or +00:00) → unix seconds, without Date (the workflow source uses no clock or Date; T-L1).
// days_from_civil: H. Hinnant, "chrono-Compatible Low-Level Date Algorithms".
export function isoToUnix(s: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(Z|\+00:00)$/.exec(s);
  if (!m) throw new Error(`not a UTC ISO time: ${s}`);
  const [y0, mo, d, h, mi, se] = m.slice(1, 7).map(Number) as [number, number, number, number, number, number];
  const y = mo <= 2 ? y0 - 1 : y0;
  const era = Math.floor(y / 400);
  const yoe = y - era * 400;
  const doy = Math.floor((153 * (mo + (mo > 2 ? -3 : 9)) + 2) / 5) + d - 1;
  const doe = yoe * 365 + Math.floor(yoe / 4) - Math.floor(yoe / 100) + doy;
  const days = era * 146097 + doe - 719468;
  return days * 86400 + h * 3600 + mi * 60 + se;
}
