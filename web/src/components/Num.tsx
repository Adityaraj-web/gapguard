// One headline number: shown rounded the way REPORT.md rounds it (money()), with the exact JSON value in the element's
// value and title. data-src names the headline.json field, so the post-build test (test/out) can check every number
// on / against the file it came from.
import { money, moneyExact } from "@/lib/format";

export function Num({ src, v }: { src: string; v: number }) {
  return (
    <data value={String(v)} data-src={`headline.${src}`} title={`exact: ${moneyExact(v)}`} className="num">
      {money(v)}
    </data>
  );
}
