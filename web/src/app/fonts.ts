// The Adobe Source superfamily, self-hosted (docs/specs/F10-design.md; files and subset in src/fonts/README.md).
// Serif for headlines, large figures and the masthead; Sans for body and tables; Code Pro only for addresses and
// hashes. Serif and Sans are preloaded; Code Pro is not (it sets a few short strings). Preloading
// Sans alone let the late serif swap shift the layout (CLS 0.34 on Lighthouse mobile, 2026-12-18). The serif's
// fallback is metric-matched to Times New Roman, the closest system face, so the swap moves as little as it can.
import localFont from "next/font/local";

export const serif = localFont({
  src: [
    { path: "../fonts/SourceSerif4-Regular.woff2", weight: "400", style: "normal" },
    { path: "../fonts/SourceSerif4-Semibold.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-serif",
  display: "swap",
  adjustFontFallback: "Times New Roman",
  fallback: ["Georgia", "Times New Roman", "serif"],
});

export const sans = localFont({
  src: [
    { path: "../fonts/SourceSans3-Regular.woff2", weight: "400", style: "normal" },
    { path: "../fonts/SourceSans3-Semibold.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-sans",
  display: "swap",
  fallback: ["system-ui", "Segoe UI", "Helvetica Neue", "Arial", "sans-serif"],
});

export const code = localFont({
  src: [{ path: "../fonts/SourceCodePro-Regular.woff2", weight: "400", style: "normal" }],
  variable: "--font-code",
  display: "swap",
  preload: false,
  fallback: ["ui-monospace", "Menlo", "Consolas", "monospace"],
});

export const fontVars = `${serif.variable} ${sans.variable} ${code.variable}`;
