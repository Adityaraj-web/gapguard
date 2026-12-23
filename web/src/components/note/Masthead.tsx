// The masthead (docs/specs/F10-design.md): the name in serif small caps, the dateline, the pages as small-caps
// text links (the current page by weight and aria-current), and the weekend gap as the rule underneath. Plain <a>,
// not next/link: a static page should not prefetch the live pages' code (viem, wallet) after it loads. `strip`
// replaces the generic weekend: /weekend passes the real window's strip. Plain markup only, so a client view can
// render it too.
import type { ReactNode } from "react";
import { GapStrip } from "./GapStrip";
import { REPO_URL } from "@/config/links";

export const PAGES = [
  { href: "/", label: "Headline" },
  { href: "/simulator/", label: "Simulator" },
  { href: "/timeline/", label: "Timeline" },
  { href: "/weekend/", label: "Weekend" },
  { href: "/market/", label: "Market" },
  { href: "/cross/", label: "Cross" },
  { href: "/method/", label: "Method" },
] as const;

export function Masthead({ current, title = false, strip }: { current: (typeof PAGES)[number]["href"]; title?: boolean; strip?: ReactNode }) {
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
      {strip ?? <GapStrip />}
    </header>
  );
}

/** The close: the name returns, with the F09 testnet label and what the site does not do. */
export function Foot({ wide = false }: { wide?: boolean }) {
  return (
    <footer className={`column foot${wide ? " wide" : ""}`}>
      <p className="foot-name">Gapguard</p>
      <p className="foot-text">
        Testnet pages are a historical replay on testnet time; testnet values are not mainnet evidence. Open source:{" "}
        <a href={REPO_URL}>{REPO_URL.replace("https://", "")}</a>. No analytics, no cookies, no backend.
      </p>
    </footer>
  );
}
