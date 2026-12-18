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
- **Gap strip.** Under the masthead, full width, one SVG serves as the rule. It runs from Friday afternoon to Monday
  04:00 ET (Fri 12:00 → Mon 04:00, 64 h), with the freeze hatched from Fri 20:00 to Sun 20:00. Ticks mark the four checkpoints of
  `py/src/gapguard/data/closures.py:22`: freeze Fri 20:00, mid Sat 20:00, late Sun 12:00, resume Sun 19:59. A unit
  test checks them against `py/schedule/closures_upcoming.json`.
  - At 1280 px the ticks are labelled; on phones only the two ends are.
  - The full description is in the SVG's `<title>` and `<desc>`.
- **Margin notes.** Each block is a two-column grid: the content, plus a 16 rem side column with the sources (results
  file + run id, or contract + block). Below 1024 px the note falls under its value, after the word "Source" in small
  caps.
- **Tables.** Ruled like a printed report: a 1.5 px ink rule above and below, thin rules between rows. No boxes and
  no stripes. Column heads are in small caps; figures are right-aligned and tabular, with units. The 375 px two-line
  rows stay.
- **Honesty labels** are sentences in full ink at body size, never grey small print. On `/`: "Labelled historical
  replay · a model: …".

## `/`, in reading order
1. **Headline.** The h1 is "Debt stuck at the reopen". Two large serif figures follow: **$0** status quo (solid
   swatch) and **$101.2k** Gapguard (hatched swatch). Beside them sits the tag "Gapguard not better on M2a" and one
   sentence: almost all of the difference is in the 7 closures (19 crosses) where the cross floor stood above the
   reopening price (O-12). Then the replay label and the plain summary.
   - Margin note: `headline.json` fields A and B, run c037b1e82e18, and the source of the closure count.
2. **The five measures** (table, M1–M5, tags only from `not_better_on` and `equal_on`).
   - Margin note: fields, run and rounding.
3. **The full statement** (the REPORT sentence, unchanged and tested).
   - Margin note: REPORT.md line 7, F08-plan, the real-weekends run.
4. **Chart.** Borrower cost per closure for the 20 costliest closures, drawn as paired bars: status quo solid,
   Gapguard hatched. The table and the counts stay.
   - Margin note: CSV path, sha and run.
5. **Where the numbers come from:** provenance in small-caps terms, with hashes in Source Code Pro.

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
