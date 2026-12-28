import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { demoRows, demoSeries } from "./demo";
import type { Row, SeriesPoint } from "./types";

const url = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const anon = import.meta.env.VITE_SUPABASE_ANON_KEY as string | undefined;

export const hasBackend = Boolean(url && anon);
const client: SupabaseClient | null = hasBackend ? createClient(url!, anon!) : null;

export async function fetchRadar(): Promise<{ rows: Row[]; demo: boolean }> {
  if (!client) return { rows: demoRows, demo: true };
  const { data, error } = await client
    .from("v_radar")
    .select("*")
    .order("focus_score", { ascending: false });
  if (error) return { rows: demoRows, demo: true };
  return { rows: (data as Row[]) ?? [], demo: false };
}

export async function fetchSeries(symbol: string): Promise<{ points: SeriesPoint[]; demo: boolean }> {
  if (!client) return { points: demoSeries(symbol), demo: true };
  const since = new Date(Date.now() - 7 * 24 * 3600_000).toISOString();
  const { data, error } = await client
    .from("metrics_hourly")
    .select("symbol,ts,dex_px,binance_px,mexc_px,dex_net_usd,cex_quote_vol,accum_wallets,distrib_wallets,divergence_bps,focus_score,bias")
    .eq("symbol", symbol)
    .gte("ts", since)
    .order("ts", { ascending: true });
  if (error || !data?.length) return { points: demoSeries(symbol), demo: true };
  return { points: data as SeriesPoint[], demo: false };
}
