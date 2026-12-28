import { useEffect, useMemo, useState } from "react";
import Sparkline from "./components/Sparkline";
import { fetchRadar, fetchSeries, hasBackend } from "./lib/data";
import type { Row, SeriesPoint } from "./lib/types";

const fmtUsd = (v: number | null | undefined) => {
  if (v == null || !isFinite(v)) return "—";
  const a = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (a >= 1_000_000) return `${sign}$${(a / 1_000_000).toFixed(2)}M`;
  if (a >= 1_000) return `${sign}$${(a / 1_000).toFixed(1)}K`;
  return `${sign}$${a.toFixed(0)}`;
};
const fmtPx = (v: number | null | undefined) =>
  v == null ? "—" : v >= 100 ? v.toFixed(2) : v >= 1 ? v.toFixed(4) : v.toPrecision(4);
const fmtZ = (v: number | null | undefined) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(1)}σ`);
const fmtBps = (v: number | null | undefined) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(0)} bps`);

const biasLabel: Record<string, string> = {
  accumulation: "birikim",
  distribution: "dağıtım",
  neutral: "nötr",
};

export default function App() {
  const [rows, setRows] = useState<Row[]>([]);
  const [demo, setDemo] = useState(!hasBackend);
  const [selected, setSelected] = useState<string | null>(null);
  const [series, setSeries] = useState<SeriesPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchRadar();
      setRows(res.rows);
      setDemo(res.demo);
      setUpdatedAt(new Date());
      if (!selected && res.rows.length) setSelected(res.rows[0].symbol);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 120_000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selected) return;
    let alive = true;
    fetchSeries(selected).then((r) => alive && setSeries(r.points));
    return () => {
      alive = false;
    };
  }, [selected]);

  const current = useMemo(() => rows.find((r) => r.symbol === selected) ?? null, [rows, selected]);
  const totals = useMemo(() => {
    const accum = rows.reduce((s, r) => s + (r.accum_wallets ?? 0), 0);
    const distrib = rows.reduce((s, r) => s + (r.distrib_wallets ?? 0), 0);
    const net = rows.reduce((s, r) => s + (r.dex_net_usd ?? 0), 0);
    return { accum, distrib, net };
  }, [rows]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo">◈</span>
          <div>
            <h1>WFI Radar</h1>
            <p>On-chain akış · DEX/CEX sapma · emir defteri — tek zaman çizelgesi</p>
          </div>
        </div>
        <div className="topmeta">
          {demo && <span className="badge warn">DEMO VERİ (Supabase bağlı değil)</span>}
          <span className="badge">{rows.length} token</span>
          <span className="badge">
            {updatedAt ? `güncelleme ${updatedAt.toLocaleTimeString("tr-TR")}` : "yükleniyor"}
          </span>
          <button className="btn" onClick={load} disabled={loading}>
            {loading ? "…" : "yenile"}
          </button>
        </div>
      </header>

      <section className="stats">
        <div className="stat">
          <label>Net DEX akışı (toplam)</label>
          <strong className={totals.net >= 0 ? "pos" : "neg"}>{fmtUsd(totals.net)}</strong>
        </div>
        <div className="stat">
          <label>Birikim yapan cüzdan</label>
          <strong className="pos">{totals.accum}</strong>
        </div>
        <div className="stat">
          <label>Dağıtım yapan cüzdan</label>
          <strong className="neg">{totals.distrib}</strong>
        </div>
        <div className="stat">
          <label>Kapsam</label>
          <strong>BSC · Pancake V2 · Binance · MEXC</strong>
        </div>
      </section>

      {error && <div className="error">{error}</div>}

      <main className="grid">
        <div className="panel">
          <div className="panel-head">
            <h2>Araştırma önceliği</h2>
            <span className="hint">odak skoru = hacim + akış + cüzdan + sapma</span>
          </div>
          <table className="radar">
            <thead>
              <tr>
                <th>#</th>
                <th>Token</th>
                <th>Skor</th>
                <th>Net akış</th>
                <th>DEX hacim</th>
                <th>CEX hacim</th>
                <th>Sapma</th>
                <th>Yön</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr
                  key={r.symbol}
                  className={selected === r.symbol ? "active" : ""}
                  onClick={() => setSelected(r.symbol)}
                >
                  <td className="muted">{i + 1}</td>
                  <td className="sym">{r.symbol}</td>
                  <td>
                    <div className="scorebar">
                      <span style={{ width: `${Math.min(100, r.focus_score ?? 0)}%` }} />
                    </div>
                    <span className="scoreval">{r.focus_score?.toFixed(0) ?? "—"}</span>
                  </td>
                  <td className={(r.dex_net_usd ?? 0) >= 0 ? "pos" : "neg"}>{fmtUsd(r.dex_net_usd)}</td>
                  <td>{fmtUsd(r.dex_gross_usd)}</td>
                  <td>{fmtUsd(r.cex_quote_vol)}</td>
                  <td>{fmtBps(r.divergence_bps)}</td>
                  <td>
                    <span className={`pill ${r.bias ?? "neutral"}`}>{biasLabel[r.bias ?? "neutral"]}</span>
                  </td>
                </tr>
              ))}
              {!rows.length && !loading && (
                <tr>
                  <td colSpan={8} className="muted center">
                    veri yok — collector ilk turu tamamlamamış olabilir
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="panel detail">
          {current ? (
            <>
              <div className="panel-head">
                <h2>
                  {current.symbol} <span className="muted small">/ WBNB · Pancake V2</span>
                </h2>
                <span className={`pill ${current.bias ?? "neutral"}`}>{biasLabel[current.bias ?? "neutral"]}</span>
              </div>

              <div className="chart">
                <div className="legend">
                  <span className="dot" style={{ background: "#5eead4" }} /> DEX fiyatı
                  <span className="dot" style={{ background: "#94a3b8", marginLeft: 14 }} /> Binance
                </div>
                <Sparkline
                  series={{
                    a: series.map((p) => p.dex_px),
                    b: series.map((p) => p.binance_px),
                  }}
                  height={140}
                />
              </div>

              <div className="kv">
                <div>
                  <label>DEX fiyat</label>
                  <strong>{fmtPx(series.length ? series[series.length - 1].dex_px : null)}</strong>
                </div>
                <div>
                  <label>Binance</label>
                  <strong>{fmtPx(current.binance_px)}</strong>
                </div>
                <div>
                  <label>MEXC</label>
                  <strong>{fmtPx(current.mexc_px)}</strong>
                </div>
                <div>
                  <label>Sapma</label>
                  <strong>{fmtBps(current.divergence_bps)}</strong>
                </div>
                <div>
                  <label>DEX hacim z</label>
                  <strong>{fmtZ(current.dex_vol_z)}</strong>
                </div>
                <div>
                  <label>Net akış z</label>
                  <strong>{fmtZ(current.dex_net_z)}</strong>
                </div>
                <div>
                  <label>CEX hacim z</label>
                  <strong>{fmtZ(current.cex_vol_z)}</strong>
                </div>
                <div>
                  <label>CEX spread</label>
                  <strong>{current.cex_spread_bps == null ? "—" : `${current.cex_spread_bps.toFixed(0)} bps`}</strong>
                </div>
              </div>

              <h3>Neden listede? (kanıt satırları)</h3>
              <ul className="reasons">
                {(current.reasons ?? []).length === 0 && <li className="muted">belirgin anomali yok</li>}
                {(current.reasons ?? []).map((r) => (
                  <li key={r.code}>
                    <code>{r.code}</code>
                    <span>{r.text}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="muted">bir token seç</p>
          )}
        </div>
      </main>

      <footer className="foot">
        Bu panel <strong>araştırma radarıdır</strong>: al/sat sinyali üretmez, yatırım tavsiyesi değildir.
        Skor yalnızca "hangi tokene bakmalıyım" sıralamasıdır. Veri: BSC public RPC + Binance/MEXC public market
        data; CEX içi eşleşmeler zincirde görünmez.
      </footer>
    </div>
  );
}
