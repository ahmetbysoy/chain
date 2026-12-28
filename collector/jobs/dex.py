"""PancakeSwap V2 Swap loglarını çekip 5m barlara + günlük cüzdan akışına çevirir.

İdempotency stratejisi:
  * Barlar (pair_id, ts) PK'sında REPLACE edilir -> geriye dönük OVERLAP ile yeniden hesaplamak güvenli.
  * Cüzdan akışı additive olduğu için yalnızca `fresh` (daha önce işlenmemiş) bloklar sayılır.
  * Overlap ~= 2 bar (>= 1 bucket) -> yarım kalan son bar sonraki koşuda düzelir.
"""
import time
from collections import defaultdict
from datetime import datetime, timezone

from ..config import (
    BAR_SECONDS, CHAIN_ID, MAX_BLOCKS_PER_RUN, MIN_WALLET_USD, SWAP_TOPIC, V3_SWAP_TOPIC, log,
)
from ..lib.rpc import Rpc

OVERLAP_BLOCKS = 700  # ~8.75 dk @0.75s blok; > 1 bar


def _bucket(ts: int) -> int:
    return ts - (ts % BAR_SECONDS)


def decode_swap(log_item, ts, base_is_token0, dec_base, dec_quote, quote_px):
    data = log_item["data"][2:]
    if len(data) < 256:
        return None
    w = [int(data[i : i + 64], 16) for i in range(0, 256, 64)]
    a0in, a1in, a0out, a1out = w
    if base_is_token0:
        base_in, base_out, quote_in, quote_out = a0in, a0out, a1in, a1out
    else:
        base_in, base_out, quote_in, quote_out = a1in, a1out, a0in, a0out
    d_base = 10 ** dec_base
    d_quote = 10 ** dec_quote
    base_amt = (base_out - base_in) / d_base
    quote_amt = (quote_in - quote_out) / d_quote  # >0 : havuz quote aldı (alıcı)
    usd = quote_amt * quote_px
    px = abs(quote_amt / base_amt) if base_amt else None
    return {
        "ts": ts,
        "block": int(log_item["blockNumber"], 16),
        "wallet": "0x" + log_item["topics"][2][-40:],
        "usd": usd,
        "base_amt": base_amt,
        "side": "buy" if base_amt > 0 else "sell",
        "px": px,
        "log_index": int(log_item["logIndex"], 16),
    }


def _signed_word(raw: int) -> int:
    """int256 -> python int (ikiye tümleyen)."""
    return raw - (1 << 256) if raw >= 1 << 255 else raw


def decode_swap_v3(log_item, ts, base_is_token0, dec_base, dec_quote, quote_px):
    """PancakeSwap V3: amount0, amount1, sqrtPriceX96, liquidity, tick, protocolFees0/1 (7 kelime).
    Havuzun bakiyesi azaldığında amount negatiftir -> işaretten yön çıkar."""
    data = log_item["data"][2:]
    if len(data) < 320:
        return None
    w = [int(data[i : i + 64], 16) for i in range(0, 320, 64)]
    amount0, amount1 = _signed_word(w[0]), _signed_word(w[1])
    if base_is_token0:
        base_amt = -amount0 / 10 ** dec_base
        quote_amt = amount1 / 10 ** dec_quote
    else:
        base_amt = -amount1 / 10 ** dec_base
        quote_amt = amount0 / 10 ** dec_quote
    px = abs(quote_amt / base_amt) if base_amt else None
    return {
        "ts": ts,
        "block": int(log_item["blockNumber"], 16),
        "wallet": "0x" + log_item["topics"][2][-40:],   # recipient
        "usd": quote_amt * quote_px,
        "base_amt": base_amt,
        "side": "buy" if base_amt > 0 else "sell",
        "px": px,
        "log_index": int(log_item["logIndex"], 16),
    }


def decode_any(log_item, pair, ts, dec_base, dec_quote, quote_px):
    fn = decode_swap_v3 if pair.get("dex") == "pancakeswap-v3" else decode_swap
    return fn(log_item, ts, pair["base_is_token0"], dec_base, dec_quote, quote_px)


