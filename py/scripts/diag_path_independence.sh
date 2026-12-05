#!/usr/bin/env bash
# A1: path independence on a LOCAL Anvil fork of Base at block 64048622. For NVDAc on its chosen venue (P5,
# closure 2026-11-27_30): quote out(x1+x2); execute an x1 sell on the fork; quote x2; compare.
# x1 = $100k, x2 = $150k at the spike's $100 reference price. Pass if |relative difference| < 0.01 %.
# Local only: anvil runs with chain id 31337 and the script refuses any other chain. Nothing is broadcast to Base.
set -euo pipefail
cd "$(dirname "$0")"
PY=$(cd .. && pwd); REPO=$(cd "$PY/.." && pwd)
OUT="$PY/data/raw/diag/path_independence.txt"; mkdir -p "$(dirname "$OUT")"
exec > >(tee "$OUT") 2>&1
trap 'echo "failed at line $LINENO"' ERR
set -a; . "$REPO/.env"; set +a                     # BASE_RPC_URL; never printed
BLOCK=64048622; PORT=8547; L="http://127.0.0.1:$PORT"
anvil --fork-url "$BASE_RPC_URL" --fork-block-number $BLOCK --chain-id 31337 --port $PORT --silent &
APID=$!; trap 'kill $APID 2>/dev/null' EXIT
for _ in $(seq 60); do cast chain-id --rpc-url $L >/dev/null 2>&1 && break; sleep 0.5; done
CID=$(cast chain-id --rpc-url $L); [ "$CID" = 31337 ] || { echo "refusing: chain id $CID"; exit 1; }
# Fresh throwaway account per run, funded on the fork only. (Anvil's default dev account carries an EIP-7702
# delegation on Base mainnet, which the fork inherits, so it cannot be used as a plain sender.)
read -r ME KEY <<<"$(cast wallet new --json | python3 -c "import json,sys;w=json.load(sys.stdin)['data'][0];print(w['address'],w['private_key'])")"
cast rpc anvil_setBalance $ME 0xDE0B6B3A7640000 --rpc-url $L >/dev/null

read -r POOL TOK USDC MQ ORACLE <<<"$(cd "$PY" && uv run --quiet python - <<'PYEOF'
import json
from spike import depth
from gapguard import paths
from gapguard.data.dex import pool_from_json
from gapguard.data.oracle_reopen import oracle_address
v = json.loads((paths.RAW / "venues.json").read_text())["2026-11-27_2026-11-30|NVDAc"]
p = pool_from_json(v["pool"]); A = depth.addrs()
assert p["kind"] == "aero", p
print(p["pool"], A["NVDAc"], A["USDC"], A["aero_metaquoter"], oracle_address())
PYEOF
)"
q() { cast call $MQ "quoteExactInputSingleV3(address,address,uint256,uint160)(uint256,uint160,uint32)" $POOL $TOK "$1" 0 --rpc-url $L | head -1 | awk '{print $1}'; }
PX=$(cast call $ORACLE "getReservePrice(uint256)(uint256)" 5 --rpc-url $L | awk '{print $1}')
A100=$(python3 -c "print(int(100/($PX/1e8)*10**8))")
O100=$(q $A100)
read -r X1 X2 REF <<<"$(python3 -c "
ref=($O100/1e6)/($A100/1e8); print(int(100_000/ref*1e8), int(150_000/ref*1e8), repr(ref))")"
X12=$((X1 + X2))
echo "fork block $BLOCK (chain id $CID, local)  pool $POOL (aero_cl_ts10, chosen in P5)  token NVDAc $TOK"
echo "oracle $PX (1e8)  ref price \$100 quote $REF  x1 $X1  x2 $X2  (raw, 8 decimals)"
OUT12=$(q $X12); OUT1Q=$(q $X1)

forge build --root path_independence --quiet
BYTECODE=$(python3 -c "import json;print(json.load(open('$PY/data/raw/forge/out/Swapper.sol/Swapper.json'))['bytecode']['object'])")
SW=$(cast send --legacy --gas-price 1000000000 --private-key $KEY --rpc-url $L --json --create "$BYTECODE" | python3 -c "import json,sys;d=json.load(sys.stdin);d=d.get('data') or d;print(d['contractAddress']) if d.get('status')=='0x1' else sys.exit('deploy failed: '+json.dumps(d)[:600])")
echo "swap helper deployed on the fork at $SW"
cast rpc anvil_impersonateAccount $POOL --rpc-url $L >/dev/null
cast rpc anvil_setBalance $POOL 0xDE0B6B3A7640000 --rpc-url $L >/dev/null
cast send --legacy --gas-price 1000000000 $TOK "transfer(address,uint256)" $SW $X1 --from $POOL --unlocked --rpc-url $L >/dev/null
cast rpc anvil_stopImpersonatingAccount $POOL --rpc-url $L >/dev/null
B0=$(cast call $USDC "balanceOf(address)(uint256)" $ME --rpc-url $L | awk '{print $1}')
cast send --legacy --gas-price 1000000000 $SW "sell(address,address,uint256,address)" $POOL $TOK $X1 $ME --private-key $KEY --rpc-url $L >/dev/null
B1=$(cast call $USDC "balanceOf(address)(uint256)" $ME --rpc-url $L | awk '{print $1}')
OUT1=$((B1 - B0)); OUT2=$(q $X2)
python3 - "$OUT12" "$OUT1Q" "$OUT1" "$OUT2" <<'PYEOF'
import sys
o12, o1q, o1, o2 = map(int, sys.argv[1:])
s = o1 + o2; d = (s - o12) / o12
print(f"out(x1+x2) quoted            {o12/1e6:,.6f} USDC")
print(f"out(x1) quoted / executed    {o1q/1e6:,.6f} / {o1/1e6:,.6f} USDC  (diff {o1 - o1q} raw)")
print(f"out(x2 | after x1) quoted    {o2/1e6:,.6f} USDC")
print(f"out(x1) + out(x2|after x1)   {s/1e6:,.6f} USDC")
print(f"relative difference          {d:+.3e}  ({d:+.6%})   -> {'PASS' if abs(d) < 1e-4 else 'FAIL'} (threshold 0.01 %)")
sys.exit(0 if abs(d) < 1e-4 else 2)
PYEOF
