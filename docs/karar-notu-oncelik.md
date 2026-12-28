# WFI — On-chain + CEX Intelligence: Karar Notu

Tarih: 2026-12-28 · Durum: Karar verildi → uygulandı (bkz. repo kökü `README.md`).

> **Uygulama notu:** Öncelik sorusunun cevabı olarak (4) seçildi ama "tek skor" değil "radar + kanıt kartı" olarak. Sıfır maliyet kısıtı ile mimari değişti: hesaplama GitHub Actions'ta, DB Supabase free'de, UI Vercel static. Ayrıca ölçüm sonucu V2 havuzlarının ölü olduğu görüldü → **PancakeSwap V3** kapsama eklendi.

---

## 1. Fikrin özü ve dürüst değerlendirmesi

Fikir doğru yönde: **"fiyat grafiği = gecikmeli özet, gerçek hareketler akış katmanında olur"** tezi sağlam.
Ama ürünü nasıl konumlandırdığımız her şeyi belirliyor. İki farklı ürün var burada:

| | A) Sinyal motoru | B) Araştırma radarı |
|---|---|---|
| Vaadi | "Al/sat" | "Bugün bu 8 coine bak" |
| Yanılma toleransı | Sıfır | Yüksek (insan filtreler) |
| Doğrulama | Zor, gecikmeli | Kolay, panelde görünür |
| Ürün ömrü | İlk büyük zararda biter | Kullanıcı kalır, sinyal iyileşir |

**Önerim: B ile başla, A'yı B'nin üstünde zamanla inşa et.**
Sebep: on-chain "whale" sinyallerinin precision'ı, etiketleme hataları (CEX hot wallet / market maker / bridge / router kontratları) ve borsa içi eşleşmelerin zincirde görünmemesi yüzünden doğal olarak düşüktür. Tek bir "fırsat skoru" satmak kolay, savunmak imkânsız. Ama "şu 8 cointe anomali var, işte kanıtı" demek hem dürüst hem satılabilir.

---

## 2. En güçlü kullanım alanı (bence)

### 🥇 Birincil: Düşük/orta cap evrende likidite şoku erken uyarısı
- Low-cap'te emir defteri sığdır: tek cüzdanın $300k'lık DEX alımı veya borsaya $500k token girişi fiyatı gerçekten oynatır.
- Etki ölçülebilir → sinyal doğrulanabilir → ürün güven kazanır.
- WFI'nin mevcut kapsamı (BSC + PancakeSwap V2) tam olarak bu evrene bakıyor. **Mevcut kapsamı değiştirmemek doğru karar.**

