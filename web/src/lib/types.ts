export type Row = {
  symbol: string;
  ts: string;
  dex_gross_usd: number | null;
  dex_net_usd: number | null;
  dex_vol_z: number | null;
  dex_net_z: number | null;
  accum_wallets: number | null;
  distrib_wallets: number | null;
  cex_quote_vol: number | null;
  cex_vol_z: number | null;
  cex_spread_bps?: number | null;
  binance_px: number | null;
  mexc_px: number | null;
  divergence_bps: number | null;
  focus_score: number | null;
  bias: string | null;
  reasons: { code: string; text: string; value: number }[] | null;
};

export type SeriesPoint = {
  symbol: string;
  ts: string;
  dex_px: number | null;
  binance_px: number | null;
  mexc_px: number | null;
  dex_net_usd: number | null;
  cex_quote_vol: number | null;
  accum_wallets: number | null;
  distrib_wallets: number | null;
  divergence_bps: number | null;
  focus_score: number | null;
  bias: string | null;
};
