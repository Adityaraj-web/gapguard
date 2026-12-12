#!/usr/bin/env bash
# Local dry-run fixture (F07 plan §3.8, Q11): deploys the F04–F06 contracts on an Anvil fork of Robinhood Chain
# testnet at 127.0.0.1:8545 and seeds positions, so `cre workflow simulate -T local` (no --broadcast) reads real
# contract state in each phase. Localhost only: refuses any other RPC; uses Anvil's unlocked dev accounts
# (--unlocked --from), never a private key. Reports are delivered locally by impersonating the MockForwarder.
#
#   scripts/local-fixture.sh start            # anvil --fork-url $RH_TESTNET_RPC_URL (URL never printed), chain 46630
#   scripts/local-fixture.sh deploy           # deploy + seed; writes gapguard-workflow/config/demo.local.json
#   scripts/local-fixture.sh warp <unix>      # next block at <unix>, mined
#   scripts/local-fixture.sh push <TSLA|AMZN> <price 8 dec>   # ReplayFeed round at the current block time
#   scripts/local-fixture.sh deliver <receiver> <report hex>  # receiver.onReport("", hex) from the MockForwarder
#   scripts/local-fixture.sh stop             # stops the anvil started by `start`
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CRE="$(dirname "$HERE")"
REPO="$(dirname "$CRE")"
RPC="http://127.0.0.1:8545"
OUT="$CRE/gapguard-workflow/config/demo.local.json"
PIDFILE="$CRE/.anvil.local.pid"
# MockForwarder on robinhood-testnet (`cre workflow supported-chains`, CLI v1.42.0); code present on the fork (G10)
FWD="0x0b93082D9b3C7C97fAcd250082899BAcf3af3885"
SEL="2032988798112970440" # robinhood-testnet chain selector (lib/chains.ts, SDK SUPPORTED_CHAIN_SELECTORS)
MC3="0xcA11bde05977b3631167028862bE2a173976CA11"

die() { echo "local-fixture: $*" >&2; exit 2; }

guard() {
  case "$RPC" in http://127.0.0.1:8545) ;; *) die "refusing: RPC must be http://127.0.0.1:8545" ;; esac
  local id
  id="$(cast chain-id --rpc-url "$RPC" 2>/dev/null)" || die "no node at $RPC (run: scripts/local-fixture.sh start)"
  [[ "$id" == "46630" || "$id" == "31337" ]] || die "refusing: chain id $id is not 46630 (fork) or 31337"
  [[ "$(cast code "$MC3" --rpc-url "$RPC")" != "0x" ]] || die "Multicall3 missing: not a fork of 46630?"
}

acct() { cast rpc eth_accounts --rpc-url "$RPC" | python3 -c "import json,sys; print(json.load(sys.stdin)[$1])"; }

create() { # create <path:Contract> [args...] -> address
  local what="$1"; shift
  local args=()
  if [[ $# -gt 0 ]]; then args=(--constructor-args "$@"); fi
  (cd "$REPO/contracts" && forge create --rpc-url "$RPC" --unlocked --from "$DEPLOYER" --broadcast --json "$what" "${args[@]}") |
    python3 -c "import json,sys; print(json.load(sys.stdin)['deployedTo'])"
}

send() { cast send --rpc-url "$RPC" --unlocked --from "$@" >/dev/null; }

now() { cast block latest --field timestamp --rpc-url "$RPC"; }

state() { python3 -c "import json,sys; print(json.load(open('$OUT'))['_local']$1)"; }

case "${1:-}" in
start)
  [[ -n "${RH_TESTNET_RPC_URL:-}" ]] || die "RH_TESTNET_RPC_URL is not set (export it from the repo-root .env)"
  if cast chain-id --rpc-url "$RPC" >/dev/null 2>&1; then die "a node already listens on $RPC"; fi
  nohup anvil --fork-url "$RH_TESTNET_RPC_URL" --host 127.0.0.1 --port 8545 --silent >/dev/null 2>&1 &
  echo $! >"$PIDFILE"
  for _ in $(seq 1 60); do cast chain-id --rpc-url "$RPC" >/dev/null 2>&1 && break; sleep 0.5; done
  guard
  echo "anvil fork of 46630 on $RPC (pid $(cat "$PIDFILE")), block $(cast block-number --rpc-url "$RPC")"
  ;;
stop)
  [[ -f "$PIDFILE" ]] || die "no pid file (anvil not started by this script)"
  kill "$(cat "$PIDFILE")" && rm -f "$PIDFILE" && echo "stopped"
  ;;
