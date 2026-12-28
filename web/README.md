# WFI Web (Vite + React + TS)

Veriyi **doğrudan Supabase PostgREST**'ten okur (anon key + RLS SELECT-only). Ayrı backend yok → Vercel free yeter.

```bash
npm install
npm run dev      # http://localhost:5173
npm run build
```

Env (`.env` veya Vercel):
- `VITE_SUPABASE_URL`
- `VITE_SUPABASE_ANON_KEY`

Env yoksa panel **demo veri** ile açılır (`src/lib/demo.ts`) — boş ekran yok, tasarım görünür.

Dosyalar:
- `src/App.tsx` — radar tablosu + detay paneli
- `src/components/Sparkline.tsx` — bağımlılıksız SVG grafik
- `src/lib/data.ts` — `v_radar` / `metrics_hourly` sorguları + demo fallback
