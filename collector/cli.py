"""WFI collector CLI.

  python -m collector.cli seed       # registry + pair keşfi
  python -m collector.cli dex        # blok taraması -> 5m bar + cüzdan akışı
  python -m collector.cli cex        # Binance/MEXC 5m bar + depth
  python -m collector.cli metrics    # saatlik metrikler + odak skoru
  python -m collector.cli prune      # retention
  python -m collector.cli cycle      # dex + cex (+metrics)
  python -m collector.cli loop --minutes 345 --interval 300   # uzun koşan döngü (Actions 6h limiti)
  python -m collector.cli selftest   # DB'siz canlı doğrulama (CI)
"""
import argparse
import os
import sys
import traceback

from .config import ASSETS, CHAIN, SEL_TOKEN0, V3_FEE_TIERS, log
from .jobs import cex as cex_job
from .jobs import dex as dex_job
from .jobs import metrics as metrics_job
from .jobs import prune as prune_job
from .jobs import seed as seed_job
from .lib.db import Db
from .lib.rpc import Rpc


def cfg_pairs(rpc, head):
    """DB yokken (dry-run/CI) config'ten V2 + V3 pair listesi üretir."""
    out = []
    pid = 0
    v3_factory = CHAIN.get("pancake_v3_factory")
    for a in ASSETS["assets"]:
        q = next(x for x in ASSETS["quote_tokens"] if x["symbol"] == a["quote"])
        candidates = [("pancakeswap-v2", seed_job.resolve_pair(rpc, CHAIN["pancake_v2_factory"], a["address"], q["address"]), None)]
        if v3_factory:
            for fee in V3_FEE_TIERS:
                candidates.append(
                    ("pancakeswap-v3", seed_job.resolve_v3_pool(rpc, v3_factory, a["address"], q["address"], fee), int(fee / 100))
                )
        for dex, addr, fee_bps in candidates:
            if not addr or addr.endswith("0" * 40):
                continue
            token0 = (rpc.eth_call(addr, SEL_TOKEN0) or "").lower()
            pid += 1
            out.append(
                {
                    "pair_id": pid,
                    "dex": dex,
                    "fee_bps": fee_bps,
                    "pair_address": addr,
                    "base_is_token0": token0.endswith(a["address"][2:].lower()),
                    "quote_usd_hint": q.get("usd_hint"),
                    "base_token_id": pid,
                    "quote_token_id": 999,
                    "start_block": max(0, head - 1000),
                    "last_block": max(0, head - 1000),
                    "active": True,
                }
            )
    return out


def cmd_seed(db, args):
    seed_job.run(db)


def cmd_dex(db, args):
    rpc = Rpc()
    if db.dry_run and not args.head:
        head = rpc.head()
        real_select = db.select
        db.select = lambda table, params=None, limit=None: cfg_pairs(rpc, head) if table == "pairs" else real_select(table, params, limit)
    dex_job.run(db, rpc=rpc, blocks=args.blocks)


def cmd_cex(db, args):
    cex_job.run(db)


def cmd_metrics(db, args):
    metrics_job.run(db, hours=args.hours)


def cmd_prune(db, args):
    prune_job.run(db)


def cmd_cycle(db, args, do_metrics=True):
    rpc = Rpc()
    head = rpc.head()
    log(f"=== cycle @ block {head} ===")
    if db.dry_run:
        real_select = db.select
        db.select = lambda table, params=None, limit=None: cfg_pairs(rpc, head) if table == "pairs" else real_select(table, params, limit)
    try:
        dex_job.run(db, rpc=rpc, blocks=args.blocks)
    except Exception:
        log("[cycle] dex hata:\n" + traceback.format_exc())
    try:
        cex_job.run(db)
    except Exception:
        log("[cycle] cex hata:\n" + traceback.format_exc())
    if do_metrics:
        try:
            metrics_job.run(db, hours=args.hours)
        except Exception:
            log("[cycle] metrics hata:\n" + traceback.format_exc())
    log(f"[cycle] stats: {db.summary()}")


def cmd_loop(db, args):
    import time

    deadline = time.time() + args.minutes * 60
    n = 0
    first = True
    while time.time() < deadline:
        t0 = time.time()
        n += 1
        try:
            cmd_cycle(db, args, do_metrics=(n == 1 or n % 3 == 0))
            if first:
                try:
                    prune_job.run(db)
                except Exception:
                    log("[loop] prune hata:\n" + traceback.format_exc())
                first = False
        except Exception:
            log(f"[loop] cycle {n} hata:\n{traceback.format_exc()}")
        elapsed = time.time() - t0
        wait = max(5, args.interval - elapsed)
        log(f"[loop] cycle {n} bitti ({elapsed:.0f}s) -> {wait:.0f}s bekle")
        time.sleep(wait)
    log(f"[loop] süre doldu, {n} cycle")


