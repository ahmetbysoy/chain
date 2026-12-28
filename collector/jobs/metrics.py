"""Saatlik metrikler + 'odak skoru' (araştırma önceliği; al/sat sinyali DEĞİL).

Girdi: dex_bars_5m, cex_bars_5m, wallet_flows_daily
Çıktı: metrics_hourly (UI'ın okuduğu tek tablo) + reasons (kanıt satırları)
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev

from ..config import ASSETS, log

BASELINE_HOURS = 24 * 7
COMPUTE_HOURS = 26
WALLET_NET_THRESHOLD = 1000.0  # USD


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def _hourly(rows, key_fields):
    """[{ts, ...numerics}] -> {hour_dt: {...}}"""
    out = defaultdict(lambda: defaultdict(float))
    for r in rows:
        ts = datetime.fromisoformat(r["ts"].replace("Z", "+00:00"))
        h = ts.replace(minute=0, second=0, microsecond=0)
        for f in key_fields:
            v = r.get(f)
            if v is not None:
                out[h][f] += float(v)
    return out


def _z(cur, series):
    if cur is None or len(series) < 12:
        return None
    m, sd = mean(series), pstdev(series)
    if sd == 0:
        return None
    return (cur - m) / sd


def run(db, hours=None, now=None):
    hours = hours or COMPUTE_HOURS
    now = (now or datetime.now(tz=timezone.utc)).replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=max(hours, BASELINE_HOURS) + 1)
    base_floor = now - timedelta(hours=BASELINE_HOURS)

    pairs = db.select("pairs", {"chain_id": "eq.56", "select": "pair_id,base_token_id,quote_usd_hint"})
    tokens = db.select("token_registry", {"select": "token_id,symbol"})
    tok_symbol = {int(t["token_id"]): t["symbol"] for t in tokens}
    symbol_pairs = defaultdict(list)
    for p in pairs:
        sym = tok_symbol.get(int(p["base_token_id"]))
        if sym:
            symbol_pairs[sym].append(p["pair_id"])

    written = 0
    for asset in ASSETS["assets"]:
        symbol = asset["symbol"]
        pair_ids = symbol_pairs.get(symbol) or []
        if not pair_ids:
            continue
        in_filter = f"in.({','.join(str(i) for i in pair_ids)})"

        dex_rows = db.select(
            "dex_bars_5m",
            {"pair_id": in_filter, "ts": f"gte.{_iso(start)}", "select": "*", "order": "ts.asc"},
        )
        dex_h = _hourly(dex_rows, ["gross_usd", "net_usd", "buy_usd", "sell_usd", "swaps", "unique_wallets"])

        cex_rows = db.select(
            "cex_bars_5m",
            {"symbol": f"in.({','.join(sorted(set((asset.get('cex') or {}).values())))})",
             "ts": f"gte.{_iso(start)}", "select": "*", "order": "ts.asc"},
        )
        cex_h, px_h, spread_h, depth_h = (
            defaultdict(lambda: defaultdict(float)),
            defaultdict(dict),
            defaultdict(lambda: defaultdict(float)),
            defaultdict(dict),
        )
        for r in cex_rows:
            ts = datetime.fromisoformat(r["ts"].replace("Z", "+00:00")).replace(minute=0, second=0, microsecond=0)
            cex_h[ts][r["venue"]] += float(r.get("quote_vol") or 0)
            if r.get("close_px"):
                px_h[ts][r["venue"]] = float(r["close_px"])
            if r.get("spread_bps") is not None:
                spread_h[ts][r["venue"]] = float(r["spread_bps"])
            if r.get("bid_depth_usd") is not None:
                depth_h[ts][r["venue"]] = (float(r["bid_depth_usd"]), float(r.get("ask_depth_usd") or 0))

        wallet_rows = db.select(
            "wallet_flows_daily",
            {"pair_id": in_filter, "day": f"gte.{(now - timedelta(days=2)).date().isoformat()}", "select": "*"},
        )
        accum = sum(1 for w in wallet_rows if float(w["buy_usd"]) - float(w["sell_usd"]) > WALLET_NET_THRESHOLD)
        distrib = sum(1 for w in wallet_rows if float(w["buy_usd"]) - float(w["sell_usd"]) < -WALLET_NET_THRESHOLD)

        # --- baseline serileri (son 7 gün, cari saat hariç) ---
        base_hours = [h for h in dex_h if base_floor <= h < now]
        cex_base = [sum(cex_h[h].values()) for h in base_hours if h in cex_h]

        for i in range(hours):
            hour = now - timedelta(hours=i)
            d = dex_h.get(hour, {})
            c = cex_h.get(hour, {})
            if not d and not c:
                continue

            gross = d.get("gross_usd", 0.0)
            net = d.get("net_usd", 0.0)
            vol_z = _z(gross, [dex_h[h].get("gross_usd", 0.0) for h in base_hours])
            net_z = _z(net, [dex_h[h].get("net_usd", 0.0) for h in base_hours])
            cex_vol = sum(c.values())
            cex_vol_z = _z(cex_vol, cex_base)

            dex_px = _last_px(dex_rows, hour)
            b_px = px_h.get(hour, {}).get("binance")
            m_px = px_h.get(hour, {}).get("mexc")
            div = round((dex_px - b_px) / b_px * 1e4, 2) if (dex_px and b_px) else None
            spreads = [v for v in spread_h.get(hour, {}).values()]
            spread = round(sum(spreads) / len(spreads), 2) if spreads else None

            bids = asks = 0.0
            for b, a in depth_h.get(hour, {}).values():
                bids += b
                asks += a
            depth_imb = (bids - asks) / (bids + asks) if (bids + asks) else 0.0

            imbalance = (accum - distrib) / max(1, accum + distrib) if (accum + distrib) else 0.0
            score = 100 * (
                0.30 * min(abs(vol_z or 0) / 3, 1)
                + 0.30 * min(abs(net_z or 0) / 3, 1)
                + 0.20 * abs(imbalance)
                + 0.10 * min(abs(div or 0) / 150, 1)
                + 0.10 * min(abs(depth_imb), 1)
            )

            bias = "neutral"
            if net > 0 and accum >= distrib:
                bias = "accumulation"
            elif net < 0 and distrib >= accum:
                bias = "distribution"

            reasons = _reasons(
                vol_z, net_z, cex_vol_z, div, depth_imb, accum, distrib, d.get("max_swap_usd", 0.0), spread
            )
            db.upsert(
                "metrics_hourly",
                [{
                    "symbol": symbol,
                    "ts": _iso(hour),
                    "dex_gross_usd": round(gross, 2),
                    "dex_net_usd": round(net, 2),
                    "dex_px": dex_px,
                    "dex_vol_z": _r(vol_z),
                    "dex_net_z": _r(net_z),
                    "accum_wallets": accum,
                    "distrib_wallets": distrib,
                    "cex_quote_vol": round(cex_vol, 2),
                    "cex_vol_z": _r(cex_vol_z),
                    "binance_px": b_px,
                    "mexc_px": m_px,
                    "cex_spread_bps": spread,
                    "divergence_bps": div,
                    "focus_score": round(score, 1),
                    "bias": bias,
                    "reasons": reasons,
                }],
                on_conflict="symbol,ts",
                label="upsert:metrics_hourly",
            )
            written += 1
        log(f"[metrics] {symbol:8} pair={len(pair_ids)} saat_yazıldı<={hours} accum={accum} distrib={distrib}")

    log(f"[metrics] bitti: {written} satır")
    return {"written": written}


def _r(v):
    return None if v is None else round(float(v), 3)


def _last_px(dex_rows, hour):
    best = None
    for r in dex_rows:
        if not r.get("close_px"):
            continue
        ts = datetime.fromisoformat(r["ts"].replace("Z", "+00:00"))
        if ts.replace(minute=0, second=0, microsecond=0) == hour:
            best = float(r["close_px"])
    return best


def _reasons(vol_z, net_z, cex_vol_z, div, depth_imb, accum, distrib, max_swap, spread):
    out = []
    if vol_z is not None and abs(vol_z) >= 2:
        out.append({"code": "dex_volume_spike", "value": _r(vol_z),
                    "text": f"DEX hacmi 7g ortalamasının {abs(vol_z):.1f}σ {'üstünde' if vol_z > 0 else 'altında'}"})
    if net_z is not None and abs(net_z) >= 2:
        out.append({"code": "dex_flow_anomaly", "value": _r(net_z),
                    "text": f"Net akış ({'alıcı' if net_z > 0 else 'satıcı'} lehine) {abs(net_z):.1f}σ"})
    if accum or distrib:
        out.append({"code": "wallet_imbalance", "value": accum - distrib,
                    "text": f"${WALLET_NET_THRESHOLD:,.0f}+ net alan {accum} cüzdan / net satan {distrib} cüzdan"})
    if cex_vol_z is not None and abs(cex_vol_z) >= 2:
        out.append({"code": "cex_volume_spike", "value": _r(cex_vol_z),
                    "text": f"CEX hacmi {abs(cex_vol_z):.1f}σ (borsa tarafı hareketli)"})
    if div is not None and abs(div) >= 75:
        out.append({"code": "dex_cex_divergence", "value": div,
                    "text": f"DEX fiyatı Binance'ten {div:+.0f} bps sapmış"})
    if abs(depth_imb) >= 0.2:
        out.append({"code": "orderbook_imbalance", "value": round(depth_imb, 3),
                    "text": f"Emir defteri {'alış' if depth_imb > 0 else 'satış'} tarafında dengesiz (%{abs(depth_imb)*100:.0f})"})
    if max_swap and max_swap >= 5000:
        out.append({"code": "large_swap", "value": round(max_swap, 2), "text": f"Tek işlemde ${max_swap:,.0f}"})
    if spread is None:
        out.append({"code": "orderbook_empty", "value": 0,
                    "text": "CEX emir defteri boş / işlem durmuş olabilir (depth yok)"})
    if spread is not None and spread >= 20:
        out.append({"code": "wide_spread", "value": spread, "text": f"CEX spread geniş: {spread:.0f} bps (likidite ince)"})
    return out