### 🥈 İkincil: DEX↔CEX divergence (arbitraj + gecikme tespiti)
- Tamamen deterministik ve ölçülebilir: aynı token, aynı dakika, farklı venue → fiyat/hacim farkı.
- "Alpha" üretmez ama **kullanıcıya her gün somut bir şey gösterir** (ürün retention'ı için altın).
- Backtest için etiket gerekmez, sadece fiyat serisi.

### 🥉 Üçüncül: Birikim/dağıtım tespiti (whale accumulation)
- En çok konuşulan, en az güvenilir olan. Etiket kalitesine %100 bağımlı.
- Burada değer, "whale aldı" demek değil; **"aynı aktör grubu 6 gündür net alıcı ve satış tarafı boş"** gibi davranışsal serilerde.

### Zayıf olduğu yer
- BTC/ETH gibi majörlerde whale tracking: gürültü, OTC, market maker karşı tarafı, alt-hesap yapısı → sinyal ölür. **Majörleri ürün vaadinden çıkar.**

---

## 3. Öncelik sorusuna cevap

> "Bu sistemde öncelikli hedef hangisi?"

**Cevap: 4 (üçünü birlikte) — ama "ortak gösterge" olarak değil, "ortak zaman çizelgesi + kanıt kartı" olarak.**

Gerekçe:
1. Üç metrik tek başına zayıf, çünkü her biri farklı şeyi kaçırır: netflow tek başına satış demek değil; DEX hacmi tek başına alım demek değil; fiyat farkı tek başına talep demek değil. **Yakınsama (convergence) asıl bilgi.**
2. Ama bunları tek bir 0–100 skora sıkıştırmak = doğrulanamaz ürün. Bunun yerine:
   - Her coin için **çok boyutlu anomali vektörü** (5-6 eksen),
   - Üstüne **kanıt satırları** ("neden bu coin listede"),
   - Radar **sıralaması** (kullanıcı hangi 8 coine bakacağını bilsin).

Uygulama sırası (bu önemli — hepsini aynı anda yapma):
1. **DEX↔CEX divergence + CEX netflow anomalisi** → production kalite. (En ucuz, en ölçülebilir, en hızlı canlıya çıkar.)
2. Üstüne **aktör bazlı birikim serileri** (etiket kalitesi oturunca).
3. En son **birleşik "araştırma önceliği" sıralaması** + kanıt kartı UI'ı.

---

## 4. Yayına çıkma şartı (bu olmadan hiçbir sinyal yayınlanmasın)

Her metrik için **event study** çalıştır:
- Sinyal zamanı t0 → t0+1h / +4h / +24h getiri dağılımı.
- Baseline: aynı evrenden rastgele seçilmiş coin/dakikalar.
- Ölçüt: **precision@10** (ilk 10 uyarının kaçı baseline'ın anlamlı üstünde), ortalama aşırı getiri, max drawdown.
- 90 günlük historical replay zorunlu. Panelsiz sinyal = reklam.

Eşikler bu panelden kalibre edilir, intuisyondan değil. Bu panel aynı zamanda yatırımcı/kullanıcı önünde en güçlü satış materyalin olur.

---

## 5. Veri katmanı ve gerçek maliyetler

| Katman | Kaynak | Not / risk |
|---|---|---|
| CEX fiyat, hacim, orderbook | Binance & MEXC public (ccxt / REST + WS) | Ücretsiz. Rate limit + WS reconnect disiplini şart. Depth = snapshot + diff stream. |
| DEX swap/liquidity eventleri | PancakeSwap V2 `Pair` Swap/Mint/Burn/Sync logları | `getLogs` chunked backfill; ağırlık artınca Subsquid. Archive node erişimi gerekir. |
| RPC | Alchemy / QuickNode / Ankr + BSC public fallback | Backfill için archive; public BSC RPC tek başına yetmez. |
| **Cüzdan etiketleri** | ⚠️ En pahalı ve en kritik parça | Ticari API (Nansen/Arkham/CoinGlass) pahalı. Alternatif: bilinen CEX deposit/hot wallet listesi (bakımlı public listeler) + **kendi heuristic labeling**'in (in/out pattern, round-number gas, tek seferlik funding kaynağı). Etiket hatası tüm sinyali çürütür. |
| Token registry | CoinGecko / DefiLlama + manuel doğrulama | **En kritik tablo.** `(chain_id, contract, decimals, canonical_id, bridged_from)` olmadan hiçbir şey eşleşmez. |

⚠️ **Multi-chain tuzak:** "Aynı token" farklı ağlarda farklı şeydir — native USDC vs USDC.e, Binance-Peg BSC tokenları, köprülenmiş sarmalayıcılar. Bu ayrım yapılmazsa netflow sinyali çöpleşir (köprü çıkışını "borsadan çıkış" sanırsın).

Depolama: başlangıç **Postgres + partitioned tablolar** (ts bazlı). Hacim milyonlara çıkınca ClickHouse. Supabase Postgres (pg_cron + realtime) ilk aşama için yeterli; Timescale eklentisi Supabase'de yok, partition'la idare et.

---

## 6. Mimari (4 servis, tek repo monorepo)

```
collectors/     Python async: chain (web3.py + solders) + cex (ccxt) → raw events
normalizer/     → canonical event: (ts, chain, token_id, venue, actor_label, amount_usd, direction, tx_ref)
metrics/        rolling windows, z-score, anomaly, divergence, netflow; scheduler (APScheduler → sonra Celery/Redis)
api/            FastAPI: REST + SSE, OpenAPI → frontend tipleri
web/            React + Vite + TS
```

Canonical schema'yı **ilk günden chain-agnostic** kur (chain_id kolonu). "Şimdi kapsamı değiştirmeyelim" tavsiyesine katılıyorum — **ama** şema ve token registry multi-chain olacak şekilde kurulsun; yoksa Base/Arbitrum eklemek 2 haftalık refactor olur.

Streaming: **SSE** (WS'den basit, proxy/CDN dostu, Vercel arkasında sorunsuz).

---

## 7. Stack kararı

**Python + FastAPI + Postgres/Supabase + React/Vite/TS: EVET.** Ama roller kesin ayrılsın:

- **Python:** veri toplama, zincir etkileşimi, metrikler, backtest. (pandas/numpy/web3.py/solders ekosistemi TS'te yok — bu tartışma kapalı.)
- **Python'da web'e girme:** Jinja/HTML/template yok. Sadece API.
- **TypeScript/React:** tüm UI. Vite + React 19 + TanStack Query (server state) + lightweight-charts (TradingView) + Tailwind/shadcn.
- **Tipler:** OpenAPI → `openapi-typescript` ile üret, elle tip yazma.
- **Next.js'e geçme:** Vite yeterli. Sadece SEO'lu bir landing/pazarlama sitesi gerekirse ayrı Next app.
- **Deploy:** UI → Vercel. Workers/collector → Fly.io / Railway / Render (⚠️ Vercel'de long-running worker olmaz; cron route'ları collector için yetersiz). DB → Supabase.
- **Gerçek zamanlılık:** 5 dk bar + dakika seviyesinde metrik. Tick firehose'a girme.

Yani: "Python mu TS mi" değil, **"analitik Python, ürün TS, sınır OpenAPI"**.

---

## 8. Yapmama listesi (ilk 3 ay)

- ❌ Otomatik işlem / bot / API key ile emir
- ❌ Tek 0–100 "fırsat skoru"
- ❌ 5 zinciri aynı anda
- ❌ Majör coinlerde whale narrative'i
- ❌ İlk günden kendi label motoru (önce bilinen adres listesi + manuel doğrulama)
- ❌ Saniye altı gerçek zamanlı iddiası

---

## 9. 4 haftalık plan (öneri)

| Hafta | Çıktı |
|---|---|
| 1 | Canonical schema + token registry + PancakeSwap V2 indexer (BSC) + 90 gün backfill, 5 test token |
| 2 | Binance + MEXC market data (5dk bar + depth snapshot) + divergence metriği + event-study harness iskeleti |
| 3 | CEX label seti (deposit/hot wallet) + netflow metriği + radar UI (liste + detay + kanıt satırları) |
| 4 | 90 gün replay → precision@10 ölçümü, eşik kalibrasyonu, Base zincirinin şemaya takıldığını doğrula |

Karar noktası hafta 4 sonunda: **precision baseline'ın anlamlı üstünde mi?** Değilse ürün vaadini "radar" olarak dar tut, sinyal satışı yapma.

---

## 10. Tek cümlelik özet

> Ürün "geleceği tahmin eden skor" değil, **"kanıtlı anomali sıralaması"** olmalı: DEX↔CEX divergence + netflow + aktör davranışı, ortak zaman çizelgesinde, her satırı tıklanınca kanıtı görünen bir araştırma radarı. Python analitik, TS ürün.
