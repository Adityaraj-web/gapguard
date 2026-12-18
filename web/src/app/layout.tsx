import type { Metadata, Viewport } from "next";
import "./globals.css";

// No client components here: "/" is static and must load no shared client code (owner review, 2026-12-18). Pages
// bring their own chrome (the redesigned ones a Masthead, the others LegacyShell through their own layout.tsx).

export const metadata: Metadata = {
  title: { default: "Gapguard", template: "%s · Gapguard" },
  description:
    "Weekend-gap risk layer for lending markets that take tokenized US stocks as collateral: an honest band, a risk mode for new borrowing, and an opening cross at reopen.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        {children}
      </body>
    </html>
  );
}
