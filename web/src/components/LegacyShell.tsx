// The old top bar, main frame and footer, for the pages the design pass has not reached yet (docs/specs/F10-design.md).
// A server component used by each of those pages' own layout.tsx, so the root layout carries no client code and "/"
// loads none of it. Only Nav (the active-link highlight) is a client component.
import { Nav } from "./Nav";
import { REPO_URL } from "@/config/chain";

function Mark() {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <rect x="2" y="4" width="2" height="14" fill="currentColor" />
      <rect x="18" y="4" width="2" height="14" fill="currentColor" />
      <rect x="6" y="9" width="10" height="4" fill="var(--accent)" />
    </svg>
  );
}

export function LegacyShell({ children }: { children: React.ReactNode }) {
  return (
    <>
      <header className="border-b" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
        <div className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-x-8 px-4 sm:px-8">
          <a href="/" className="plain flex items-center gap-2 py-3">
            <Mark />
            <span style={{ fontWeight: 600 }}>Gapguard</span>
          </a>
          <Nav />
          <span className="meta ml-auto hidden py-3 md:inline">Robinhood Chain testnet · 46630 · test tokens only</span>
        </div>
      </header>
      <main className="mx-auto max-w-[1280px] px-4 pb-16 pt-6 sm:px-8">{children}</main>
      <footer className="mx-auto max-w-[1280px] px-4 pb-10 sm:px-8 meta">
        Testnet pages are a historical replay on testnet time; testnet values are not mainnet evidence. Open source:{" "}
        <a href={REPO_URL}>{REPO_URL.replace("https://", "")}</a>. No analytics, no cookies, no backend.
      </footer>
    </>
  );
}
