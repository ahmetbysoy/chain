-- ============================================================
-- WFI canonical schema  (chain-agnostic; v1 = BSC / PancakeSwap V2)
-- Supabase SQL Editor'da bir kez çalıştır (veya db-migrate workflow'u)
-- ============================================================
create extension if not exists pgcrypto;

-- ---------- registry ----------
create table if not exists token_registry (
  token_id     bigserial primary key,
  symbol       text   not null,
  chain_id     int    not null default 56,
  contract     text   not null,
  decimals     int    not null,
  canonical_id text,                    -- 'coingecko:pancakeswap-token'
  bridged_from text,                    -- native vs bridged ayrımı (netflow doğruluğu için)
  created_at   timestamptz not null default now(),
  unique (chain_id, contract)
);

create table if not exists pairs (
  pair_id       bigserial primary key,
  chain_id      int    not null default 56,
  dex           text   not null default 'pancakeswap-v2',
  pair_address  text   not null,
  base_token_id bigint not null references token_registry(token_id),
  quote_token_id bigint not null references token_registry(token_id),
  base_is_token0 boolean not null,
  fee_bps       int,                    -- V3 fee tier / 100 (bilgi amaçlı)
  quote_usd_hint text,                  -- 'stable' | cex sembolü (ör. BNBUSDT)
  start_block   bigint,
  last_block    bigint,
  last_block_ts timestamptz,
  active        boolean not null default true,
  unique (chain_id, pair_address)
);

alter table pairs add column if not exists fee_bps int;

-- ---------- dex ----------
create table if not exists dex_bars_5m (
  pair_id        bigint not null references pairs(pair_id) on delete cascade,
  ts             timestamptz not null,
  swaps          int     not null default 0,
  buys           int     not null default 0,
  sells          int     not null default 0,
  buy_usd        numeric not null default 0,
  sell_usd       numeric not null default 0,
  gross_usd      numeric not null default 0,
  net_usd        numeric not null default 0,   -- buy - sell
  max_swap_usd   numeric not null default 0,
  unique_wallets int     not null default 0,
  close_px       numeric,                      -- quote per base, bucket son işlemi
  primary key (pair_id, ts)
);

create table if not exists wallet_flows_daily (
  pair_id  bigint not null references pairs(pair_id) on delete cascade,
  wallet   text   not null,
  day      date   not null,
  buy_usd  numeric not null default 0,
  sell_usd numeric not null default 0,
  swaps    int     not null default 0,
  first_ts timestamptz,
  last_ts  timestamptz,
  primary key (pair_id, wallet, day)
);

-- aynı blok aralığının iki kez sayılmasını engeller (idempotency)
create table if not exists ingest_ledger (
  pair_id    bigint not null,
  from_block bigint not null,
  to_block   bigint not null,
  logs       int    not null default 0,
  created_at timestamptz not null default now(),
  primary key (pair_id, from_block, to_block)
);

-- ---------- cex ----------
create table if not exists cex_bars_5m (
  venue         text not null,
  symbol        text not null,
  ts            timestamptz not null,
  open_px       numeric,
  high_px       numeric,
  low_px        numeric,
  close_px      numeric,
  base_vol      numeric,
  quote_vol     numeric,
  trades        int,
  best_bid      numeric,
  best_ask      numeric,
  spread_bps    numeric,
  bid_depth_usd numeric,
  ask_depth_usd numeric,
  primary key (venue, symbol, ts)
);

-- ---------- türetilmiş metrikler (UI bunu okur) ----------
create table if not exists metrics_hourly (
  symbol            text not null,
  ts                timestamptz not null,
  dex_gross_usd     numeric,
  dex_net_usd       numeric,
  dex_px            numeric,
  dex_vol_z         numeric,
  dex_net_z         numeric,
  accum_wallets     int,
  distrib_wallets   int,
  cex_quote_vol     numeric,
  cex_vol_z         numeric,
  binance_px        numeric,
  mexc_px           numeric,
  cex_spread_bps    numeric,
  divergence_bps    numeric,   -- dex vs binance
  focus_score       numeric,   -- 0..100 (araştırma önceliği, al/sat sinyali DEĞİL)
  bias              text,      -- 'accumulation' | 'distribution' | 'neutral'
  reasons           jsonb not null default '[]'::jsonb,
  primary key (symbol, ts)
);

