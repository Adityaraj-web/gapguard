#!/usr/bin/env bash
# F10 step 1 (b): toolchain for web/. Read-only: prints versions and capabilities, installs nothing.
#   node/npm/bun versions; whether `node` runs a .ts file (type stripping, for scripts/sync.ts); the latest Next.js,
#   React, Tailwind, vitest on the npm registry; whether a Chromium exists for Lighthouse (system Chrome or
#   Playwright's) and launches headless in WSL; whether contracts/out's OpeningCross ABI carries CrossMath's errors.
# Usage: bash web/scripts/diag-toolchain.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "[versions]"
for c in node npm bun; do printf "  %-5s " "$c"; if command -v "$c" >/dev/null || [ -x "$HOME/.bun/bin/$c" ]; then
  "$(command -v "$c" || echo "$HOME/.bun/bin/$c")" --version; else echo "absent"; fi; done

echo "[node runs .ts]"
printf 'const n: number = 46630;\nconsole.log("  type stripping ok", n);\n' > "$TMP/t.ts"
node "$TMP/t.ts" 2>&1 | sed 's/^/  /' | head -3

echo "[npm registry, latest]"
for p in next react react-dom tailwindcss @tailwindcss/postcss vitest typescript viem lighthouse; do
  printf "  %-22s %s\n" "$p" "$(npm view "$p" version 2>/dev/null || echo '?')"; done
printf "  %-22s %s\n" "next engines.node" "$(npm view next engines.node 2>/dev/null || echo '?')"

echo "[chromium for Lighthouse]"
CH=""
for c in google-chrome chromium chromium-browser; do command -v "$c" >/dev/null && CH="$(command -v "$c")" && break; done
if [ -z "$CH" ]; then CH="$(ls -d "$HOME"/.cache/ms-playwright/chromium-*/chrome-linux*/chrome 2>/dev/null | sort | tail -1)"; fi
if [ -n "$CH" ]; then
  echo "  candidate: $CH"
  "$CH" --version 2>&1 | sed 's/^/  /'
  if timeout 60 "$CH" --headless=new --no-sandbox --disable-gpu --dump-dom 'data:text/html,<p id=x>ok</p>' 2>/dev/null \
      | grep -q 'id="x"'; then echo "  headless launch: OK (Lighthouse can run in WSL with CHROME_PATH)"
  else echo "  headless launch: FAILED (owner runs Lighthouse from Windows Chrome)"; fi
else
  echo "  no Chromium found (owner runs Lighthouse from Windows Chrome)"
fi

echo "[ABI errors]"
OC="$REPO/contracts/out/OpeningCross.sol/OpeningCross.json"
if [ -f "$OC" ]; then
  node -e '
    const a = require(process.argv[1]).abi;
    const e = new Set(a.filter(x => x.type === "error").map(x => x.name));
    for (const n of ["BelowFloor", "OffTick", "BudgetTooSmall", "NoBand", "BiddingClosed", "WithdrawClosed"])
      console.log("  OpeningCross ABI error " + n + ": " + (e.has(n) ? "present" : "ABSENT"));' "$OC"
else echo "  contracts/out missing: run forge build in contracts/"; fi
