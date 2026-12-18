// The masthead (docs/specs/F10-design.md): the name in serif small caps, the dateline, the pages as small-caps
// text links (the current page by weight and aria-current), and the weekend gap as the rule underneath. Plain <a>,
// not next/link: a static page should not prefetch the live pages' code (viem, wallet) after it loads.
import { GapStrip } from "./GapStrip";

export const PAGES = [
  { href: "/", label: "Headline" },
  { href: "/weekend/", label: "Weekend" },
  { href: "/market/", label: "Market" },
  { href: "/cross/", label: "Cross" },
  { href: "/method/", label: "Method" },
] as const;

export function Masthead({ current, title = false }: { current: (typeof PAGES)[number]["href"]; title?: boolean }) {
  // On "/" the name is the page's h1; elsewhere the page's own heading is.
  const Name = title ? "h1" : "p";
  return (
    <header className="mast frame">
      <div className="mast-row">
        <Name className="mast-name">
          <a href="/" className="plain">
            Gapguard
          </a>
        </Name>
        <p className="mast-date">Weekend-gap research · Robinhood Chain testnet</p>
        <nav aria-label="Pages" className="mast-nav">
          {PAGES.map((p) => (
            <a key={p.href} href={p.href} className="plain" aria-current={p.href === current ? "page" : undefined}>
              {p.label}
            </a>
          ))}
        </nav>
      </div>
      <GapStrip />
    </header>
  );
}
