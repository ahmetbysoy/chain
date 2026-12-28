import type { Row, SeriesPoint } from "./types";

/** Supabase env'i yoksa (lokal demo / PR preview) kullanılan örnek veri.
 *  Amaç: panelin ne göstereceğini kodsuz görebilmek. Gerçek veri değildir. */

const SYMBOLS = ["CAKE", "TWT", "XVS", "BAKE", "BSW", "ALPACA", "BURGER"];
const seedRand = (s: number) => {
  let x = s;
  return () => ((x = (x * 16807) % 2147483647) / 2147483647);
};

export const demoRows: Row[] = SYMBOLS.map((symbol, i) => {
  const r = seedRand(i * 97 + 7);
  const score = 82 - i * 9 - Math.round(r() * 6);
  const net = (r() - 0.35) * 60000;
  return {
    symbol,
    ts: new Date(Date.now() - 3600_000).toISOString(),
    dex_gross_usd: 18000 + r() * 90000,
    dex_net_usd: net,
    dex_vol_z: (r() - 0.3) * 3.4,
    dex_net_z: net / 22000,
    accum_wallets: 3 + Math.floor(r() * 9),
    distrib_wallets: 1 + Math.floor(r() * 5),
    cex_quote_vol: 240000 + r() * 900000,
    cex_vol_z: (r() - 0.4) * 2.6,
    binance_px: 1.48 - i * 0.19,
    mexc_px: 1.485 - i * 0.19,
    divergence_bps: (r() - 0.45) * 120,
    focus_score: Math.max(12, score),
    bias: net > 4000 ? "accumulation" : net < -4000 ? "distribution" : "neutral",
    reasons: [
      { code: "dex_volume_spike", text: `DEX hacmi 7g ortalamasının ${(1.5 + r() * 2).toFixed(1)}σ üstünde`, value: 2.4 },
      { code: "wallet_imbalance", text: `${3 + Math.floor(r() * 9)} cüzdan $1.000+ net alıcı`, value: 6 },
      { code: "dex_cex_divergence", text: `DEX fiyatı Binance'ten ${Math.round((r() - 0.4) * 120)} bps sapmış`, value: 47 },
    ],
  };
});

export const demoSeries = (symbol: string): SeriesPoint[] => {
  const i = Math.max(0, SYMBOLS.indexOf(symbol));
  const r = seedRand(i * 31 + 3);
  const base = 1.48 - i * 0.19;
  return Array.from({ length: 72 }, (_, k) => {
    const drift = Math.sin(k / 6) * 0.02 + (k / 72) * 0.05;
    return {
      symbol,
      ts: new Date(Date.now() - (71 - k) * 3600_000).toISOString(),
      dex_px: base * (1 + drift) * 1.001,
      binance_px: base * (1 + drift),
      mexc_px: base * (1 + drift) * 1.0004,
      dex_net_usd: Math.round((r() - 0.4) * 40000),
      cex_quote_vol: 400000 + r() * 600000,
      accum_wallets: 2 + Math.floor(r() * 8),
      distrib_wallets: 1 + Math.floor(r() * 4),
      divergence_bps: (r() - 0.4) * 90,
      focus_score: 20 + Math.floor(r() * 70),
      bias: r() > 0.5 ? "accumulation" : "distribution",
    };
  });
};
