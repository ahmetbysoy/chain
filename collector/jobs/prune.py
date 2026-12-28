"""Supabase free plan kotasını korumak için retention + küçük bakım."""
import os

from ..config import log


def run(db, bars_days=None, wallet_days=None):
    bars_days = bars_days or int(os.getenv("WFI_BARS_DAYS", "120"))
    wallet_days = wallet_days or int(os.getenv("WFI_WALLET_DAYS", "60"))
    log(f"[prune] bars>{bars_days}g, wallet>{wallet_days}g siliniyor")
    res = db.rpc("wfi_prune", {"p_bars_days": bars_days, "p_wallet_days": wallet_days})
    log(f"[prune] {res}")
    return res
