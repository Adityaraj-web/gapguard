# Fonts (Adobe Source superfamily, SIL OFL 1.1)

These are self-hosted through `next/font/local` (`src/app/fonts.ts`), so pages never fetch a font from another site.
Design brief: `docs/specs/F10-design.md`. Each family's licence is next to its files (`LICENSE-*.md`, from the
`release` branch of each repo).

| file | upstream release | zip sha256 | file in the zip |
|---|---|---|---|
| SourceSerif4-Regular.woff2, -Semibold | [adobe-fonts/source-serif 4.005R](https://github.com/adobe-fonts/source-serif/releases/tag/4.005R) `source-serif-4.005_WOFF2.zip` | `af10e80dcd2296748b04cb9917db9f7ba0ae65101165fd2f0c16b9812d9abd28` | `TTF/SourceSerif4-{Regular,Semibold}.ttf.woff2` |
| SourceSans3-Regular.woff2, -Semibold | [adobe-fonts/source-sans 3.052R](https://github.com/adobe-fonts/source-sans/releases/tag/3.052R) `WOFF2-source-sans-3.052R.zip` | `d7f6724027fe5ca0bab44d6121284f1fa8f66dec5f2864aa969aed347041ac95` | `WOFF2/TTF/SourceSans3-{Regular,Semibold}.ttf.woff2` |
| SourceCodePro-Regular.woff2 | [adobe-fonts/source-code-pro 2.042R-u/1.062R-i/1.026R-vf](https://github.com/adobe-fonts/source-code-pro/releases) `WOFF2-source-code-pro-2.042R-u_1.062R-i_1.026Rvf.zip` | `2184c1f2bac48f4f7d952b0147dc0e48069fd1fb4a8c31b869b708efc978d365` | `WOFF2/TTF/SourceCodePro-Regular.ttf.woff2` |

## Subset (fontTools 4.69.1, run once; the outputs are committed)
```
python -m fontTools.subset <in>.ttf.woff2 --flavor=woff2 --no-hinting --desubroutinize --name-IDs='*' --name-legacy \
  --unicodes="U+0020-007E,U+00A0-00FF,U+0131,U+0152-0153,U+02C6,U+02DA,U+02DC,U+0394,U+03A3,U+2009-200B,U+2010-2027,U+202F,U+2030,U+2032-2033,U+2039-203A,U+2044,U+20AC,U+2122,U+2190-2194,U+2212,U+2215,U+2248,U+2260,U+2264-2265" \
  --layout-features="kern,liga,smcp,c2sc,tnum,lnum,pnum,onum,case,ccmp,locl,mark,mkmk" --output-file=<out>.woff2
```
- **Range:** Basic Latin, Latin-1 and the punctuation and symbols the site's text uses. ⌈⌉⌊⌋ are not in these
  fonts, so they fall back to the system font.
- **Features kept:** true small caps (`smcp`, `c2sc`) and the figure styles. The default figures of all three faces
  are tabular lining (checked: equal advance widths for 0–9).

| file | bytes | sha256 |
|---|---|---|
| SourceSerif4-Regular.woff2 | 26,032 | `6322d34987fee2feee4a75191573b8eb07b434fe21291089b063f29222a5e9bf` |
| SourceSerif4-Semibold.woff2 | 27,660 | `4c286e6d691afe943251cc3677bbeea4333e4da8685e1b79d263045f06073b42` |
| SourceSans3-Regular.woff2 | 18,724 | `52ed93f9f7900fc6fb2fcd161d024b3a4214c5023ae156b9f3aa75c46be42753` |
| SourceSans3-Semibold.woff2 | 18,624 | `c11b391e8d511e539786deda7dafd8ad27b4ca04e86bbf4031bb8d93c796ad36` |
| SourceCodePro-Regular.woff2 | 10,380 | `8200025edd3e1339ee146a7106a35f76eeaac535aae579e84351c1dda10c6172` |
