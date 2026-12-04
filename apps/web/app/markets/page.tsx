"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CalendarDays, Newspaper, Landmark } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useUrlParam } from "@/hooks/useUrlParam";
import { useWorkspaceStream } from "@/hooks/useWorkspaceStream";

const LIVE_TICKER_SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "BTCUSD"];

export default function MarketsPage() {
  const { token, activeWorkspace } = useAuth();
  const stream = useWorkspaceStream(token, activeWorkspace?.id ?? null, LIVE_TICKER_SYMBOLS);
  const [tz, setTz] = useUrlParam<string>("tz", "UTC");
  const [group, setGroup] = useUrlParam<string>("group", "majors");
  const [catFilter, setCatFilter] = useState<string>("all");
  const [pairSearch, setPairSearch] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [sessions, setSessions] = useState<any>(null);
  const [strength, setStrength] = useState<any>(null);
  const [heatmap, setHeatmap] = useState<any>(null);
  const [corr, setCorr] = useState<any>(null);
  const [liq, setLiq] = useState<any>(null);
  const [inst, setInst] = useState<any>(null);
  const [fred, setFred] = useState<any>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const ws = activeWorkspace.id;
      const [s, str, hm, co, lq, ins, fr] = await Promise.all([
        cyrvantaApi.sessions(token, ws, tz),
        cyrvantaApi.currencyStrength(token, ws, 24),
        cyrvantaApi.heatmap(token, ws, group),
        cyrvantaApi.correlations(token, ws, group),
        cyrvantaApi.liquidity(token, ws, group),
        cyrvantaApi.instruments(token, ws),
        cyrvantaApi.fredMacro(token, ws).catch(() => null),
      ]);
      setSessions(s);
      setStrength(str);
      setHeatmap(hm);
      setCorr(co);
      setLiq(lq);
      setInst(ins);
      setFred(fr);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace, tz, group]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  return (
    <AppShell
      title="Global Market Intelligence (112 Instruments)"
      subtitle="Multi-asset sessions, currency strength, heatmap, rolling correlations & broker liquidity across Forex, Metals, Indices & Crypto"
    >
      {/* Quick Macro Sub-Navigation */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 14 }}>
        <span className="cy-btn cy-btn-primary" style={{ padding: "7px 12px", fontSize: 12.5 }}>
          Global Markets (112)
        </span>
        <Link href="/calendar" className="cy-btn cy-btn-secondary" style={{ padding: "7px 12px", fontSize: 12.5 }}>
          <CalendarDays size={14} /> Economic Calendar & Blackouts
        </Link>
        <Link href="/news" className="cy-btn cy-btn-secondary" style={{ padding: "7px 12px", fontSize: 12.5 }}>
          <Newspaper size={14} /> News Intelligence
        </Link>
      </div>

      {/* Live Multi-Asset WebSocket Quote Strip */}
      {Object.keys(stream.ticks).length > 0 && (
        <div
          className="cy-card cy-tabular"
          style={{
            marginBottom: 14,
            padding: "10px 14px",
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
            gap: 8,
          }}
        >
          {LIVE_TICKER_SYMBOLS.map((sym) => {
            const t = stream.ticks[sym];
            if (!t) return null;
            return (
              <Link
                key={sym}
                href={`/trade?symbol=${sym}`}
                className="cy-card-elevated"
                style={{ padding: "7px 9px", fontSize: 11.5, display: "flex", flexDirection: "column", gap: 2 }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <strong>{sym}</strong>
                  <span style={{ color: "#00D5EB", fontSize: 10.5 }}>{t.spread_pips}p</span>
                </div>
                <div style={{ color: "#E2E8F0", fontWeight: 700 }}>
                  {t.bid} <span style={{ color: "var(--cy-text-secondary)", fontWeight: 400 }}>/ {t.ask}</span>
                </div>
              </Link>
            );
          })}
        </div>
      )}

      {loading && !sessions ? (
        <div className="cy-card"><CyrvantaLoader label="Computing global FX sessions, currency strength, heatmap, correlations & FRED macro..." /></div>
      ) : (
        <>
      {/* Federal Reserve Economic Data (FRED) Official US Macro Strip */}
      {fred && (
        <div className="cy-card" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <h3 style={{ margin: 0, fontSize: 15, display: "flex", alignItems: "center", gap: 7 }}>
              <Landmark size={15} color="#00D5EB" /> Federal Reserve Economic Data (FRED) Macro Indicators
            </h3>
            <span className={`cy-badge ${fred.is_live ? "cy-badge-green" : "cy-badge-amber"}`}>
              {fred.is_live ? "LIVE FRED API" : "KEY OPTIONAL (.env)"}
            </span>
          </div>
          {fred.indicators?.length > 0 ? (
            <div className="cy-grid-4 cy-tabular">
              {fred.indicators.map((ind: any) => (
                <div key={ind.series_id} className="cy-card-elevated">
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>{ind.series_id} · {ind.title}</div>
                  <div style={{ fontSize: 20, fontWeight: 800, color: "#00D5EB", marginTop: 3 }}>
                    {ind.value} {ind.unit}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Prev: {ind.previous ?? "—"} · {ind.date}</div>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              {fred.notice || "Add free CYRVANTA_FRED_API_KEY in .env to stream live FEDFUNDS, CPI, UNRATE & 10Y Treasury yields."}
            </div>
          )}
        </div>
      )}

      {/* A. Global Sessions */}
      <div className="cy-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 15 }}>Global Forex Trading Sessions (DST-Aware)</h3>
            <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Active Overlaps: <strong>{(sessions?.active_overlaps ?? []).join(", ") || "None"}</strong>
            </div>
          </div>
          <select className="cy-select" style={{ width: 200 }} value={tz} onChange={(e) => setTz(e.target.value)}>
            <option value="UTC">UTC</option>
            <option value="America/New_York">America/New_York</option>
            <option value="Europe/London">Europe/London</option>
            <option value="Asia/Tokyo">Asia/Tokyo</option>
            <option value="Africa/Nairobi">Africa/Nairobi</option>
          </select>
        </div>
        <div className="cy-grid-4">
          {(sessions?.sessions ?? []).map((s: any) => (
            <div key={s.name} className="cy-card-elevated">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>{s.name}</strong>
                <span className={`cy-badge ${s.is_open ? "cy-badge-green" : "cy-badge-neutral"}`}>
                  {s.status}
                </span>
              </div>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 6 }}>
                {s.open_local_display} – {s.close_local_display}
              </div>
              <div className="cy-tabular" style={{ fontSize: 11.5, color: "#00D5EB", marginTop: 4 }}>
                {s.next_event === "closes_in" ? "Closes" : "Opens"} in {Math.floor(s.countdown_seconds / 3600)}h{" "}
                {Math.floor((s.countdown_seconds % 3600) / 60)}m
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* B. Currency Strength & C. Market Heatmap */}
      <div className="cy-grid-2" style={{ marginBottom: 16 }}>
        <div className="cy-card">
          <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Relative Currency Strength Matrix</h3>
          <div style={{ display: "grid", gap: 9 }}>
            {(strength?.currencies ?? []).map((c: any) => (
              <div key={c.currency}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 3 }}>
                  <strong>{c.currency}</strong>
                  <span className="cy-tabular">
                    {c.strength_score} ({c.raw_return_pct >= 0 ? "+" : ""}{c.raw_return_pct}%)
                  </span>
                </div>
                <div style={{ height: 8, background: "#08182e", borderRadius: 999, overflow: "hidden" }}>
                  <div
                    style={{
                      width: `${c.strength_score}%`,
                      height: "100%",
                      background: c.strength_score >= 60 ? "#22C55E" : c.strength_score <= 40 ? "#EF4444" : "#00D5EB",
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <h3 style={{ margin: 0, fontSize: 15 }}>Market Heatmap</h3>
            <select className="cy-select" style={{ width: 165 }} value={group} onChange={(e) => setGroup(e.target.value)}>
              <option value="majors">Majors (7)</option>
              <option value="minors">Minors (21)</option>
              <option value="exotics">Exotics (15)</option>
              <option value="commodities">Commodities (14)</option>
              <option value="indices">Global Indices (16)</option>
              <option value="crypto">Digital Assets (20)</option>
              <option value="all_global">All Global (112)</option>
            </select>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(120px, 1fr))", gap: 8 }}>
            {(heatmap?.tiles ?? []).slice(0, 12).map((t: any) => (
              <div
                key={t.symbol}
                className="cy-card-elevated cy-tabular"
                style={{
                  padding: 10,
                  borderColor: t.change_pct >= 0 ? "rgba(34,197,94,0.4)" : "rgba(239,68,68,0.4)",
                  background: t.change_pct >= 0 ? "rgba(22,163,74,0.12)" : "rgba(239,68,68,0.12)",
                }}
              >
                <div style={{ fontWeight: 700, fontSize: 13 }}>{t.symbol}</div>
                <div style={{ fontSize: 12, color: t.change_pct >= 0 ? "#4ade80" : "#f87171", fontWeight: 700 }}>
                  {t.change_pct >= 0 ? "+" : ""}{t.change_pct}%
                </div>
                <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>
                  Sp: {t.spread_pips}p
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* D. Correlation Observatory & E. Liquidity Watch */}
      <div className="cy-grid-2" style={{ marginBottom: 16 }}>
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Correlation Observatory (Rolling Pearson)</h3>
          {(corr?.high_correlation_pairs?.length ?? 0) === 0 ? (
            <p style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>No high correlation pairs (|r| ≥ 0.75) in active window.</p>
          ) : (
            <div style={{ display: "grid", gap: 8 }}>
              {corr.high_correlation_pairs.map((hp: any) => (
                <div key={`${hp.pair_a}-${hp.pair_b}`} className="cy-card-elevated cy-tabular" style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                  <span><strong>{hp.pair_a}</strong> ↔ <strong>{hp.pair_b}</strong></span>
                  <span className={`cy-badge ${hp.correlation > 0 ? "cy-badge-cyan" : "cy-badge-amber"}`}>
                    r = {hp.correlation > 0 ? "+" : ""}{hp.correlation}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="cy-card">
          <h3 style={{ margin: "0 0 6px", fontSize: 15 }}>Liquidity & Spread Watch</h3>
          <p style={{ margin: "0 0 10px", fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
            {liq?.volume_disclosure}
          </p>
          <div className="cy-table-wrap">
            <table className="cy-table cy-tabular">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Spread</th>
                  <th>Status</th>
                  <th>Broker Tick Count</th>
                </tr>
              </thead>
              <tbody>
                {(liq?.instruments ?? []).slice(0, 7).map((l: any) => (
                  <tr key={l.symbol}>
                    <td style={{ fontWeight: 700 }}>{l.symbol}</td>
                    <td>{l.spread_pips}p</td>
                    <td>
                      <span className={`cy-badge ${l.liquidity_condition === "deteriorated" ? "cy-badge-red" : "cy-badge-green"}`}>
                        {l.liquidity_condition}
                      </span>
                    </td>
                    <td>{l.broker_tick_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Complete 112-Instrument Global Universe (Filtered natural page flow — ZERO nested scroll trap!) */}
      <div className="cy-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>
            Global Multi-Asset Instrument Registry ({inst?.coverage?.global_instruments_total ?? inst?.count ?? 112} Registered ·{" "}
            {inst?.coverage?.broker_available_total ?? inst?.coverage?.broker_available_forex ?? 0} Available)
          </h3>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            {["all", "major", "minor", "exotic", "commodities", "indices", "digital_assets"].map((cat) => (
              <button
                key={cat}
                type="button"
                className={`cy-btn ${catFilter === cat ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "5px 10px", fontSize: 11.5, textTransform: "capitalize" }}
                onClick={() => setCatFilter(cat)}
              >
                {cat.replace("_", " ")}
              </button>
            ))}
            <input
              className="cy-input"
              style={{ width: 150, padding: "5px 9px", fontSize: 12 }}
              placeholder="Search instrument..."
              value={pairSearch}
              onChange={(e) => setPairSearch(e.target.value)}
            />
          </div>
        </div>
        <div className="cy-table-wrap">
          <table className="cy-table cy-tabular">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Broker Symbol</th>
                <th>Class / Category</th>
                <th>Spread</th>
                <th>Available</th>
                <th>Enabled</th>
              </tr>
            </thead>
            <tbody>
              {(inst?.instruments ?? [])
                .filter(
                  (item: any) =>
                    (catFilter === "all" ||
                      item.forex_category === catFilter ||
                      item.asset_class === catFilter) &&
                    (!pairSearch.trim() ||
                      item.canonical_symbol.toLowerCase().includes(pairSearch.trim().toLowerCase())),
                )
                .map((item: any) => (
                <tr key={item.canonical_symbol}>
                  <td style={{ fontWeight: 700 }}>{item.canonical_symbol}</td>
                  <td style={{ color: "var(--cy-text-secondary)" }}>{item.broker_symbol ?? "—"}</td>
                  <td>
                    <span className="cy-badge cy-badge-neutral">
                      {item.forex_category !== "non_forex" ? item.forex_category : item.asset_class}
                    </span>
                  </td>
                  <td>{Number(item.typical_spread_pips).toFixed(1)}p</td>
                  <td>
                    <span className={`cy-badge ${item.broker_available ? "cy-badge-green" : "cy-badge-red"}`}>
                      {item.broker_available ? "Available" : "Unavailable"}
                    </span>
                  </td>
                  <td>
                    <button
                      type="button"
                      className={`cy-btn ${item.enabled ? "cy-btn-primary" : "cy-btn-secondary"}`}
                      style={{ padding: "4px 10px", fontSize: 11.5 }}
                      onClick={async () => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.toggleInstrument(token, activeWorkspace.id, item.canonical_symbol, !item.enabled);
                        await load();
                      }}
                    >
                      {item.enabled ? "Enabled" : "Disabled"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
        </>
      )}
    </AppShell>
  );
}
