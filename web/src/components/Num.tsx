// One headline number: shown rounded the way REPORT.md rounds it (money()), with the exact JSON value in the element's
// value and, with its source field, in the title. data-src names the headline.json field, so the post-build test
// (test/out) can check every number on / against the file it came from. Footnote markers go on the heading of the
// section whose numbers share a source (owner review, 2026-12-19); `fn` adds one to a single number only when its
// source differs from its section's. Field names stay out of the visible text.
import { money, moneyExact } from "@/lib/format";

export const HEADLINE_SRC = 1;

export function Fn({ n }: { n: number }) {
  return (
    <sup className="fn">
      <a href={`#src-${n}`} aria-label={`source ${n}`} className="plain">
        {n}
      </a>
    </sup>
  );
}

export function Num({ src, v, fn = false }: { src: string; v: number; fn?: boolean }) {
  return (
    <>
      <data value={String(v)} data-src={`headline.${src}`} title={`headline.json ${src}: exact ${moneyExact(v)}`} className="num">
        {money(v)}
      </data>
      {fn && <Fn n={HEADLINE_SRC} />}
    </>
  );
}
