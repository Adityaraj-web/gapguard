#!/usr/bin/env bash
# Owner entry point for the Gapguard workflow (F07 plan §3.10). Builds the `cre workflow simulate` command and
# refuses unsafe broadcasts (D-019, Q2):
#   - --broadcast only for target demo (the write chain must be robinhood-testnet and its RPC must answer 46630),
#     or for shadow once config/shadow.json has a bandReceiver (F09); never for local or any other chain.
#
#   scripts/run.sh <demo|shadow|local> <cron|clear|now|at <unix>|selftest> [--broadcast]
#     cron      trigger 0 (cron "0 5 * * * *"):  at = the NEXT :05 slot (simulate fires the next scheduled time)
#     clear     trigger 1 (cron "0 52 * * * *"): at = the next :52 slot
#     now       trigger 2 (HTTP) with at = the current unix time      ← use this for broadcasts (see cre/README.md)
#     at <t>    trigger 2 (HTTP) with at = t
#     selftest  trigger 2 (HTTP) {"mode":"selftest"}: F03 vectors inside WASM, prints "selftest 85/85 28/28"
# Env: the CLI reads cre/.env (CRE_ETH_PRIVATE_KEY, RH_TESTNET_RPC_URL, BASE_RPC_URL). GG_ENV_FILE overrides the env
# file; GG_RUN_PRINT=1 prints the command instead of running it. No URL or key is ever printed.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CRE="$(dirname "$HERE")"
WF="$CRE/gapguard-workflow"
die() { echo "run.sh: $*" >&2; exit 2; }

target="${1:-}"; what="${2:-}"; shift 2 || die "usage: run.sh <demo|shadow|local> <cron|clear|now|at <unix>|selftest> [--broadcast]"
at=""
if [[ "$what" == at ]]; then at="${1:-}"; shift || true; [[ "$at" =~ ^[0-9]+$ ]] || die "at needs unix seconds"; fi
broadcast=0
for a in "$@"; do
  case "$a" in --broadcast) broadcast=1 ;; *) die "unknown argument $a" ;; esac
done

case "$target" in demo) cfg="$WF/config/demo.json" ;; shadow) cfg="$WF/config/shadow.json" ;; local) cfg="$WF/config/demo.local.json" ;;
  *) die "target must be demo, shadow or local" ;; esac
cfg="${GG_RUN_CONFIG:-$cfg}"
[[ -f "$cfg" ]] || die "missing $(basename "$cfg")"
field() { python3 -c "import json,sys; v=json.load(open(sys.argv[1])).get(sys.argv[2]); print('' if v is None else v)" "$cfg" "$1"; }

case "$what" in
  cron) args=(--trigger-index 0) ;;
  clear) args=(--trigger-index 1) ;;
  now) at="$(date -u +%s)"; args=(--trigger-index 2 --http-payload "{\"at\":$at}") ;;
  at) args=(--trigger-index 2 --http-payload "{\"at\":$at}") ;;
  selftest) args=(--trigger-index 2 --http-payload '{"mode":"selftest"}') ;;
  *) die "trigger must be cron, clear, now, at <unix> or selftest" ;;
esac

if [[ $broadcast == 1 ]]; then
  [[ "$what" != selftest ]] || die "refusing --broadcast: selftest writes nothing"
  [[ "$target" != local ]] || die "refusing --broadcast for local: deliver locally with scripts/local-fixture.sh deliver"
  [[ "$(field writeChain)" == robinhood-testnet ]] || die "refusing --broadcast: write chain $(field writeChain) is not robinhood-testnet (46630)"
  if [[ "$target" == shadow && -z "$(field bandReceiver)" ]]; then
    die "refusing --broadcast for shadow: no shadow receiver configured (F09 deploys the shadow BandRegistry)"
  fi
  env_file="${GG_ENV_FILE:-$CRE/.env}"
  [[ -f "$env_file" ]] || die "missing env file $(basename "$env_file")"
  id="$(set -a; . "$env_file"; set +a; timeout 10 cast chain-id --rpc-url "${RH_TESTNET_RPC_URL:?RH_TESTNET_RPC_URL not set}" 2>/dev/null)" ||
    die "could not read the chain id of the robinhood-testnet RPC"
  [[ "$id" == 46630 ]] || die "refusing --broadcast: robinhood-testnet RPC answers chain id $id, not 46630"
  args+=(--broadcast)
fi

cmd=(cre workflow simulate gapguard-workflow -T "$target" --non-interactive "${args[@]}")
[[ -n "${GG_ENV_FILE:-}" ]] && cmd+=(-e "$GG_ENV_FILE")
if [[ "${GG_RUN_PRINT:-}" == 1 ]]; then echo "${cmd[*]}"; exit 0; fi
cd "$CRE" && exec "${cmd[@]}"
