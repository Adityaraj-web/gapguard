#!/usr/bin/env bash
# Serve the static export (web/out) on 127.0.0.1:3000 only. Run `npm run build` first.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d out ] || { echo "web/out is missing: run npm run build first" >&2; exit 1; }
exec python3 -m http.server --bind 127.0.0.1 -d out "${PORT:-3000}"