deploy)
  guard
  DEPLOYER="$(acct 0)"; LENDER="$(acct 4)"; FEE="$(acct 5)"; DUST="$(acct 6)"
  U1="$(acct 1)"; U2="$(acct 2)"; U3="$(acct 3)"
  (cd "$REPO/contracts" && forge build >/dev/null)
  # market parameters: Base TSLAc/AMZNc (research/spike/data/aave_reserves.csv, as test/market/utils/AaveParams.sol)
  read -r CF_T BONUS_T FEE_T CF_A BONUS_A FEE_A < <(python3 - "$REPO/research/spike/data/aave_reserves.csv" <<'EOF'
import csv, sys
from decimal import Decimal
rows = {r["symbol"]: r for r in csv.DictReader(open(sys.argv[1]))}
bps = lambda s: int(Decimal(s) * 10000)
out = []
for s in ("TSLAc", "AMZNc"):
    r = rows[s]
    out += [bps(r["collateral_factor"]), 10000 + bps(r["max_liquidation_bonus"]), bps(r["liquidation_fee"])]
print(*out)
EOF
)
  AP="$REPO/contracts/test/market/utils/AaveParams.sol"
  liq() { python3 -c "import re,sys; s=open('$AP').read(); v=re.search(r'$1 = ([0-9.e_]+);', s).group(1).replace('_',''); print(int(float(v)) if 'e' in v else int(v))"; }
  LIQ_CFG="($(liq TARGET_HF),$(liq HF_FOR_MAX_BONUS),$(liq BONUS_FACTOR))"

  T0="$(now)"
  F=$(( (T0 / 3600 + 2) * 3600 ))   # freezeStart: the top of the hour after next
  R=$(( F + 7200 ))                  # resumeAt: 2 h frozen
  X=$(( R + 3600 ))                  # crossEndsAt: 1 h resuming (as on mainnet)
  CID=90000001

  USDC="$(create src/mocks/MockUSDC.sol:MockUSDC)"
  TSLA="$(create test/mocks/MockStock.sol:MockStock TSLA 18)"
  AMZN="$(create test/mocks/MockStock.sol:MockStock AMZN 18)"
  REG="$(create src/BandRegistry.sol:BandRegistry "$FWD" "$SEL")"
  send "$DEPLOYER" "$REG" "addWindows((uint64,uint64,uint64,uint64)[])" "[($CID,$F,$R,$X)]"
  send "$DEPLOYER" "$REG" "addAsset(address)" "$TSLA"
  send "$DEPLOYER" "$REG" "addAsset(address)" "$AMZN"
  ORACLE="$(create src/GapguardOracle.sol:GapguardOracle "$REG")"
  FT="$(create src/ReplayFeed.sol:ReplayFeed TSLA)"
  FA="$(create src/ReplayFeed.sol:ReplayFeed AMZN)"
  # anchors: F03 vector TSLA anchor and Base AMZNc price (as test/market/utils/MarketFixture.sol)
  send "$DEPLOYER" "$FT" "push(int256)" 40588400000
  send "$DEPLOYER" "$FA" "push(int256)" 25590000000
  send "$DEPLOYER" "$ORACLE" "setFeed(address,address)" "$TSLA" "$FT"
  send "$DEPLOYER" "$ORACLE" "setFeed(address,address)" "$AMZN" "$FA"
  MARKET="$(create src/market/GapguardMarket.sol:GapguardMarket "$USDC" "$ORACLE" "$FEE" "$LIQ_CFG")"
  send "$DEPLOYER" "$MARKET" "listCollateral(address,uint256,uint256,uint256)" "$TSLA" "$CF_T" "$BONUS_T" "$FEE_T"
  send "$DEPLOYER" "$MARKET" "listCollateral(address,uint256,uint256,uint256)" "$AMZN" "$CF_A" "$BONUS_A" "$FEE_A"
  CROSS="$(create src/cross/OpeningCross.sol:OpeningCross "$MARKET" "$REG" "$ORACLE" "$USDC" "$DUST")"
  send "$DEPLOYER" "$MARKET" "setCrossVenue(address)" "$CROSS"
  KEEPER="$(create src/cross/CrossKeeper.sol:CrossKeeper "$FWD" "$SEL" "$CROSS")"

  # lender supplies 1M USDC; three borrowers at 95% of max debt: U1 TSLA, U2 TSLA + AMZN, U3 AMZN
  send "$DEPLOYER" "$USDC" "mint(address,uint256)" "$LENDER" 1000000000000
  send "$LENDER" "$USDC" "approve(address,uint256)" "$MARKET" 1000000000000
  send "$LENDER" "$MARKET" "supply(uint256)" 1000000000000
  position() { # position <user> <token> <amount 18 dec>
    send "$DEPLOYER" "$2" "mint(address,uint256)" "$1" "$3"
    send "$1" "$2" "approve(address,uint256)" "$MARKET" "$3"
    send "$1" "$MARKET" "depositCollateral(address,uint256)" "$2" "$3"
  }
  position "$U1" "$TSLA" 10000000000000000000
  position "$U2" "$TSLA" 5000000000000000000
  position "$U2" "$AMZN" 5000000000000000000
  position "$U3" "$AMZN" 10000000000000000000
  for u in "$U1" "$U2" "$U3"; do
    # max debt with HF >= 1 from the market's own view: borrow 95% of (collateral value x cf) via a bisection on HF
    lo=0; hi=100000000000
    for _ in $(seq 1 40); do
      mid=$(( (lo + hi) / 2 ))
      if cast call "$MARKET" "borrow(uint256)" "$mid" --from "$u" --rpc-url "$RPC" >/dev/null 2>&1; then lo=$mid; else hi=$mid; fi
    done
    send "$u" "$MARKET" "borrow(uint256)" $(( lo * 95 / 100 ))
  done

  python3 - "$OUT" <<EOF
