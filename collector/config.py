"""Konfigürasyon + env. Harici paket YOK (stdlib only) -> Action'da pip install yok."""
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
ASSETS: dict = json.loads((ROOT / "config" / "assets.json").read_text(encoding="utf-8"))

CHAIN = ASSETS["chain"]
CEX = ASSETS["cex"]
SETTINGS = ASSETS["settings"]
ASSETS_BY_SYMBOL = {a["symbol"]: a for a in ASSETS["assets"]}
QUOTES_BY_SYMBOL = {q["symbol"]: q for q in ASSETS["quote_tokens"]}

CHAIN_ID = CHAIN["id"]
BAR_SECONDS = int(SETTINGS["bar_seconds"])
MAX_BLOCKS_PER_RUN = int(os.getenv("WFI_MAX_BLOCKS", SETTINGS["max_blocks_per_run"]))
MIN_WALLET_USD = float(os.getenv("WFI_MIN_WALLET_USD", SETTINGS["min_wallet_swap_usd"]))

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
DRY_RUN = os.getenv("WFI_DRY_RUN", "").lower() in {"1", "true", "yes"} or not (SUPABASE_URL and SUPABASE_KEY)

RPC_URLS = [u.strip() for u in os.getenv("WFI_RPC_URLS", "").split(",") if u.strip()] or CHAIN["rpc"]

# --- PancakeSwap V2 ---
SWAP_TOPIC = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
SEL_GET_PAIR = "0xe6a43905"      # factory.getPair(address,address)
SEL_TOKEN0 = "0x0dfe1681"        # pair.token0()

# --- PancakeSwap V3 (Uniswap V3 fork; Swap event'i 7 kelime, protokol ücretleri dahil) ---
V3_SWAP_TOPIC = "0x19b47279256b2a23a1665c810c8d55a1758940ee09377d4f8d26497a3577dc83"
SEL_GET_POOL = "0x1698ee82"      # factory.getPool(address,address,uint24)
V3_FEE_TIERS = [100, 500, 2500, 10000]

SEL_DECIMALS = "0x313ce567"


def log(msg: str) -> None:
    print(msg, flush=True)
