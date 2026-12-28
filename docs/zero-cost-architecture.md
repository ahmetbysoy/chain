# Sıfır maliyet mimarisi — nasıl çalışıyor, nerede kırılır

Amaç: **aylık 0 ₺**, kredi kartı yok, sunucu yok. Tüm iş GitHub Actions'ta, veri Supabase free'de, UI Vercel free'de.

```
┌──────────────────────────── GitHub Actions (public repo → ücretsiz, sınırsız dakika) ─────────────────────────────┐
│                                                                                                                  │
│  collect.yml   cron 4x/gün  →  loop job (5s40dk, 5 dk'da bir tur)                                                │
│      ├── PancakeSwap V2 Pair.Swap logları  ← BSC public RPC (4 endpoint rotasyonlu, adaptif getLogs)              │
│      ├── Binance klines+depth  ← data-api.binance.vision   (⚠️ api.binance.com ABD IP'lerini bloklar)              │
│      ├── MEXC klines+depth     ← api.mexc.com                                                                     │
│      ├── metrics  → saatlik özet + odak skoru + kanıt satırları                                                   │
│      └── prune    → retention (free plan kotası)                                                                  │
│                                                                                                                  │
│  backfill.yml  manuel → aynı collector'ı 300+ dk geriye doğru çalıştırır (checkpoint'li, idempotent)              │
│  keepalive.yml günlük → Supabase uyandır + heartbeat commit (GH 60 gün kuralı)                                    │
│  ci.yml        her push → selftest (canlı RPC + CEX) + web build                                                  │
└──────────────────────────────────────┬───────────────────────────────────────────────────────────────────────────┘
                                       │ PostgREST (service_role key, sadece secret'ta)
                                       ▼
                     Supabase Postgres (free 500MB)  ── RLS: anon key SADECE SELECT ──►  Vercel static (Vite/React)
```

## Neden bu tasarım

| Karar | Neden |
|---|---|
| **Actions'ı worker gibi kullanmak** | Public repo'da standart runner dakikaları ücretsiz. Bir job **max 6 saat** koşar → `loop --minutes 335` ile 5 dk'da bir tur. Cron gecikmesi (5-20 dk) önemsiz olur. |
| **Python stdlib only** | `pip install` yok → kurulum süresi 0, bağımlılık kırılması yok. `urllib` + `json` yeterli (RPC, REST, PostgREST). |
| **data-api.binance.vision** | GitHub runner'ları ABD'de; `api.binance.com` 451 döner. vision endpoint'i public market data verir (klines, depth, ticker). **Bu projenin en kritik tek satırı.** |
| **Supabase PostgREST (HTTP)** | psycopg/connection pool yok; Actions'ta connection limiti sorunu yok. Yazma service_role, okuma anon+RLS. |
| **Vercel static + doğrudan Supabase** | Backend sunucu yok. API katmanı = PostgREST. Böylece 7/24 açık bir process'e ihtiyaç kalmıyor. |
| **Aggregate-first şema** | Ham swap/trade saklanmıyor; 5 dk bar + saatlik metrik + günlük cüzdan özeti. 500MB kotası aylarca yeter. |

## Depolama bütçesi (5 token, v1)

| Tablo | Satır/gün | ~Boyut/ay |
|---|---|---|
| `dex_bars_5m` (~10 aktif havuz × 288) | ~3.000 | ~6 MB |
| `cex_bars_5m` (10 sembol×venue × 288) | ~3.000 | ~6 MB |
| `wallet_flows_daily` ($100+ cüzdanlar) | 1.000–5.000 | ~10 MB |
| `metrics_hourly` (5 × 24) | ~120 | < 1 MB |
| **Toplam** | | **~25 MB/ay** |

`wfi_prune` 120 gün barla sınırlar → toplam ~100 MB'da sabitlenir. 500 MB kotası = rahat.
Token sayısını 50'ye çıkarırsan ~700 MB/ay olur → **retention'ı 45 güne indir** veya Supabase Pro (o zaman "sıfır maliyet" biter; burası ürünleşme eşiği).

## Nerede kırılır (dürüst limitler)

| Risk | Etki | Karşılık |
|---|---|---|
| GitHub cron gecikmesi / job iptal | birkaç dakika veri boşluğu | `loop` + self-dispatch + overlap ile geri hesaplama; `ingest_ledger` ile idempotency |
| Public RPC rate limit | o turda pair atlanır | 4 endpoint rotasyonu + `getLogs` chunk'ı otomatik küçültme |
| Actions ~6 saat limiti | uzun kesinti yok | tur sonunda `pairs.last_block` checkpoint; kaldığı yerden devam |
| Supabase 500 MB | ~ay 12-18 | `wfi_prune` + token sayısı kontrolü |
| Supabase 7 gün boşta pause | veri akışı durur | `keepalive.yml` günlük ping |
| GH 60 gün inaktivite → schedule kapanır | sessiz durma | `keepalive.yml` günlük heartbeat commit |
| ~~PancakeSwap V2 hacmi düşük~~ | ✅ çözüldü | V2 ölçüldü ve ölü çıktı → **V3 (4 fee tier) eklendi**. Pancake V3 `Swap` eventi 7 kelime (protokol ücretleri dahil), topic0 `0x19b4727…`; Uniswap'ın `0xc42079f…` topic'inden farklı. |
| Public RPC 403/429 | tur atlanır | 4 endpoint rotasyonu, `getLogs` chunk küçültme, havuzlar arası 150 ms bekleme, **pasif havuzları seed'de devre dışı bırakma** (27 havuz → ~10 aktif) |
| Sembol delist/askıda (BAKE, ALPACA…) | eski barlar metrikleri bozar | `cex_max_bar_age_hours=6` → bayat barlar yazılmaz, loglanır |
| Cüzdan etiketi yok | "CEX netflow" henüz yok | v1'de etiket yerine **DEX swap `to` adresi** (ücretsiz aktör analizi). CEX cüzdan etiketleri Faz 2. |
| Public repo zorunlu | kod açık | Public değilse 2000 dk/ay limiti bu iş yükünü kaldırmaz. Gizlilik gerekirse: sadece `collect` private runner'a taşınır → para gerekir. |

## Ücretsiz katman özeti

| Servis | Plan | Limit | Bize etkisi |
|---|---|---|---|
| GitHub Actions | public repo | sınırsız (fair use) | tüm hesaplama burada |
| Supabase | free | 500 MB DB, 5 GB trafik/ay, 7 gün boşta pause | retention ile yönetilir |
| Vercel | Hobby | 100 GB bandwidth | statik panel için fazlasıyla yeter |
| Binance/MEXC public API | keyless | weight/rate limit | 5 dk bar okuma çok hafif |
| BSC RPC (publicnode/drpc/1rpc) | keyless | günlük istek limiti | 4 endpoint rotasyonu, adaptif aralık |
| **Toplam** | | | **0 ₺ / ay** |
