"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { FlaskConical, Trophy, Sliders } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function StrategiesPage() {
  const { token, activeWorkspace } = useAuth();
  const [strategies, setStrategies] = useState<any[]>([]);
  const [metaAlloc, setMetaAlloc] = useState<any>(null);
  const [metaSymbol, setMetaSymbol] = useState("EURUSD");
  const [arena, setArena] = useState<any>(null);
  const [capital, setCapital] = useState(10000);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [res, meta] = await Promise.all([
        cyrvantaApi.strategies(token, activeWorkspace.id),
        cyrvantaApi.metaAllocation(token, activeWorkspace.id, metaSymbol),
      ]);
      setStrategies(res.strategies ?? []);
      setMetaAlloc(meta);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace, metaSymbol]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  async function runArena() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    try {
      const res = await cyrvantaApi.runArena(token, activeWorkspace.id, {
        symbol: metaSymbol,
        num_bars: 1800,
        initial_capital_usd: Number(capital),
      });
      setArena(res);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell
      title="6 Core Strategies, Regime Meta-Allocator & Arena"
      subtitle="Dynamic regime-adaptive capital weights + 6-way out-of-sample Competition Arena"
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className="cy-badge cy-badge-cyan">{strategies.length} Registered Engines</span>
          <span className="cy-badge cy-badge-green">6-Way Arena Ready</span>
        </div>
        <Link href="/simulation" className="cy-btn cy-btn-secondary" style={{ padding: "7px 12px", fontSize: 12.5 }}>
          <FlaskConical size={14} /> Monte Carlo & Walk-Forward Lab →
        </Link>
      </div>

      {loading && strategies.length === 0 ? (
        <div className="cy-card"><CyrvantaLoader label="Loading 6 causal strategies & computing live Regime-Adaptive Meta-Allocator..." /></div>
      ) : (
        <>
          {/* Innovative Feature #2: Regime-Adaptive Meta-Allocator */}
          {metaAlloc && (
            <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.35)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                    <Sliders size={15} color="#00D5EB" /> Regime-Adaptive Meta-Allocator ({metaAlloc.symbol})
                  </h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
                    Detected Regime: <strong style={{ color: "#38E8FF" }}>{metaAlloc.market_regime}</strong> · H4 ADX{" "}
                    <strong>{metaAlloc.h4_adx}</strong> · Volatility: <strong>{metaAlloc.volatility_regime}</strong> · Risk Multiplier:{" "}
                    <strong>{metaAlloc.portfolio_risk_multiplier}×</strong>
                  </div>
                </div>
                <select className="cy-select" style={{ width: 130 }} value={metaSymbol} onChange={(e) => setMetaSymbol(e.target.value)}>
                  {["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "GBPJPY"].map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
              </div>

              <div className="cy-grid-3" style={{ gap: 10 }}>
                {(metaAlloc.allocations ?? []).map((a: any) => (
                  <div key={a.strategy_id} className="cy-card-elevated" style={{ fontSize: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 5 }}>
                      <strong>{a.display_name}</strong>
                      <span className={`cy-badge ${a.regime_fit === "optimal" ? "cy-badge-green" : a.regime_fit === "neutral" ? "cy-badge-cyan" : "cy-badge-amber"}`}>
                        {a.weight_pct}%
                      </span>
                    </div>
                    <div style={{ height: 6, background: "#08182e", borderRadius: 999, overflow: "hidden", marginBottom: 6 }}>
                      <div
                        style={{
                          width: `${Math.min(100, a.weight_pct * 2.5)}%`,
                          height: "100%",
                          background: a.regime_fit === "optimal" ? "#22C55E" : a.regime_fit === "neutral" ? "#00D5EB" : "#F59E0B",
                        }}
                      />
                    </div>
                    <div style={{ color: "var(--cy-text-secondary)", fontSize: 11 }}>{a.rationale}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 6 Core Strategy Cards */}
          <div className="cy-grid-2" style={{ marginBottom: 16 }}>
            {strategies.map((s) => (
              <div key={s.strategy_id} className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8 }}>
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <h3 style={{ margin: 0, fontSize: 15 }}>{s.display_name || s.strategy_id}</h3>
                      {s.category && <span className="cy-badge cy-badge-neutral">{s.category}</span>}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
                      <code>{s.strategy_id}</code> · v{s.version} · {s.entry_timeframe}/{s.context_timeframe} · {s.supported_symbols.length} pair(s)
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`cy-btn ${s.enabled ? "cy-btn-primary" : "cy-btn-secondary"}`}
                    style={{ padding: "6px 12px", fontSize: 12 }}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      await cyrvantaApi.toggleStrategy(token, activeWorkspace.id, s.strategy_id, !s.enabled);
                      await load();
                    }}
                  >
                    {s.enabled ? "Active" : "Paused"}
                  </button>
                </div>
                <p style={{ margin: "10px 0 0", fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>{s.description}</p>
              </div>
            ))}
          </div>

          {/* 6-Way Strategy Competition Arena */}
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 16, display: "flex", alignItems: "center", gap: 7 }}>
                  <Trophy size={16} color="#00D5EB" /> 6-Way Strategy Competition Arena
                </h3>
                <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
                  Competes all 6 strategies on identical out-of-sample data, spread, commission & slippage drag.
                </p>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <label style={{ fontSize: 12 }}>Capital ($):</label>
                <input className="cy-input" type="number" min={10} style={{ width: 96, padding: 7 }} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
                <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runArena}>
                  {busy ? "Competing All 6 Strategies..." : "Run 6-Way Arena"}
                </button>
              </div>
            </div>

            {busy && <CyrvantaLoader compact label="Running 6-way out-of-sample competition with cost drag..." />}

            {!busy && arena && (
              <div className="cy-table-wrap">
                <table className="cy-table cy-tabular">
                  <thead>
                    <tr>
                      <th>Rank</th>
                      <th>Strategy</th>
                      <th>Risk Score</th>
                      <th>IS Return</th>
                      <th>OOS Return</th>
                      <th>OOS Win Rate</th>
                      <th>OOS PF</th>
                      <th>OOS Max DD</th>
                      <th>Cost Drag</th>
                      <th>Alloc %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {arena.entries.map((e: any) => (
                      <tr key={e.strategy_id}>
                        <td style={{ fontWeight: 800, color: "#00D5EB" }}>#{e.rank}</td>
                        <td style={{ fontWeight: 700 }}>{e.strategy_id}</td>
                        <td>{e.composite_risk_score}</td>
                        <td>{e.in_sample.total_return_pct}%</td>
                        <td style={{ color: e.out_of_sample.total_return_pct >= 0 ? "#4ade80" : "#f87171", fontWeight: 700 }}>
                          {e.out_of_sample.total_return_pct}%
                        </td>
                        <td>{e.out_of_sample.win_rate_pct}%</td>
                        <td>{e.out_of_sample.profit_factor}</td>
                        <td>{e.out_of_sample.max_drawdown_pct}%</td>
                        <td>${e.out_of_sample.total_cost_drag_usd}</td>
                        <td>{e.recommended_allocation_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
