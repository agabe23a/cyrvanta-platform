"use client";

import React, { useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function SimulationLabPage() {
  const { token, activeWorkspace } = useAuth();
  const [strategyId, setStrategyId] = useState("eurusd_trend_following");
  const [capital, setCapital] = useState(1000);
  const [riskPct, setRiskPct] = useState(1.0);
  const [report, setReport] = useState<any>(null);
  const [frameIdx, setFrameIdx] = useState(0);
  const [busy, setBusy] = useState(false);

  async function runLab() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    try {
      const res = await cyrvantaApi.runSimulation(token, activeWorkspace.id, {
        strategy_id: strategyId,
        symbol: "EURUSD",
        num_bars: 1800,
        initial_capital_usd: Number(capital),
        base_risk_pct: Number(riskPct),
      });
      setReport(res);
      setFrameIdx(0);
    } finally {
      setBusy(false);
    }
  }

  const timeline: any[] = report?.replay_timeline ?? [];
  const activeFrame = timeline[frameIdx];

  return (
    <AppShell
      title="Market Simulation Laboratory"
      subtitle="Causal historical replay timeline, sizing/cost scenarios & volatility shock stress testing"
    >
      <div className="cy-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 10, alignItems: "end" }}>
          <div>
            <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Strategy</label>
            <select className="cy-select" value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
              <option value="eurusd_trend_following">1. EUR/USD Trend Following (M15/H4)</option>
              <option value="mean_reversion">2. Bollinger + RSI Mean Reversion</option>
              <option value="breakout_strategy">3. Donchian Volatility Breakout</option>
              <option value="macd_momentum">4. MACD + EMA50 Momentum</option>
              <option value="ema_scalping">5. EMA 5/13/34 Ribbon Scalping</option>
              <option value="smc_structure_pullback">6. Smart-Money Structure (BOS + Fib)</option>
            </select>
          </div>
          <div>
            <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Capital ($10+)</label>
            <input className="cy-input" type="number" min={10} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
          </div>
          <div>
            <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Base Risk %</label>
            <input className="cy-input" type="number" step={0.25} min={0.25} max={5} value={riskPct} onChange={(e) => setRiskPct(Number(e.target.value))} />
          </div>
          <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runLab}>
            {busy ? "Simulating..." : "Run Stress & Replay Lab"}
          </button>
        </div>
      </div>

      {report && (
        <>
          <div className="cy-card" style={{ marginBottom: 16 }}>
            <h3 style={{ margin: "0 0 8px", fontSize: 15 }}>Scenario & Stress Test Matrix</h3>
            <p style={{ margin: "0 0 12px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
              {report.look_ahead_protection}
            </p>
            <div className="cy-table-wrap">
              <table className="cy-table cy-tabular">
                <thead>
                  <tr>
                    <th>Scenario</th>
                    <th>Description</th>
                    <th>Trades</th>
                    <th>Win Rate</th>
                    <th>Profit Factor</th>
                    <th>Net P/L</th>
                    <th>Max DD</th>
                    <th>Cost Drag</th>
                  </tr>
                </thead>
                <tbody>
                  {report.scenarios.map((sc: any) => (
                    <tr key={sc.scenario_name}>
                      <td style={{ fontWeight: 700, color: "#00D5EB" }}>{sc.scenario_name}</td>
                      <td style={{ color: "var(--cy-text-secondary)" }}>{sc.description}</td>
                      <td>{sc.summary.total_trades}</td>
                      <td>{sc.summary.win_rate_pct}%</td>
                      <td>{sc.summary.profit_factor}</td>
                      <td style={{ color: sc.summary.net_pnl_usd >= 0 ? "#4ade80" : "#f87171", fontWeight: 700 }}>
                        ${sc.summary.net_pnl_usd}
                      </td>
                      <td>{sc.summary.max_drawdown_pct}%</td>
                      <td>${sc.summary.total_cost_drag_usd}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>
              Visual Trade-Replay Timeline ({timeline.length} Causal Event Frames)
            </h3>
            {timeline.length === 0 ? (
              <p style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>No trade events generated in this scenario.</p>
            ) : (
              <div>
                <input
                  type="range"
                  min={0}
                  max={timeline.length - 1}
                  value={frameIdx}
                  onChange={(e) => setFrameIdx(Number(e.target.value))}
                  style={{ width: "100%", accentColor: "#00D5EB" }}
                />
                {activeFrame && (
                  <div className="cy-card-elevated cy-tabular" style={{ marginTop: 12, fontSize: 13, display: "grid", gap: 6 }}>
                    <div style={{ display: "flex", justifyContent: "space-between" }}>
                      <span className="cy-badge cy-badge-cyan">
                        Frame {frameIdx + 1} / {timeline.length} · {activeFrame.event_type}
                      </span>
                      <span>{activeFrame.timestamp?.slice(0, 19).replace("T", " ")} UTC</span>
                    </div>
                    <div>
                      Price: <strong>{activeFrame.close_price}</strong> · Running Equity:{" "}
                      <strong style={{ color: "#4ade80" }}>${activeFrame.equity_usd}</strong>
                    </div>
                    <pre style={{ margin: 0, fontSize: 11.5, color: "#CBD5E1", overflowX: "auto" }}>
                      {JSON.stringify(activeFrame.details, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
