// The masthead (docs/specs/F10-design.md): the name in serif small caps, the dateline, the pages as small-caps
// text links (the current page by weight and aria-current), and the weekend gap as the rule underneath.
import Link from "next/link";
import { GapStrip } from "./GapStrip";

export const PAGES = [
  { href: "/", label: "Headline" },
  { href: "/weekend/", label: "Weekend" },
  { href: "/market/", label: "Market" },
  { href: "/cross/", label: "Cross" },
  { href: "/method/", label: "Method" },
] as const;

export function Masthead({ current }: { current: (typeof PAGES)[number]["href"] }) {
  return (
    <header className="mast frame">
      <div className="mast-row">
        <p className="mast-name">
          <Link href="/" className="plain">
            Gapguard
          </Link>
        </p>
        <p className="mast-date">Weekend-gap research · Robinhood Chain testnet</p>
        <nav aria-label="Pages" className="mast-nav">
          {PAGES.map((p) => (
            <Link key={p.href} href={p.href} className="plain" aria-current={p.href === current ? "page" : undefined}>
              {p.label}
            </Link>
          ))}
        </nav>
      </div>
      <GapStrip />
    </header>
  );
}