create index if not exists idx_metrics_hourly_ts on metrics_hourly (ts desc);
create index if not exists idx_dex_bars_pair_ts on dex_bars_5m (pair_id, ts desc);
create index if not exists idx_wallet_flows_day on wallet_flows_daily (day desc);
create index if not exists idx_cex_bars_sym_ts on cex_bars_5m (symbol, ts desc);

-- ============================================================
-- RPC: additive wallet flow (idempotency ingest_ledger ile sağlanır)
-- ============================================================
create or replace function wfi_add_wallet_flow(
  p_pair_id bigint, p_wallet text, p_day date,
  p_buy numeric, p_sell numeric, p_swaps int,
  p_first timestamptz, p_last timestamptz
) returns void language sql as $$
  insert into wallet_flows_daily as w (pair_id, wallet, day, buy_usd, sell_usd, swaps, first_ts, last_ts)
  values (p_pair_id, p_wallet, p_day, p_buy, p_sell, p_swaps, p_first, p_last)
  on conflict (pair_id, wallet, day) do update set
    buy_usd  = w.buy_usd  + excluded.buy_usd,
    sell_usd = w.sell_usd + excluded.sell_usd,
    swaps    = w.swaps    + excluded.swaps,
    first_ts = least(coalesce(w.first_ts, excluded.first_ts), excluded.first_ts),
    last_ts  = greatest(coalesce(w.last_ts, excluded.last_ts), excluded.last_ts);
$$;

-- ============================================================
-- Retention: Supabase free 500MB -> eski veriyi at
-- ============================================================
create or replace function wfi_prune(p_bars_days int default 120, p_wallet_days int default 60)
returns table (tbl text, deleted bigint) language plpgsql as $$
declare d bigint;
begin
  delete from dex_bars_5m where ts < now() - make_interval(days => p_bars_days);
  get diagnostics d = row_count; tbl := 'dex_bars_5m'; deleted := d; return next;
  delete from cex_bars_5m where ts < now() - make_interval(days => p_bars_days);
  get diagnostics d = row_count; tbl := 'cex_bars_5m'; deleted := d; return next;
  delete from metrics_hourly where ts < now() - make_interval(days => p_bars_days);
  get diagnostics d = row_count; tbl := 'metrics_hourly'; deleted := d; return next;
  delete from wallet_flows_daily where day < (now() - make_interval(days => p_wallet_days))::date;
  get diagnostics d = row_count; tbl := 'wallet_flows_daily'; deleted := d; return next;
  delete from ingest_ledger where created_at < now() - interval '7 days';
  get diagnostics d = row_count; tbl := 'ingest_ledger'; deleted := d; return next;
end $$;

-- ============================================================
-- RLS: frontend sadece OKUR (anon key), yazma service_role'de kalır
-- ============================================================
alter table token_registry      enable row level security;
alter table pairs               enable row level security;
alter table dex_bars_5m         enable row level security;
alter table wallet_flows_daily  enable row level security;
alter table ingest_ledger       enable row level security;
alter table cex_bars_5m         enable row level security;
alter table metrics_hourly      enable row level security;

do $$
declare t text;
begin
  foreach t in array array['token_registry','pairs','dex_bars_5m','cex_bars_5m','metrics_hourly']
  loop
    execute format('drop policy if exists "public read" on %I', t);
    execute format('create policy "public read" on %I for select to anon, authenticated using (true)', t);
  end loop;
end $$;

-- ============================================================
-- UI view'ları
-- ============================================================
create or replace view v_radar as
select distinct on (symbol)
  symbol, ts, dex_gross_usd, dex_net_usd, dex_vol_z, dex_net_z,
  accum_wallets, distrib_wallets, cex_quote_vol, cex_vol_z,
  binance_px, mexc_px, divergence_bps, focus_score, bias, reasons
from metrics_hourly
order by symbol, ts desc;

create or replace view v_token_series as
select symbol, ts, dex_px, binance_px, mexc_px, dex_net_usd, cex_quote_vol,
       accum_wallets, distrib_wallets, divergence_bps, focus_score, bias
from metrics_hourly
order by ts asc;

-- PostgREST şema cache'ini tazele (yeni tablo/fonksiyonlar 10 dk beklenmeden görünsün)
notify pgrst, 'reload schema';