def cmd_backfill(db, args):
    """Blok taramasını uzun süre sürdürür (Actions job limitine göre)."""
    import time

    rpc = Rpc()
    deadline = time.time() + args.minutes * 60
    done = 0
    target = getattr(args, "target", 0) or 0
    while time.time() < deadline and (target == 0 or done < target):
        t0 = time.time()
        try:
            res = dex_job.run(db, rpc=rpc, blocks=args.blocks)
            done += int(args.blocks or 0)
            log(f"[backfill] tur bitti {res} | toplam~{done} blok")
        except Exception:
            log("[backfill] hata:\n" + traceback.format_exc())
            time.sleep(20)
        time.sleep(max(2, 8 - (time.time() - t0)))
    log(f"[backfill] süre/hedef doldu (~{done} blok)")


def cmd_selftest(db, args):
    rpc = Rpc()
    head = rpc.head()
    log(f"[selftest] head={head} rpc={len(rpc.urls)} endpoint")
    pairs = cfg_pairs(rpc, head)
    v2 = sum(1 for p in pairs if p["dex"] == "pancakeswap-v2")
    v3 = sum(1 for p in pairs if p["dex"] == "pancakeswap-v3")
    log(f"[selftest] çözülen havuz: v2={v2} v3={v3}")
    for p in pairs[:4]:
        log(f"  - {p['dex']:15} {p['pair_address']} base_is_token0={p['base_is_token0']}")
    if pairs:
        p = pairs[0]
        logs = rpc.get_logs(p["pair_address"], [dex_job.SWAP_TOPIC], head - 2400, head)
        log(f"[selftest] son 2400 blokta {len(logs)} Swap logu")
        if logs:
            ts = rpc.block_timestamps([int(logs[-1]["blockNumber"], 16), head])
            s = dex_job.decode_swap(
                logs[-1], ts[int(logs[-1]["blockNumber"], 16)], p["base_is_token0"], 18, 18, 600.0
            )
            log(f"[selftest] decode örnek: {s}")
    prices = {}
    for sym in ["BNBUSDT", "CAKEUSDT"]:
        try:
            prices[sym] = cex_job.last_price(sym, "binance")
        except Exception as exc:
            prices[sym] = f"ERR {exc}"
    log(f"[selftest] binance(vision) fiyat: {prices}")
    try:
        log(f"[selftest] mexc CAKEUSDT: {cex_job.last_price('CAKEUSDT', 'mexc')}")
    except Exception as exc:
        log(f"[selftest] mexc ERR {exc}")
    ok = len(pairs) > 0
    log(f"[selftest] {'OK' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wfi")
    ap.add_argument("job", choices=["seed", "dex", "cex", "metrics", "prune", "cycle", "loop", "backfill", "selftest"])
    ap.add_argument("--blocks", type=int, default=None, help="dex: max blok aralığı")
    ap.add_argument("--hours", type=int, default=None, help="metrics: hesaplanacak saat")
    ap.add_argument("--minutes", type=int, default=345, help="loop: toplam süre")
    ap.add_argument("--interval", type=int, default=300, help="loop: cycle arası saniye")
    ap.add_argument("--target", type=int, default=0, help="backfill: toplam blok hedefi (0=süre)")
    ap.add_argument("--head", action="store_true", help="dry-run'da config pair fallback'ini kapat")
    args = ap.parse_args(argv)

    db = Db()
    if db.dry_run:
        log("[wfi] DRY-RUN (SUPABASE_URL / SUPABASE_SERVICE_KEY yok) -> DB'ye yazılmaz")
    fn = {
        "seed": cmd_seed, "dex": cmd_dex, "cex": cmd_cex, "metrics": cmd_metrics,
        "prune": cmd_prune, "cycle": cmd_cycle, "loop": cmd_loop,
        "backfill": cmd_backfill, "selftest": cmd_selftest,
    }[args.job]
    rc = fn(db, args)
    if args.job not in ("loop", "backfill"):
        log(f"[wfi] stats: {db.summary()}")
    return rc or 0


if __name__ == "__main__":
    sys.exit(main())
