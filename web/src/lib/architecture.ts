// The architecture figure (owner answer Q6): one source for the inline /method figure and web/public/architecture.svg
// (which F11 can embed). Boxes are labelled in text; arrows carry their meaning in words where it is not obvious;
// nothing depends on colour. Inline it uses the page's note tokens (docs/specs/F10-design.md); standalone it carries
// the same palette, light and dark. Square boxes; on-chain boxes on the raised tone, off-chain ones dashed.

interface Box { id: string; x: number; y: number; title: string; sub: string; onchain: boolean }
interface Edge { d: string; label?: string; lx?: number; ly?: number }

const W = 180;
const H = 56;
export const BOXES: Box[] = [
  { id: "signals", x: 20, y: 30, title: "Weekend signals", sub: "24/7 venues and DEX pools", onchain: false },
  { id: "schedule", x: 20, y: 150, title: "Closure schedule", sub: "NYSE calendar", onchain: false },
  { id: "cre", x: 250, y: 90, title: "CRE workflow", sub: "Chainlink Runtime Env.", onchain: false },
  { id: "registry", x: 480, y: 30, title: "BandRegistry", sub: "windows and bands", onchain: true },
  { id: "keeper", x: 480, y: 150, title: "CrossKeeper", sub: "enlist and clear", onchain: true },
  { id: "oracle", x: 710, y: 30, title: "GapguardOracle", sub: "price, borrow price, risk", onchain: true },
  { id: "feed", x: 710, y: 150, title: "Stock price feed", sub: "frozen over the weekend", onchain: true },
  { id: "market", x: 480, y: 270, title: "GapguardMarket", sub: "lending, risk mode", onchain: true },
  { id: "cross", x: 710, y: 270, title: "OpeningCross", sub: "bids, one clearing price", onchain: true },
  { id: "bidders", x: 710, y: 390, title: "Bidders", sub: "limit bids from the freeze", onchain: false },
];

export const EDGES: Edge[] = [
  { d: "M200 58 L250 106" },
  { d: "M200 178 L250 134" },
  { d: "M430 106 L480 66", label: "bands", lx: 470, ly: 98 },
  { d: "M430 134 L480 168", label: "reports", lx: 452, ly: 136 },
  { d: "M660 58 L710 58" },
  { d: "M800 150 L800 86" },
  { d: "M740 86 L740 110 L685 110 L685 245 L610 245 L610 270", label: "prices, risk", lx: 640, ly: 238 },
  { d: "M660 190 L770 270", label: "enlist, clear", lx: 742, ly: 226 },
  { d: "M660 292 L710 292" },
  { d: "M710 306 L660 306" },
  { d: "M800 390 L800 326" },
];

// Portrait layout for phones (owner: readable at 375 px without sideways scroll): the same boxes, two columns.
const NARROW_POS: Record<string, [number, number]> = {
  signals: [10, 10], schedule: [220, 10], cre: [115, 100], registry: [10, 200], keeper: [220, 200],
  oracle: [10, 300], feed: [10, 400], market: [10, 500], cross: [220, 500], bidders: [220, 600],
};
export const NARROW_EDGES: Edge[] = [
  { d: "M100 66 L180 100" },
  { d: "M310 66 L230 100" },
  { d: "M170 156 L110 200", label: "bands", lx: 118, ly: 182 },
  { d: "M240 156 L300 200", label: "reports", lx: 296, ly: 182 },
  { d: "M100 256 L100 300" },
  { d: "M100 400 L100 356" },
  { d: "M190 328 L215 328 L215 470 L150 470 L150 500", label: "prices, risk", lx: 262, ly: 420 },
  { d: "M310 256 L310 500", label: "enlist, clear", lx: 358, ly: 380 },
  { d: "M190 522 L220 522" },
  { d: "M220 536 L190 536" },
  { d: "M310 600 L310 556" },
];
const LAYOUT = {
  wide: { w: 910, h: 466, pos: (b: Box): [number, number] => [b.x, b.y], edges: EDGES, legend: [20, 300] },
  narrow: { w: 410, h: 730, pos: (b: Box) => NARROW_POS[b.id], edges: NARROW_EDGES, legend: [10, 680] },
} as const;

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");

