# Gapguard dashboard (`web/`, F10 and F10b)

A static Next.js site: no backend, no secrets, no environment variables, no analytics, no cookies.

| Page | What it shows | Data |
|---|---|---|
| `/` | The F08 headline: summary, M1–M5, the full REPORT statement, M3 per closure, provenance | `py/results/f08/headline.json` and the primary run CSV, copied at sync time (build-time, static) |
| `/simulator` | Clear a real closure's opening cross (2025-04-04 or 2020-03-13) with your own bids, beside the testnet result | committed run files, at sync time; runs in the browser, reads no chain (F10b) |
| `/timeline` | Testnet window 90000006 in eleven steps, all 86 transactions linked, with a stepper | committed run files and `tx_times.json` (F10b) |
| `/weekend` | The demo window, bands, band history, the shadow registry | Robinhood Chain testnet (46630), public RPC, read in the browser |
| `/market` | Borrowers, health factors, totals, collateral settings | same |
| `/cross` | The opening cross per asset, the book, lots, bids, and a test-bid form | same; the form writes only to 46630, through the visitor's own wallet |
| `/method` | How the parts fit, with the architecture figure (`public/architecture.svg`) | static |

`/simulator` and `/timeline` import no chain, wallet or viem code (`test/unit/boundaries.test.ts`) and are readable
without JavaScript. Before any bid of yours, the simulation equals the testnet result in every integer
(`test/unit/simulator-exact.test.ts`).

Every live testnet value is labelled with the block it was read at. Testnet pages are a historical replay on testnet time;
their values are not mainnet evidence.

## Commands

```
npm ci
npm run typecheck
npm test                 # unit tests, offline
npm run build            # next build → out/
npm run test:out         # post-build: headline numbers = headline.json, full statement = REPORT.md line 7,
                         # /simulator and /timeline without JavaScript, secret scan, 32-byte hex (allowlist
                         # test/out/hex-allowlist.json, plus the transaction hashes of three committed runs, D-028)
npm run serve            # serves out/ on http://127.0.0.1:3000
npm run sync -- --check  # after `forge build` in contracts/: generated files match their sources
node scripts/figures.ts  # rewrites public/architecture.svg from src/lib/architecture.ts
node scripts/hex-candidates.ts   # lists every 32-byte hex in out/ (for reviewing the allowlist)
```

Lighthouse on `/` (headless, with Playwright's Chromium; the profile directory is passed explicitly, because under WSL
the launcher otherwise follows the Windows `LOCALAPPDATA` and writes `C:\Users\…` folders into the working directory):

```
P=$(mktemp -d); CHROME_PATH=~/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome \
  npx lighthouse@12 http://127.0.0.1:3000/ --only-categories=performance,accessibility,best-practices,seo \
  --chrome-flags="--headless=new --no-sandbox --user-data-dir=$P" --output=json --output-path=/tmp/lh.json; rm -rf "$P"
```

`npm run serve` sends files uncompressed; Vercel compresses them, so mobile performance measured locally is lower than
on the deployed site (F10 step 5: 83–87 uncompressed, 86/93/93 behind a gzip server).

Opt-in, local only (an Anvil fork at `http://127.0.0.1:8545`; see `docs/specs/F10-plan.md` A1):

```
npm run test:anvil       # the site's bid path against cre/scripts/local-fixture.sh deploy
npm run rehearse:anvil   # the outside bid of the option-A rehearsal, beside gg demo run --dry-run
```

`src/generated/` is written by `npm run sync` from files outside `web/` (Foundry ABIs, `deployments/`, F08 results)
and committed, because the hosting build reads only `web/`. F10b's `simulator.ts` and `timeline.ts` come from
`py/demo/runs/testnet/`, the demo scenarios, `OpeningCross.sol`, `market.json` and F08's pinned run: none of them is a
file the weekly data run changes. JSON integers are read as text (`scripts/ints.ts`), so amounts above 2^53 keep every
digit.

## Deploy on Vercel (free Hobby plan)

1. Import the GitHub repository in Vercel.
2. Settings: **Root Directory** `web`, **Framework** Next.js, build command `next build` (the default), output is the
   static export in `out/`. Node 22.x (from `engines`).
3. No environment variables. Deploy.

Keep it at zero cost:

- The Hobby plan is for non-commercial use.
- Do not enable Web Analytics, Speed Insights, Observability Plus or any paid add-on.
- Going over the Hobby limits pauses the site; it does not bill. Preview deployments are free.
