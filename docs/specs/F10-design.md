# F10 — Design brief: a markets research note

Owner decision, 2026-12-18. It is recorded in D-027 and amends spec §5: "one type family" becomes one superfamily.
Every other rule in §5 stays: AA contrast (3:1 for UI borders), `prefers-reduced-motion`, 375 px, units on every
value, and charts with a title, units and a source, never colour alone. Work order: `/` first, then stop with
screenshots; after approval, `/weekend`, `/market`, `/cross` and `/method`.

## The idea
The site should read like a research note from a markets desk, not like a dashboard. The subject's own object is the
48-hour oracle freeze, Fri 20:00 → Sun 20:00 ET. That freeze becomes the masthead's rule. Every page then sits under
the weekend it is about. The note's habits do the rest: figures set large in a serif, the source of every number in
the margin, and tables ruled like a printed report.

## Type: Adobe Source, self-hosted
| role | face | weights | where |
|---|---|---|---|
| headlines, large figures, masthead | Source Serif 4 | 400, 600 | h1–h2, headline figures, nav, masthead |
| body, tables, notes | Source Sans 3 | 400, 600 | everything else |
| addresses and hashes only | Source Code Pro | 400 | sha256, run ids, git commits, 0x… |

- **Files.** Upstream Adobe releases (OFL-1.1): Source Serif 4.005R, Source Sans 3.052R, Source Code Pro 2.042R.
  They are subset with fontTools to Basic Latin, Latin-1 and the punctuation the site uses (· – — … → − ≈ ≤ § ×
  Σ Δ, thin space). The subset keeps `smcp c2sc tnum lnum pnum onum kern liga case`, so the small caps are true small
  caps, not scaled capitals.
- **Size.** Five woff2 files, about 100 KB together, committed under `web/src/fonts/` with the licence and the subset
  command.
- **Loading.** `next/font/local`, with no runtime fetch. Serif 600, Sans 400 and Sans 600 are preloaded; the other
  two are not.
- **Figures.** The default figures of all three faces are lining and tabular, and `font-variant-numeric:
  tabular-nums lining-nums` is set on tables, figures and data.
- **Not used.** No Inter, Geist, Instrument Serif or Fraunces.

Five sizes do all the work: figures 80/48 px (desktop/phone), h1 44/32, h2 26/22, body 18/17, notes 15. Display type
has −0.02 em tracking and 1.05 leading; body has 1.55 leading and a 70ch measure.

## Colour: paper and ink, one accent for the freeze
| token | light (warm paper) | dark (deep ink) | contrast on ground |
|---|---|---|---|
| ground | `#f5f0e6` | `#15181d` | |
| raised (step in tone) | `#ece5d7` | `#1d2128` | |
| ink (all running text) | `#1f1c17` | `#ece6da` | 15.0 / 14.3 |
| ink-2 (notes, series marks) | `#4f4940` | `#b4ad9f` | 7.8 / 8.0 |
| ui (control borders, tags) | `#857c6d` | `#767c87` | 3.6 / 4.2 (≥ 3:1) |
| rule (thin table rules) | `#cdc3b1` | `#3a3f48` | decorative only |
| accent: frozen / weekend only | `#3d5a70` | `#93b3c8` | 6.4 / 8.1 |

- **The accent** is a muted steel blue, the colour of the freeze. It appears only on the hatched freeze in the gap
  strip and on frozen-state marks on the testnet pages. Links are underlined in ink.
- **Status quo vs Gapguard:** solid vs hatched, always with a label, never colour alone.
- **Not used:** gradients, glows, shadows, pill shapes, boxes around sections, zebra stripes.
- **Tags and buttons** are plain text in a square 1 px rectangle in the ui colour.

## Page furniture
- **Masthead.** "Gapguard" set in serif small caps (600) with a dateline: "Weekend-gap research · Robinhood Chain
  testnet". There is no logo and no icon. The nav is serif small-caps text links; the current page is set at 600 and
  carries `aria-current`, with no underline bar.
