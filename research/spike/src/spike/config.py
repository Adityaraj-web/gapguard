"""Paths, environment and constants. Never prints secrets."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]          # research/spike
REPO = ROOT.parents[1]                              # gapguard
DATA = ROOT / "data"
RAW = DATA / "raw"
CACHE = RAW / "cache"
CHARTS = ROOT / "charts"
CONFIG = ROOT / "config"
SNAPSHOTS = DATA / "snapshots"
REPORT = ROOT / "REPORT.md"

load_dotenv(REPO / ".env")

TICKERS = ["AAPL", "AMZN", "GOOGL", "META", "MSFT", "NVDA", "TSLA"]
BASE_CHAIN_ID = 8453
RH_TESTNET_CHAIN_ID = 46630
MULTICALL3 = "0xcA11bde05977b3631167028862bE2a173976CA11"
LAUNCH_DATE = "2026-09-25"
DENIM_UTC = "2026-11-05T18:00:00+00:00"

KAPPA = 0.005
H_GRID = [1.00, 1.05, 1.10, 1.25]
DEPTH_SIZES_USD = [50_000, 250_000, 1_000_000]
PUBLISHED_CF = {"META": 0.65, "TSLA": 0.65, "NVDA": 0.70, "AAPL": 0.78, "MSFT": 0.79}
ILLUSTRATIVE_B = 0.05

# Alchemy CU per method (assumed; see alchemy.com/docs/reference/compute-unit-costs)
CU = {
    "eth_call": 26, "eth_getBlockByNumber": 16, "eth_blockNumber": 10, "eth_getCode": 26,
    "eth_chainId": 0, "alchemy_getAssetTransfers": 150, "eth_getLogs": 75,
    "eth_getTransactionReceipt": 20, "eth_getBalance": 20,
}
CU_STOP = 2_000_000

PUBLIC_BASE_RPCS = [
    "https://mainnet.base.org",
    "https://base-rpc.publicnode.com",
    "https://base.drpc.org",
    "https://base.llamarpc.com",
    "https://1rpc.io/base",
]
AAVE_API = "https://api.v4.aave.com/graphql"
HL_API = "https://api.hyperliquid.xyz/info"
BLOCKSCOUT_BASE = "https://base.blockscout.com/api/v2"
BLOCKSCOUT_RH = "https://explorer.testnet.chain.robinhood.com/api/v2"


def env(name: str, required: bool = True) -> str | None:
    v = os.environ.get(name) or None
    if required and not v:
        raise RuntimeError(f"missing env var {name} (see .env.example)")
    return v


def base_rpc() -> str:
    return env("BASE_RPC_URL")  # type: ignore[return-value]


def host_of(url: str) -> str:
    """Host only, safe to print (drops path, which may hold a key)."""
    return urlparse(url).hostname or "?"
