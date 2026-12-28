"""Registry + pair keşfi. Pair adresleri hard-code DEĞİL: factory.getPair() ile zincirden çözülür."""
from ..config import (
    ASSETS, CHAIN, CHAIN_ID, QUOTES_BY_SYMBOL, SEL_GET_PAIR, SEL_GET_POOL, SEL_TOKEN0, SWAP_TOPIC,
    V3_FEE_TIERS, V3_SWAP_TOPIC, log,
)
from ..lib.rpc import Rpc

ACTIVITY_LOOKBACK_BLOCKS = 3000   # ~37 dk @0.75s
ACTIVITY_MIN_SWAPS = 3            # altındaki havuzlar izlenmez (public RPC kotası)

ZERO = "0x0000000000000000000000000000000000000000"


def pad(addr: str) -> str:
    return addr.lower().replace("0x", "").rjust(64, "0")


def resolve_pair(rpc: Rpc, factory: str, a: str, b: str) -> str:
    res = rpc.eth_call(factory, SEL_GET_PAIR + pad(a) + pad(b))
    return "0x" + (res or "").replace("0x", "")[-40:]


def resolve_v3_pool(rpc: Rpc, factory: str, a: str, b: str, fee: int) -> str:
    res = rpc.eth_call(factory, SEL_GET_POOL + pad(a) + pad(b) + hex(fee)[2:].rjust(64, "0"))
    return "0x" + (res or "").replace("0x", "")[-40:]


def token_rows():
    rows = []
    for q in ASSETS["quote_tokens"]:
        rows.append(
            {
                "symbol": q["symbol"],
                "chain_id": CHAIN_ID,
                "contract": q["address"].lower(),
                "decimals": q["decimals"],
                "canonical_id": None,
                "bridged_from": None,
            }
        )
    for a in ASSETS["assets"]:
        rows.append(
            {
                "symbol": a["symbol"],
                "chain_id": CHAIN_ID,
                "contract": a["address"].lower(),
                "decimals": a["decimals"],
                "canonical_id": a.get("canonical_id"),
                "bridged_from": a.get("bridged_from"),
            }
        )
    return rows


def _is_active(rpc, pair_addr, topic, head):
    try:
        logs = rpc.get_logs(pair_addr, [topic], head - ACTIVITY_LOOKBACK_BLOCKS, head, chunk=1500)
        return len(logs) >= ACTIVITY_MIN_SWAPS
    except Exception as exc:
        log(f"[seed] aktivite kontrolü başarısız {pair_addr[:10]}: {str(exc)[:60]}")
        return True  # bilinmiyorsa izlemeye devam


def _emit(row, pair_addr, found, existing_by_addr, new_rows, upd_rows):
    if pair_addr.lower() in existing_by_addr:
        upd_rows.append({**row, "pair_id": existing_by_addr[pair_addr.lower()]["pair_id"]})
    else:
        new_rows.append({**row, "start_block": None, "last_block": None})


def run(db, dry_run_db=False):
    rpc = Rpc()
    factory = CHAIN["pancake_v2_factory"]
    head = rpc.head()
    log(f"[seed] head block = {head}")

    db.upsert("token_registry", token_rows(), on_conflict="chain_id,contract", label="upsert:token_registry")
    tokens = db.select("token_registry", {"chain_id": f"eq.{CHAIN_ID}", "select": "token_id,symbol,contract,decimals"})
    by_contract = {t["contract"].lower(): t for t in tokens}

    existing = db.select("pairs", {"chain_id": f"eq.{CHAIN_ID}", "select": "pair_id,pair_address,last_block"})
    existing_by_addr = {(p["pair_address"] or "").lower(): p for p in existing}

    v3_factory = CHAIN.get("pancake_v3_factory")
    new_rows, upd_rows, found = [], [], []
    for asset in ASSETS["assets"]:
        quote = QUOTES_BY_SYMBOL[asset["quote"]]
        pair_addr = resolve_pair(rpc, factory, asset["address"], quote["address"])
        if not pair_addr or pair_addr == ZERO:
            log(f"[seed] !! {asset['symbol']}/{asset['quote']} için V2 pair yok -> atlandı")
            continue
        token0 = "0x" + (rpc.eth_call(pair_addr, SEL_TOKEN0) or "").replace("0x", "")[-40:]
        base_is_token0 = token0.lower() == asset["address"].lower()
        base_tok = by_contract.get(asset["address"].lower())
        quote_tok = by_contract.get(quote["address"].lower())
        if not base_tok or not quote_tok:
            log(f"[seed] !! token_registry eksik: {asset['symbol']}")
            continue

        row = {
            "chain_id": CHAIN_ID,
            "dex": "pancakeswap-v2",
            "pair_address": pair_addr,
            "base_token_id": base_tok["token_id"],
            "quote_token_id": quote_tok["token_id"],
            "base_is_token0": base_is_token0,
            "quote_usd_hint": quote.get("usd_hint"),
            "active": True,
        }
        row["active"] = _is_active(rpc, pair_addr, SWAP_TOPIC, head)
        found.append((asset["symbol"] + (" v2" if row["active"] else " v2 (pasif)"), pair_addr))
        _emit(row, pair_addr, found, existing_by_addr, new_rows, upd_rows)

        # --- aynı tokenın V3 havuzları (her fee tier ayrı pair; metrikler sembolde toplanır) ---
        if v3_factory:
            for fee in V3_FEE_TIERS:
                v3_addr = resolve_v3_pool(rpc, v3_factory, asset["address"], quote["address"], fee)
                if not v3_addr or v3_addr == ZERO:
                    continue
                token0 = "0x" + (rpc.eth_call(v3_addr, SEL_TOKEN0) or "").replace("0x", "")[-40:]
                v3_row = {
                    **row,
                    "dex": "pancakeswap-v3",
                    "pair_address": v3_addr,
                    "base_is_token0": token0.lower() == asset["address"].lower(),
                    "fee_bps": int(fee / 100),
                    "active": _is_active(rpc, v3_addr, V3_SWAP_TOPIC, head),
                }
                found.append((f"{asset['symbol']} v3/{fee}" + ("" if v3_row["active"] else " (pasif)"), v3_addr))
                _emit(v3_row, v3_addr, found, existing_by_addr, new_rows, upd_rows)

    # mevcut pair'lerde last_block KORUNUR (checkpoint silinmesin)
    if upd_rows:
        db.upsert("pairs", upd_rows, on_conflict="pair_id", label="update:pairs")
    if new_rows:
        head_ts = rpc.block_timestamps([head]).get(head)
        for r in new_rows:  # yeni pair'ler güncel bloktan başlar
            r["start_block"] = head
            r["last_block"] = head
        db.upsert("pairs", new_rows, on_conflict="chain_id,pair_address", label="insert:pairs")

    for symbol, addr in found:
        log(f"[seed] {symbol:14} -> {addr}")
    log(f"[seed] yeni={len(new_rows)} güncel={len(upd_rows)} bulunamayan={len(ASSETS['assets']) - len(found)}")
    return found
