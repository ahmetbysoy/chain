"""Binance (data-api.binance.vision) + MEXC public market data -> cex_bars_5m.

Neden data-api.binance.vision: api.binance.com ABD IP'lerini bloklar, GitHub runner'ları ABD'de.
"""
from datetime import datetime, timezone

from ..config import ASSETS, CEX, log
from ..lib.http import fetch_json

VENUES = {"binance": CEX["binance"]["base"], "mexc": CEX["mexc"]["base"]}
KLINE_LIMIT = 4
DEPTH_LIMIT = 20
MAX_BAR_AGE_H = 6   # delist/askıya alınmış semboller eski bar döndürür -> yazma


def last_price(symbol, venue="binance"):
    base = VENUES[venue]
    data = fetch_json(f"{base}/api/v3/ticker/price?symbol={symbol}", retries=2, timeout=15)
    return float(data["price"]) if data and data.get("price") else None


def _klines(venue, symbol):
    base = VENUES[venue]
    return fetch_json(
        f"{base}/api/v3/klines?symbol={symbol}&interval=5m&limit={KLINE_LIMIT}", retries=3, timeout=20
    ) or []


def _depth(venue, symbol):
    base = VENUES[venue]
    return fetch_json(f"{base}/api/v3/depth?symbol={symbol}&limit={DEPTH_LIMIT}", retries=3, timeout=20) or {}


def _depth_metrics(depth):
    bids = [(float(p), float(q)) for p, q in (depth.get("bids") or [])]
    asks = [(float(p), float(q)) for p, q in (depth.get("asks") or [])]
    out = {}
    if bids and asks:
        best_bid, best_ask = bids[0][0], asks[0][0]
        mid = (best_bid + best_ask) / 2
        out = {
            "best_bid": best_bid,
            "best_ask": best_ask,
            "spread_bps": round((best_ask - best_bid) / mid * 1e4, 2) if mid else None,
            "bid_depth_usd": round(sum(p * q for p, q in bids), 2),
            "ask_depth_usd": round(sum(p * q for p, q in asks), 2),
        }
    return out


def run(db, symbols=None, now_ms=None):
    """Her sembol için son TAMAMLANMIŞ 5m barlar + anlık depth yazar."""
    now_ms = now_ms or int(datetime.now(tz=timezone.utc).timestamp() * 1000)
    written, failed = 0, []

    wanted = []
    for asset in ASSETS["assets"]:
        for venue, sym in (asset.get("cex") or {}).items():
            if venue in VENUES and sym:
                wanted.append((asset["symbol"], venue, sym))
    if symbols:
        wanted = [w for w in wanted if w[0] in symbols]

    for _asset_symbol, venue, sym in wanted:
        try:
            rows, stale_skipped = [], 0
            for k in _klines(venue, sym):
                open_ms = int(k[0])
                if open_ms + 300_000 > now_ms:  # tamamlanmamış bar
                    continue
                if now_ms - open_ms > MAX_BAR_AGE_H * 3600_000:  # delist/askıya alınmış
                    stale_skipped += 1
                    continue
                rows.append(
                    {
                        "venue": venue,
                        "symbol": sym,
                        "ts": datetime.fromtimestamp(open_ms / 1000, tz=timezone.utc).isoformat(),
                        "open_px": float(k[1]),
                        "high_px": float(k[2]),
                        "low_px": float(k[3]),
                        "close_px": float(k[4]),
                        "base_vol": float(k[5]),
                        "quote_vol": float(k[7]),
                        "trades": int(k[8]) if len(k) > 8 and k[8] is not None else None,
                    }
                )
            if stale_skipped:
                log(f"[cex] {venue:7} {sym:12} {stale_skipped} bayat bar atlandı (delist/askıda?)")
            if rows:
                dm = _depth_metrics(_depth(venue, sym))
                rows[-1].update({k: v for k, v in dm.items() if v is not None})
                written += db.upsert("cex_bars_5m", rows, on_conflict="venue,symbol,ts", label="upsert:cex_bars_5m")
                log(f"[cex] {venue:7} {sym:12} bar={len(rows)} spread={rows[-1].get('spread_bps')}bps")
        except Exception as exc:  # sembol delist / geo / rate limit -> atla, koşu devam etsin
            failed.append(f"{venue}:{sym}")
            log(f"[cex] !! {venue}:{sym} atlandı ({str(exc)[:110]})")

    log(f"[cex] bitti: yazılan={written} hatalı={len(failed)} {failed[:6]}")
    return {"written": written, "failed": failed}