def aggregate(swaps, from_ts, dec_base):
    bars = defaultdict(
        lambda: {"swaps": 0, "buys": 0, "sells": 0, "buy_usd": 0.0, "sell_usd": 0.0,
                 "max_swap_usd": 0.0, "wallets": set(), "close_px": None, "close_key": (-1, -1)}
    )
    for s in swaps:
        if s is None or s["ts"] < from_ts:
            continue
        b = bars[_bucket(s["ts"])]
        b["swaps"] += 1
        usd_abs = abs(s["usd"])
        if s["side"] == "buy":
            b["buys"] += 1
            b["buy_usd"] += usd_abs
        else:
            b["sells"] += 1
            b["sell_usd"] += usd_abs
        b["max_swap_usd"] = max(b["max_swap_usd"], abs(s["usd"]))
        b["wallets"].add(s["wallet"])
        key = (s["block"], s["log_index"])
        if key > b["close_key"] and s["px"]:
            b["close_key"] = key
            b["close_px"] = s["px"]
    return bars


def wallet_deltas(swaps, fresh_from, min_usd):
    """(wallet, day) -> delta. Yalnızca fresh bloklar; küçük cüzdanlar DB'ye yazılmaz."""
    out = {}
    for s in swaps:
        if s is None or s["block"] < fresh_from or abs(s["usd"]) < min_usd:
            continue
        day = datetime.fromtimestamp(s["ts"], tz=timezone.utc).date().isoformat()
        key = (s["wallet"], day)
        cur = out.setdefault(key, {"buy": 0.0, "sell": 0.0, "swaps": 0, "first": s["ts"], "last": s["ts"]})
        if s["side"] == "buy":
            cur["buy"] += s["usd"]
        else:
            cur["sell"] += abs(s["usd"])
        cur["swaps"] += 1
        cur["first"] = min(cur["first"], s["ts"])
        cur["last"] = max(cur["last"], s["ts"])
    return out


