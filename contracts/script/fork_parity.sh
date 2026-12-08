#!/usr/bin/env bash
# F05 fork runner (read-only test runner; D-019 deviation recorded in D-021).
#
# The Coinbase c-tokens on Base carry the one-byte code 0xEF (a Base-native token). Foundry only executes them on a
# CLI fork with `--network base`, never on a vm.createSelectFork fork. So each Aave liquidation case runs in its own
# forge invocation on a CLI fork at block N-1; the test sets the block env to N, replays the block's earlier txs, then
# the case (docs/specs/F05-plan.md §8, D3 redesign).
#
# Steps: 1. the plain fork command (F04's fork tests and the createSelectFork mechanics checks), unchanged;
#        2. one invocation per case in test/fixtures/aave_liquidations.json .selection (d3, then tierA).
# Gate: a full run (no arguments) exits 0 only if every step passed, F04's CoinbaseFeed fork test ran and passed, the
# number of cases whose replay test ran and passed equals the selected cases (d3 + tierA, deduplicated) minus
# .selection.tierAExcluded, the Tier A parity test passed for every tierA case minus tierAExcluded, and the Tier B
# parity test passed for every tierB case, the dust parity test and the mock leak control passed on every tierBDust
# case, and the halt detector regression passed on case 0x469c7aa5. A run where tests skip therefore fails. The PARITY lines are repeated in
# the summary. --only/--case runs are partial: they check their own
# counts and say PARTIAL.
# It never sends anything: no broadcast, no keys, no accounts, no cast send. It refuses any chain id but 8453 and exits
# non-zero if any step fails. The RPC URL is read from BASE_RPC_URL and never printed (output is redacted).
#
# Usage, from contracts/:  set -a && . ../.env && set +a && script/fork_parity.sh [--only f04|cases] [--case TXHASH]
set -euo pipefail
cd "$(dirname "$0")/.."

FIXTURE=test/fixtures/aave_liquidations.json
ONLY=""
CASE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --only) ONLY="$2"; shift 2 ;;
    --case) CASE="$2"; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
[[ -z "$ONLY" || "$ONLY" == f04 || "$ONLY" == cases ]] || { echo "--only takes f04 or cases" >&2; exit 2; }
[[ -n "${BASE_RPC_URL:-}" ]] || { echo "BASE_RPC_URL is not set (set -a && . ../.env && set +a)" >&2; exit 2; }

redact() {
  local line
  while IFS= read -r line; do printf '%s\n' "${line//"$BASE_RPC_URL"/<BASE_RPC_URL>}"; done
}

chain=$(cast chain-id --rpc-url "$BASE_RPC_URL" 2>&1 | redact) || true
if [[ "$chain" != "8453" ]]; then
  echo "REFUSED: BASE_RPC_URL reports chain id '$chain'; this runner only runs against Base (8453)" >&2
  exit 3
fi
echo "chain id 8453 (Base) confirmed"

declare -a FAILED=()
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
LAST="$TMP/last.txt"
run() { # label, then the forge arguments; output also kept in $LAST for the count checks
  local label="$1"; shift
  echo "=== $label"
  set +e
  FOUNDRY_PROFILE=fork forge test "$@" 2>&1 | redact | tee "$LAST"
  local rc=${PIPESTATUS[0]}
  set -e
  [[ $rc -eq 0 ]] || FAILED+=("$label (exit $rc)")
}

F04_RAN=0
CASES_RAN=0
PARITY_A=0
PARITY_B=0
PARITY_BD=0
MOCKCTL=0
HALT=0
PARITY_LINES="$TMP/parity.txt"
: > "$PARITY_LINES"

if [[ -z "$ONLY" || "$ONLY" == f04 ]] && [[ -z "$CASE" ]]; then
  run "fork tests on vm.createSelectFork (F04 + mechanics)" -vv
  grep -q '^\[PASS\] test_priceMatchesCoinbaseSourceAndAaveOracle()' "$LAST" && F04_RAN=1
fi