import json, sys
F, R, X, CID = $F, $R, $X, $CID
cfg = {
 "target": "local", "writeChain": "robinhood-testnet", "readChain": "robinhood-testnet", "readBlock": "latest",
 "multicall3": "$MC3",
 "schedule": [{"id": "local", "closureId": CID, "freezeStart": F, "resumeAt": R, "crossEndsAt": X, "hlCloseAt": F - 4 * 3600,
               "checkpoints": [{"name": "freeze", "t": F}, {"name": "late", "t": F + 3600}, {"name": "resume", "t": R - 60}]}],
 "registry": "$REG", "bandReceiver": "$REG", "oracle": "$ORACLE",
 "assets": [{"ticker": "TSLA", "asset": "$TSLA", "feed": None, "pool": None, "hlCoin": None},
            {"ticker": "AMZN", "asset": "$AMZN", "feed": None, "pool": None, "hlCoin": None}],
 "gasLimit": {"band": "5000000", "enlist": "10000000", "clear": "10000000"},
 "keeper": {"market": "$MARKET", "cross": "$CROSS", "keeper": "$KEEPER", "maxBorrowers": 32, "nEnlist": 20},
 "hip3Url": "https://api.hyperliquid.xyz/info",
 "_local": {"deployer": "$DEPLOYER", "users": ["$U1", "$U2", "$U3"], "usdc": "$USDC", "feeds": {"TSLA": "$FT", "AMZN": "$FA"},
            "freezeStart": F, "resumeAt": R, "crossEndsAt": X, "closureId": CID},
}
json.dump(cfg, open(sys.argv[1], "w"), indent=1)
EOF
  echo "deployed; window $CID freeze $F resume $R crossEnds $X; config $(basename "$OUT")"
  echo "registry $REG oracle $ORACLE market $MARKET cross $CROSS keeper $KEEPER"
  ;;
warp)
  guard
  [[ "${2:-}" =~ ^[0-9]+$ ]] || die "usage: warp <unix seconds>"
  cast rpc evm_setNextBlockTimestamp "$2" --rpc-url "$RPC" >/dev/null
  cast rpc evm_mine --rpc-url "$RPC" >/dev/null
  echo "block $(cast block-number --rpc-url "$RPC") at $(now)"
  ;;
push)
  guard
  [[ "${2:-}" == TSLA || "${2:-}" == AMZN ]] && [[ "${3:-}" =~ ^[0-9]+$ ]] || die "usage: push <TSLA|AMZN> <price>"
  send "$(state "['deployer']")" "$(state "['feeds']['$2']")" "push(int256)" "$3"
  echo "$2 feed round $3 at $(now)"
  ;;
deliver)
  guard
  [[ "${2:-}" =~ ^0x[0-9a-fA-F]{40}$ ]] && [[ "${3:-}" =~ ^0x[0-9a-fA-F]+$ ]] || die "usage: deliver <receiver> <report hex>"
  cast rpc anvil_impersonateAccount "$FWD" --rpc-url "$RPC" >/dev/null
  cast rpc anvil_setBalance "$FWD" 0x56BC75E2D63100000 --rpc-url "$RPC" >/dev/null
  cast send --rpc-url "$RPC" --unlocked --from "$FWD" --gas-limit 10000000 --json "$2" "onReport(bytes,bytes)" 0x "$3" |
    python3 -c "import json,sys; r=json.load(sys.stdin); print('status', int(r['status'],16), 'gasUsed', int(r['gasUsed'],16), 'logs', len(r['logs']))"
  cast rpc anvil_stopImpersonatingAccount "$FWD" --rpc-url "$RPC" >/dev/null
  ;;
*)
  sed -n '2,13p' "$0"; exit 2 ;;
esac