def run(db, rpc=None, blocks=None, quote_px_override=None, head_override=None):
    rpc = rpc or Rpc()
    max_blocks = blocks or MAX_BLOCKS_PER_RUN
    head = head_override or rpc.head()

    pairs = db.select(
        "pairs",
        {"chain_id": f"eq.{CHAIN_ID}", "active": "is.true", "select": "*", "order": "pair_id.asc"},
    )
    if not pairs:
        log("[dex] pairs tablosu boş -> önce `seed` job'ını çalıştır")
        return {"pairs": 0}

    # quote token USD fiyatı (WBNB -> BNBUSDT son 5m close)
    quote_px = dict(quote_px_override or {})
    for hint in {p.get("quote_usd_hint") for p in pairs if p.get("quote_usd_hint")}:
        if hint and hint not in quote_px:
            if hint == "stable":
                quote_px[hint] = 1.0
            else:
                quote_px[hint] = _last_cex_price(db, hint) or 0.0

    total_logs = total_bars = total_wallets = 0
    for p in pairs:
        pair_addr = p["pair_address"]
        last = int(p["last_block"] or p["start_block"] or head)
        fetch_from = max(int(p.get("start_block") or 0), last + 1 - OVERLAP_BLOCKS)
        to_block = min(head, last + max_blocks)
        if to_block <= last:
            log(f"[dex] pair {p['pair_id']} güncel (last={last}, head={head})")
            continue

        topic = V3_SWAP_TOPIC if p.get("dex") == "pancakeswap-v3" else SWAP_TOPIC
        logs = rpc.get_logs(pair_addr, [topic], fetch_from, to_block)
        ts_map = rpc.block_timestamps([int(l["blockNumber"], 16) for l in logs] + [fetch_from, to_block])
        if fetch_from not in ts_map or to_block not in ts_map:
            log(f"[dex] !! pair {p['pair_id']} blok timestamp alınamadı -> atlandı")
            continue

        dec_base, dec_quote = 18, 18
        tok = _token_meta(db, p["base_token_id"], p["quote_token_id"])
        dec_base = tok["base_dec"]
        dec_quote = tok["quote_dec"]
        q_px = quote_px.get(p.get("quote_usd_hint") or "", 0.0)

        swaps = [
            decode_any(l, p, ts_map.get(int(l["blockNumber"], 16), 0), dec_base, dec_quote, q_px)
            for l in logs
        ]
        fresh_from = last + 1

        bars = aggregate(swaps, ts_map[fetch_from], dec_base)
        # yalnızca TAMAMLANMIŞ barları yaz (son yarım bar sonraki koşuda düzelir)
        complete = {ts: b for ts, b in bars.items() if ts + BAR_SECONDS <= ts_map[to_block]}

        bar_rows = []
        for ts, b in sorted(complete.items()):
            bar_rows.append(
                {
                    "pair_id": p["pair_id"],
                    "ts": datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(),
                    "swaps": b["swaps"],
                    "buys": b["buys"],
                    "sells": b["sells"],
                    "buy_usd": round(b["buy_usd"], 2),
                    "sell_usd": round(b["sell_usd"], 2),
                    "gross_usd": round(b["buy_usd"] + b["sell_usd"], 2),
                    "net_usd": round(b["buy_usd"] - b["sell_usd"], 2),
                    "max_swap_usd": round(b["max_swap_usd"], 2),
                    "unique_wallets": len(b["wallets"]),
                    "close_px": b["close_px"],
                }
            )
        db.upsert("dex_bars_5m", bar_rows, on_conflict="pair_id,ts", label="upsert:dex_bars_5m")

        deltas = wallet_deltas(swaps, fresh_from, MIN_WALLET_USD)
        for (wallet, day), d in deltas.items():
            db.rpc(
                "wfi_add_wallet_flow",
                {
                    "p_pair_id": p["pair_id"],
                    "p_wallet": wallet,
                    "p_day": day,
                    "p_buy": round(d["buy"], 2),
                    "p_sell": round(d["sell"], 2),
                    "p_swaps": d["swaps"],
                    "p_first": datetime.fromtimestamp(d["first"], tz=timezone.utc).isoformat(),
                    "p_last": datetime.fromtimestamp(d["last"], tz=timezone.utc).isoformat(),
                },
            )

        db.upsert(
            "pairs",
            [{"pair_id": p["pair_id"], "last_block": to_block,
              "last_block_ts": datetime.fromtimestamp(ts_map[to_block], tz=timezone.utc).isoformat()}],
            on_conflict="pair_id",
            label="update:pairs",
        )
        db.insert_ignore(
            "ingest_ledger",
            [{"pair_id": p["pair_id"], "from_block": fresh_from, "to_block": to_block, "logs": len(logs)}],
            on_conflict="pair_id,from_block,to_block",
        )

        time.sleep(0.15)  # public RPC'ye nazik davran (rate limit)
        total_logs += len(logs)
        total_bars += len(bar_rows)
        total_wallets += len(deltas)
        log(
            f"[dex] {(p.get('dex') or 'v2')[:14]:14} {pair_addr[:10]} blok {fetch_from}->{to_block} | log={len(logs)} "
            f"bar={len(bar_rows)} cüzdan={len(deltas)}"
        )

    log(f"[dex] bitti: log={total_logs} bar={total_bars} cüzdan_delta={total_wallets}")
    return {"logs": total_logs, "bars": total_bars, "wallets": total_wallets}


def _token_meta(db, base_id, quote_id):
    rows = db.select("token_registry", {"token_id": f"in.({base_id},{quote_id})", "select": "token_id,decimals"})
    dec = {int(r["token_id"]): int(r["decimals"]) for r in rows}
    return {"base_dec": dec.get(int(base_id), 18), "quote_dec": dec.get(int(quote_id), 18)}


def _last_cex_price(db, symbol):
    rows = db.select(
        "cex_bars_5m",
        {"venue": "eq.binance", "symbol": f"eq.{symbol}", "select": "close_px", "order": "ts.desc", "limit": "1"},
    )
    if rows and rows[0].get("close_px"):
        return float(rows[0]["close_px"])
    try:
        from .cex import last_price

        return last_price(symbol)
    except Exception:
        return None
