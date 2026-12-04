"""Diag: Robinhood Chain testnet. chainId, candidate stock tokens, deployers, dev-wallet faucet transfers."""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _diag  # noqa: E402

from spike import config, http  # noqa: E402
from spike.chain import rpc as R  # noqa: E402

_diag.start("diag_rh_testnet")
url = config.env("RH_TESTNET_RPC_URL")
r = R.RPC(url, name="rh-testnet")
print("host:", config.host_of(url), "chainId:", r.chain_id())
head = r.block_number()
print("head:", head)
CANDS = {"TSLA": "0xC9f9c86933092BbbfFF3CCb4b105A4A94bf3Bd4E", "AMZN": "0x5884aD2f920c162CFBbACc88C9C51AA75eC09E02",
         "AMD": "0x71178BAc73cBeb415514eB542a8995b82669778d", "PLTR": "0x1FBE1a0e43594b3455993B5dE5Fd0A7A266298d0",
         "NFLX": "0x3b8262A63d25f0477c4DDE23F83cfe22Cb768C93"}
c = http.client()
for t, a in CANDS.items():
    code = r.code(a, head)
    line = f"{t} {a}: code {(len(code) - 2)//2} bytes"
    if len(code) > 2:
        sym = r.call_fn(a, "symbol()", ["string"], block=head)[0]
        dec = r.call_fn(a, "decimals()", ["uint8"], block=head)[0]
        ts = r.call_fn(a, "totalSupply()", ["uint256"], block=head)[0]
        line += f" symbol={sym} decimals={dec} totalSupply={ts}"
    try:
        j = c.get_json(f"{config.BLOCKSCOUT_RH}/addresses/{a}", cache=False)
        line += f" creator={j.get('creator_address_hash')} name={(j.get('token') or {}).get('name')}"
    except Exception as e:
        line += f" blockscout err {repr(e)[:100]}"
    print(line)
dev = config.env("DEV_WALLET_ADDRESS")
j = c.get_json(f"{config.BLOCKSCOUT_RH}/addresses/{dev}/token-transfers", cache=False)
items = j.get("items", [])
print(f"dev wallet token transfers (page 1): {len(items)} next={'yes' if j.get('next_page_params') else 'no'}")
print("  tokens:", Counter((i['token']['address_hash'] if 'address_hash' in i['token'] else i['token'].get('address'), i['token'].get('symbol')) for i in items))
print("  senders:", Counter(i['from']['hash'] for i in items))
print("  directions:", Counter('in' if i['to']['hash'].lower() == dev.lower() else 'out' for i in items))
