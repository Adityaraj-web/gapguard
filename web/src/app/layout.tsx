import type { Metadata, Viewport } from "next";
import "./globals.css";
import { LegacyChrome } from "@/components/LegacyChrome";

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
        <LegacyChrome>{children}</LegacyChrome>
      </body>
    </html>
  );
}
