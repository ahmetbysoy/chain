# Repoyu push et + Actions'ta çalıştır

Repo adı: **`chain`** · Yerel klasör: `~/chain` (git deposu hazır, ilk commit atıldı, branch `main`)

> Ajanın sandbox'ında GitHub kimlik bilgisi yok (gh CLI + token yok), bu yüzden push adımını **sen** (ya da token verirsen ajan) yapar. Aşağıdaki 3 komut yeterli.

## 1. GitHub'da repo oluştur

**Public** olmalı — Actions dakikaları ücretsiz olsun diye. GitHub UI:
`New repository` → name: `chain` → **Public** → *README/gitignore EKLEME* (boş repo) → Create.

## 2. Push

```bash
cd ~/chain
git remote add origin https://github.com/<KULLANICI>/chain.git
git branch -M main
git push -u origin main
```

Token ile (HTTPS, fine-grained `Contents: write`):
```bash
git remote set-url origin https://<KULLANICI>:<TOKEN>@github.com/<KULLANICI>/chain.git
git push -u origin main
```

gh CLI varsa tek satır:
```bash
cd ~/chain && gh repo create chain --public --source=. --remote=origin --push
```

## 3. Actions'ta çalıştır ve izle

### a) İlk kontrol: `smoke` (sır gerekmez, ~3-4 dk)
```bash
gh workflow run smoke.yml
gh run watch $(gh run list --workflow=smoke.yml --limit=1 --json databaseId --jq '.[0].databaseId')
```
Beklenen çıktı sırası: `selftest OK` → `[dex] … log=… bar=…` → `[cex] … spread=…bps` → `vite build ✓`.

### b) Gerçek akış: `collect` (sürekli, 5 dk'da bir tur)
Önce sırlar:
```bash
gh variable set SUPABASE_URL --body "https://xxxx.supabase.co"
gh secret   set SUPABASE_SERVICE_KEY
gh secret   set SUPABASE_DB_URL
```
Şemayı uygula:
```bash
gh workflow run db-migrate.yml && gh run watch
```
Sonra:
```bash
gh workflow run collect.yml && gh run watch
```
Log'da görmen gerekenler: `[seed] CAKE v3/500 -> 0x…` → `[dex] pancakeswap-v3 … log=31 bar=2` → `[cex] binance CAKEUSDT bar=3 spread=6.75bps` → `[metrics] CAKE … saat_yazıldı`.

Vercel: repo → **Root Directory: `web`** → env `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` → Deploy.

## Sırlar olmadan ne olur?

`SUPABASE_*` yoksa collector **dry-run** moduna geçer: zincire ve borsalara gerçekten bağlanır, veriyi okur, hesaplar, ama DB'ye yazmaz — sadece `[dry-run] upsert:... +N` basar. Yani `smoke` her durumda anlamlı çıktı verir.