if [[ -z "$ONLY" || "$ONLY" == cases ]]; then
  if [[ -n "$CASE" ]]; then
    cases=("$CASE")
  else
    mapfile -t cases < <(jq -r '
      [.selection.tierAExcluded[].txHash] as $x
      | [.selection.d3[].txHash, .selection.tierA[].txHash] | unique | map(select(. as $h | $x | index($h) | not)) | .[]' \
      "$FIXTURE")
  fi
  echo "cases to run: ${#cases[@]} (excluded: $(jq -r '[.selection.tierAExcluded[].txHash[0:10]] | join(", ")' "$FIXTURE"))"
  for h in "${cases[@]}"; do
    file="test/fixtures/aave_cases/$h.json"
    [[ -f "$file" ]] || { FAILED+=("$h (no case file)"); continue; }
    n=$(jq -r '.block' "$file")
    export GG_CASE="$h"
    run "case $h block $n (fork at $((n - 1)))" \
      --network base --fork-url "$BASE_RPC_URL" --fork-block-number "$((n - 1))" \
      --match-test '^test_case_' -vv
    grep -q '^\[PASS\] test_case_D3abgh_replay()' "$LAST" && CASES_RAN=$((CASES_RAN + 1))
    grep -q '^\[PASS\] test_case_parity_tierA()' "$LAST" && PARITY_A=$((PARITY_A + 1))
    grep -q '^\[PASS\] test_case_parity_tierB()' "$LAST" && PARITY_B=$((PARITY_B + 1))
    grep -q '^\[PASS\] test_case_parity_tierBDust()' "$LAST" && PARITY_BD=$((PARITY_BD + 1))
    grep -q '^\[PASS\] test_case_tierB_mockLeakControl()' "$LAST" && MOCKCTL=$((MOCKCTL + 1))
    grep -q '^\[PASS\] test_case_D3_detectorHaltReadsFailed()' "$LAST" && HALT=$((HALT + 1))
    grep -E '^\s*PARITY-UNREACHABLE' "$LAST" | sed 's/^ *//' >> "$PARITY_LINES" || true
    grep -E '^\s*GASDIFF ' "$LAST" | sed 's/^ *//' | sort -u >> "$TMP/gasdiff.txt" || true
    grep -E '^\s*PARITY ' "$LAST" | sed 's/^ *//' >> "$PARITY_LINES" || true
    unset GG_CASE
  done
fi

echo "=== summary"
if [[ -z "$ONLY" && -z "$CASE" ]]; then
  [[ $F04_RAN -eq 1 ]] || FAILED+=("F04 CoinbaseFeed fork test did not run and pass")
  [[ $CASES_RAN -eq ${#cases[@]} ]] || FAILED+=("cases passed $CASES_RAN, expected ${#cases[@]}")
  want_a=$(jq -r '[.selection.tierAExcluded[].txHash] as $x | [.selection.tierA[].txHash | select(. as $h | $x | index($h) | not)] | length' "$FIXTURE")
  want_b=$(jq -r '.selection.tierB | length' "$FIXTURE")
  [[ $PARITY_A -eq $want_a ]] || FAILED+=("Tier A parity passed $PARITY_A, expected $want_a")
  [[ $PARITY_B -eq $want_b ]] || FAILED+=("Tier B parity passed $PARITY_B, expected $want_b")
  want_bd=$(jq -r '.selection.tierBDust | length' "$FIXTURE")
  [[ $PARITY_BD -eq $want_bd ]] || FAILED+=("Tier B dust parity passed $PARITY_BD, expected $want_bd")
  [[ $MOCKCTL -eq $want_bd ]] || FAILED+=("mock leak control passed $MOCKCTL, expected $want_bd")
  [[ $HALT -eq 1 ]] || FAILED+=("halt detector regression (case 0x469c7aa5) passed $HALT, expected 1")
  echo "F04 CoinbaseFeed ran: $F04_RAN; cases passed: $CASES_RAN of ${#cases[@]}; Tier A parity: $PARITY_A of $want_a; Tier B parity: $PARITY_B of $want_b; Tier B dust: $PARITY_BD of $want_bd; mock control: $MOCKCTL; halt regression: $HALT"
  echo "--- gas differences, earlier txs (diagnostic only, not a pass rule)"
  sort -u "$TMP/gasdiff.txt" 2>/dev/null || true
  echo "--- parity lines"
  cat "$PARITY_LINES"
else
  echo "PARTIAL RUN (not a gate result)"
  if [[ -z "$ONLY" && -z "$CASE" ]] || [[ "$ONLY" == f04 ]]; then
    [[ $F04_RAN -eq 1 ]] || FAILED+=("F04 CoinbaseFeed fork test did not run and pass")
  fi
  if [[ "$ONLY" == cases || -n "$CASE" ]]; then
    [[ $CASES_RAN -eq ${#cases[@]} ]] || FAILED+=("cases passed $CASES_RAN, expected ${#cases[@]}")
  fi
fi
if [[ ${#FAILED[@]} -gt 0 ]]; then
  printf 'FAILED: %s\n' "${FAILED[@]}"
  exit 1
fi
echo "all steps passed"