- **Gap strip.** Under the masthead, full width, one SVG serves as the rule. It runs from Fri 12:00 to Mon 04:00 ET
  (64 h).
  - **The freeze** is hatched from Fri 20:00 to Sun 20:00 and labelled with the oracle's own times: "equity oracles
    frozen Fri 20:00 → Sun 20:00 ET".
  - **The ticks** are F02's checkpoints (`py/src/gapguard/data/closures.py:22`). Each is labelled with its name and ET
    time exactly, under the key "checkpoints (ET)": freeze Fri 20:00, mid Sat 20:00, late Sun 12:00, resume Sun 19:59.
    The resume checkpoint is one minute before the oracle resumes, and its label says so by its time.
  - **Tested:** a unit test checks every label against each weekend closure in `py/schedule/closures_upcoming.json`,
    converted to New York time.
  - **Smaller screens:** below 1100 px only freeze and resume are labelled. On phones only the freeze line shows; the
    full text is the strip's accessible name.
- **Sources as footnotes** (owner review, 2026-12-18; this replaces the margin notes).
  - Every number carries a numbered marker linking to a "Sources" list at the bottom: 1 `headline.json` (sha256, run,
    code, manifest, positions block, real-weekends run), 2 the per-closure runs CSV (column, sha256, run), 3
    REPORT.md line 7.
  - The JSON field name and exact value sit in each number's title. Visible text above the Sources list contains no
    raw field names (tested). The full field list is in the Sources section's "Exact values".
- **Tables.** Ruled like a printed report: a 1.5 px ink rule above and below, thin rules between rows. No boxes and
  no stripes. Column heads are in small caps; figures are right-aligned and tabular, with units. The 375 px two-line
  rows stay.
- **Honesty labels** are sentences in full ink, never grey small print.
- **No client code of our own on `/`.** The root layout holds no client component. The pages not yet redesigned get
  their old chrome from their own `layout.tsx` (`LegacyShell`). Links on `/` are plain `<a>`, so the page does not
  prefetch the live pages' code (viem, wallet) after it loads.

## `/`, in reading order (owner review, 2026-12-18: readable by a recruiter in 30 seconds, spec §8 intact)
**First screen**
1. **What Gapguard is**, in one plain sentence under the masthead. The masthead name is the page's h1.
2. **Scorecard**, status quo vs Gapguard in large serif figures, one verdict word per row (`lib/scorecard.ts`). Rows:
   borrower cost (M3), lender loss (M4), unresolved after the open (M2b), stuck at the reopen (M2a, with the
   floor-blocked line and O-12), and borrowing held back per weekend (M5, labelled "cost").
   - Every measure is a loss, so lower is better. The verdict comes from the two values and must agree with
     `not_better_on` and `equal_on`.
   - "Better" only when Gapguard is strictly lower and the metric is in neither list. Any disagreement fails the
     build. Unit tests cover the real file and every contradiction case, and test:out checks the rendered words.
3. **Label line**, linking to `/method`: "Historical replay of 653 weekend and holiday closures, 2015–2026 · a model,
   not live evidence · run c037b1e82e18". The count and run come from the JSON. It says "weekend and holiday
   closures" rather than "weekends" because the 653 include holiday closures.
4. **Verified**: Aave V4 liquidation maths equal to the wei on a Base fork (F05); the replay pre-registered before
   any result (F08); the chain matched the model exactly on testnet (F09, F10). Each links to its report.

**Below the fold:** the full statement (equal to REPORT.md line 7, tested) with the real-weekends line, the M1–M5
table, the chart (status quo solid, Gapguard hatched), and the Sources.

**The two closure counts, each named with its source.** The 653 on `/` is the F08 replay's closure count,
`headline.json` `n_closures`, on manifest `1dc48c30`. The F03 fit on the same manifest also uses 653 closures for the
fallback band (`band_params.json` `fallback.n_closures`). The "651 past closures" on `/method` is stale: it came from
F03's spec wording. It is fixed in the `/method` pass, with its source named.

## Notes on the design skill (design-taste-frontend)
The owner fixed the direction, type, palette and composition, so no direction was drawn. Three of the skill's
defaults give way to the owner's brief:
- small-caps column heads and thin table rules (tables are exempt in the skill anyway);
- Source Code Pro for hashes;
- no found photographs and no motion layer: a research note carries figures, not pictures, and nothing moves.

The inspector still runs, and every result it reports is listed with the reason it stands.
