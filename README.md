# chain — On-chain + CEX Radar

<sub>Repo: `chain` · eski adı WFI · sıfır maliyet (GitHub Actions + Supabase free + Vercel free)</sub>

> **Araştırma radarı, sinyal motoru değil.** Grafiğe yansımamış olabilecek hareketleri (DEX cüzdan akışı, CEX hacim/saçılma, fiyat sapması) tek zaman çizelgesinde toplayıp "bugün hangi tokene bakmalıyım" sıralaması üretir. **Yatırım tavsiyesi değildir.**

Kapsam v1: **BSC · PancakeSwap V2 + V3 · Binance + MEXC**. Şema `chain_id` taşıdığı için çoklu zincire genişlemeye hazır.

> ⚠️ V2 havuzları CEX'te listeli tokenlarda neredeyse ölü (ölçtük: CAKE 50 dk'da 26 swap, BAKE/BETA/ACE 0). Bu yüzden **V3 havuzları da (4 fee tier) baştan dahil** — asıl akış orada. Token başına tüm havuzlar tek sembolde toplanır.

```
Customs collector (Python, stdlib)  →  Supabase (Postgres + RLS)  →  Vite/React (Vercel)
        ↑ GitHub Actions (cron + loop + backfill, 0 ₺)
```

## Ne gösteriyor

| Metrik | Kaynak | Ne anlatır |
|---|---|---|
| **Net DEX akışı** (buy − sell USD) | Pancake V2 `Swap` logları | Havuzda alıcı/satıcı baskısı |
| **Cüzdan birikim/dağıtım sayısı** | Swap `to` adresi, ±$1.000 eşik | Etiket gerektirmeyen aktör analizi |
| **Hacim z-skoru** | 7 günlük saatlik baseline | Anomali (ortalamanın kaç σ üstü) |
| **CEX hacim + spread + depth** | Binance vision / MEXC public | Borsa tarafı hareketli mi, likidite ince mi |
| **DEX↔Binance sapması (bps)** | iki taraflı fiyat | Gecikme / arbitraj / erken talep izi |
| **Odak skoru (0-100)** + kanıt satırları | türetilmiş | Sıralama + "neden burada" açıklaması |

Skorun içi: `%30 hacim anomalisi + %30 net akış anomalisi + %20 cüzdan dengesizliği + %10 fiyat sapması + %10 emir defteri dengesizliği`. Ağırlıklar `collector/jobs/metrics.py` içinde tek yerde.

## Kurulum (toplam ~15 dakika, 0 ₺)

### 1. Repo
Public repo olarak fork/oluştur (**public olması şart**: Actions dakikaları ücretsiz olur).
Secret taraması için `.gitignore` hazır; `service_role` key **asla** koda girmez.

### 2. Supabase
1. Ücretsiz proje aç → **SQL Editor** → `db/schema.sql` içeriğini yapıştır, çalıştır.
2. **Project Settings → API**: `Project URL` ve `anon public` key'i al.
3. **Project Settings → Database → Connection string (URI)**: `SUPABASE_DB_URL` için kopyala.

### 3. GitHub ayarları
| Tür | Ad | Değer |
|---|---|---|
| Variable | `SUPABASE_URL` | `https://xxxx.supabase.co` |
| Secret | `SUPABASE_SERVICE_KEY` | service_role key (**sadece** Actions'ta) |
| Secret | `SUPABASE_DB_URL` | Postgres URI (db-migrate için) |

Sonra Actions → **db-migrate** → Run (şemayı psql ile uygular; SQL Editor'ı kullandıysan gerek yok).
Ardından **collect** → Run workflow. İlk koşu `seed` ile pair'leri zincirden çözer, sonra 5 dk'da bir tur atar.

### 4. Vercel (UI)
- New Project → repo → **Root Directory: `web`**
- Env: `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` (anon key; RLS sadece SELECT'e izin verir)
- Deploy. Env yoksa panel **demo veri** ile açılır, boş ekran göstermez.

## Lokal

```bash
# collector (DB'siz, canlı zincir/CEX doğrulaması)
cd wfi
python -m collector.cli selftest      # RPC + pair + CEX erişim testi
python -m collector.cli cycle         # DRY-RUN (Supabase env yoksa yazmaz)
WFI_DRY_RUN=1 WFI_MAX_BLOCKS=400 python -m collector.cli dex

# UI
cd web && npm install && npm run dev  # http://localhost:5173 (demo veri)
```

Env ile gerçek yazma:
```bash
export SUPABASE_URL=... SUPABASE_SERVICE_KEY=...
python -m collector.cli seed && python -m collector.cli cycle
```

## Collector komutları

| Komut | İş |
|---|---|
| `seed` | token registry + `getPair`/`getPool` ile V2+V3 havuz keşfi, aktivite kontrolü (pasif havuz izlenmez) |
| `dex` | blok taraması → 5m bar + günlük cüzdan akışı (overlap'li, idempotent) |
| `cex` | Binance/MEXC 5m klines + depth (spread, derinlik) |
| `metrics` | saatlik özet, z-skoru, odak skoru, kanıt satırları |
| `cycle` | dex + cex + metrics |
| `loop --minutes 335 --interval 300` | Actions'ta sürekli tur |
| `backfill --minutes 335` | geçmiş tarama (checkpoint'li) |
| `prune` | retention (free plan kotası) |
| `selftest` | DB'siz canlı doğrulama |

## Workflow'lar

| Dosya | Tetik | İş |
|---|---|---|
| `smoke.yml` | manuel | ilk kontrol: selftest + dex + cex + metrics + web build (~4 dk, sır gerekmez) |
| `collect.yml` | cron 4x/gün + dispatch | seed → 5s40dk loop → self-dispatch |
| `backfill.yml` | manuel | geçmiş blok taraması + metrik + prune |
| `db-migrate.yml` | manuel / `db/**` push | `schema.sql` uygular |
| `keepalive.yml` | günlük | Supabase ping + heartbeat commit |
| `ci.yml` | push/PR | compile + SQL parse + canlı selftest + web build |

## Yol haritası (öncelik sırası)

1. **Evren keşfi otomasyonu**: düşük/orta cap BSC tokenlarını likidite + V3 aktivitesine göre otomatik seç (şu an `assets.json` elle).
2. **CEX cüzdan etiketleri** → gerçek netflow (borsa giriş/çıkış anomalisi).
3. **Event-study paneli**: sinyal anından sonra +1s/+4s/+24s getiri dağılımı vs baseline, precision@10. *Bu panel olmadan hiçbir metrik "işe yarıyor" sayılmaz.*
4. Base/Arbitrum (şema hazır), köprü ayrımı (`bridged_from`) doldurulmalı.

Kurulum/push/Actions: [`docs/push-and-run.md`](docs/push-and-run.md) · Maliyet ve limitler: [`docs/zero-cost-architecture.md`](docs/zero-cost-architecture.md) · Öncelik kararı: [`docs/karar-notu-oncelik.md`](docs/karar-notu-oncelik.md)
