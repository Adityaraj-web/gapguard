import type { Metadata, Viewport } from "next";
import "./globals.css";
import { fontVars } from "./fonts";

// No client components here: "/" is static and must load no shared client code (owner review, 2026-12-18). Every
// page is set as a research note (docs/specs/F10-design.md): the body carries .rn and the Source fonts; each page
// brings its own Masthead (its current link, and on /weekend the live strip) and the shared Foot.

export const metadata: Metadata = {
  title: { default: "Gapguard", template: "%s · Gapguard" },
  description:
    "Weekend-gap risk layer for lending markets that take tokenized US stocks as collateral: an honest band, a risk mode for new borrowing, and an opening cross at reopen.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className={`rn ${fontVars}`}>{children}</body>
    </html>
  );
}
