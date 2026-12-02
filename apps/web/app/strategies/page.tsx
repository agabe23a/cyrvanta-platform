"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { FlaskConical, Trophy } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function StrategiesPage() {
  const { token, activeWorkspace } = useAuth();
  const [strategies, setStrategies] = useState<any[]>([]);
  const [arena, setArena] = useState<any>(null);
  const [capital, setCapital] = useState(10000);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    const res = await cyrvantaApi.strategies(token, activeWorkspace.id);
    setStrategies(res.strategies ?? []);
  }, [token, activeWorkspace]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  async function runArena() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    try {
      const res = await cyrvantaApi.runArena(token, activeWorkspace.id, {
        symbol: "EURUSD",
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
      title="6 Core Strategies & Competition Arena"
      subtitle="All 6 institutional strategy families evaluated on identical out-of-sample data & realistic trading costs"
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className="cy-badge cy-badge-cyan">{strategies.length} Registered Engines</span>
          <span className="cy-badge cy-badge-green">6-Way Arena Ready</span>
        </div>
        <Link href="/simulation" className="cy-btn cy-btn-secondary" style={{ padding: "7px 12px", fontSize: 12.5 }}>
          <FlaskConical size={14} /> Open Market Simulation Lab →
        </Link>
      </div>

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
                  <code>{s.strategy_id}</code> · v{s.version} · {s.entry_timeframe}/{s.context_timeframe} ·{" "}
                  {s.supported_symbols.length} pair(s)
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

      {/* Strategy Competition Arena */}
      <div className="cy-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
          <div>
            <h3 style={{ margin: 0, fontSize: 16, display: "flex", alignItems: "center", gap: 7 }}>
              <Trophy size={16} color="#00D5EB" /> 6-Way Strategy Competition Arena
            </h3>
            <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Competes Trend Following, Mean Reversion, Volatility Breakout, MACD Momentum, EMA Scalping & Smart-Money Structure on identical data & cost drag.
            </p>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <label style={{ fontSize: 12 }}>Capital ($):</label>
            <input className="cy-input" type="number" min={10} style={{ width: 96, padding: 7 }} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
            <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runArena}>
              {busy ? "Running Arena..." : "Run OOS Competition"}
            </button>
          </div>
        </div>

        {arena && (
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
                  <th>OOS Profit Factor</th>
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
    </AppShell>
  );
}