export const TITLE = "Gapguard architecture";
export const DESC =
  "Weekend signals and the closure schedule feed the CRE workflow, which writes bands to the BandRegistry and reports to " +
  "the CrossKeeper. The GapguardOracle combines the band with the stock price feed and gives the GapguardMarket its " +
  "prices and risk level. At the reopen the CrossKeeper enlists liquidatable positions into the OpeningCross, where " +
  "bidders' limit bids clear at one price; proceeds settle back to the market.";

export function architectureSvg(standalone: boolean, layout: keyof typeof LAYOUT = "wide"): string {
  const L = LAYOUT[layout];
  const id = layout === "wide" ? "gg-arch" : "gg-arch-n"; // unique ids when both layouts are on one page
  const c = standalone
    ? { text: "var(--a-text)", muted: "var(--a-muted)", line: "var(--a-line)", box: "var(--a-box)", chain: "var(--a-chain)" }
    : { text: "var(--ink)", muted: "var(--ink-2)", line: "var(--ui)", box: "var(--ground)", chain: "var(--raised)" };
  const style = standalone
    ? `<style>svg{--a-text:#1f1c17;--a-muted:#4f4940;--a-line:#857c6d;--a-box:#f5f0e6;--a-chain:#ece5d7;background:#f5f0e6}` +
      `@media (prefers-color-scheme: dark){svg{--a-text:#ece6da;--a-muted:#b4ad9f;--a-line:#767c87;--a-box:#15181d;--a-chain:#1d2128;background:#15181d}}</style>`
    : "";
  const boxes = BOXES.map((b) => ({ ...b, x: L.pos(b)[0], y: L.pos(b)[1] })).map(
    (b) =>
      `<g><rect x="${b.x}" y="${b.y}" width="${W}" height="${H}" fill="${b.onchain ? c.chain : c.box}" stroke="${c.line}" stroke-width="1"${b.onchain ? "" : ' stroke-dasharray="4 3"'}/>` +
      `<text x="${b.x + 12}" y="${b.y + 24}" font-size="15" font-weight="600" fill="${c.text}">${esc(b.title)}</text>` +
      `<text x="${b.x + 12}" y="${b.y + 43}" font-size="13" fill="${c.muted}">${esc(b.sub)}</text></g>`,
  ).join("");
  const edges = L.edges.map(
    (e) =>
      `<path d="${e.d}" fill="none" stroke="${c.line}" stroke-width="1.5" marker-end="url(#${id}-arrow)"/>` +
      (e.label ? `<text x="${e.lx}" y="${e.ly}" font-size="13" text-anchor="middle" fill="${c.muted}">${esc(e.label)}</text>` : ""),
  ).join("");
  const legend =
    `<rect x="${L.legend[0]}" y="${L.legend[1]}" width="22" height="14" fill="${c.chain}" stroke="${c.line}"/><text x="${L.legend[0] + 30}" y="${L.legend[1] + 11}" font-size="13" fill="${c.muted}">on chain (Robinhood Chain testnet in the demo)</text>` +
    `<rect x="${L.legend[0]}" y="${L.legend[1] + 26}" width="22" height="14" fill="${c.box}" stroke="${c.line}" stroke-dasharray="4 3"/><text x="${L.legend[0] + 30}" y="${L.legend[1] + 37}" font-size="13" fill="${c.muted}">off chain</text>`;
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${L.w} ${L.h}" role="img" aria-labelledby="${id}-title ${id}-desc"` +
    ` font-family="'Source Sans 3', system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif">` +
    `<title id="${id}-title">${TITLE}</title><desc id="${id}-desc">${esc(DESC)}</desc>${style}` +
    `<defs><marker id="${id}-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">` +
    `<path d="M0 0 L10 5 L0 10 z" fill="${c.line}"/></marker></defs>` +
    edges +
    boxes +
    legend +
    `</svg>`
  );
}
