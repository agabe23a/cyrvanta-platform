"use client";

import React, { useState } from "react";
import { ShieldAlert, Layers, FlaskConical } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import {
  CyrvantaCardSkeleton,
  CyrvantaChartSkeleton,
  CyrvantaTableSkeleton,
} from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useUrlParam } from "@/hooks/useUrlParam";

const LAB_MODES = ["monte_carlo", "walk_forward", "historical_5y", "stress_lab", "tick_replay"] as const;
type LabMode = (typeof LAB_MODES)[number];

const STRATEGIES = [
  { id: "eurusd_trend_following", label: "1. EUR/USD Trend Following (M15/H4)" },
  { id: "mean_reversion", label: "2. Bollinger + RSI Mean Reversion" },
  { id: "breakout_strategy", label: "3. Donchian Volatility Breakout" },
  { id: "macd_momentum", label: "4. MACD + EMA50 Momentum" },
  { id: "ema_scalping", label: "5. EMA 5/13/34 Ribbon Scalping" },
  { id: "smc_structure_pullback", label: "6. Smart-Money Structure (BOS + Fib)" },
  { id: "smc_orderblock_liquidity", label: "7. Smart-Money Order Blocks & Liquidity" },
  { id: "news_fundamental_catalyst", label: "8. Macro News & Central-Bank Catalyst" },
];

const SIM_SYMBOLS = [
  "EURUSD",
  "GBPUSD",
  "USDJPY",
  "AUDUSD",
  "EURJPY",
  "GBPJPY",
  "XAUUSD",
  "US100",
  "US500",
  "USOIL",
  "BTCUSD",
  "ETHUSD",
];

export default function SimulationLabPage() {
  const { token, activeWorkspace } = useAuth();
  const [mode, setMode] = useUrlParam<LabMode>("mode", "monte_carlo", LAB_MODES);
  const [strategyId, setStrategyId] = useState("eurusd_trend_following");
  const [simSymbol, setSimSymbol] = useState("EURUSD");
  const [capital, setCapital] = useState(10000);
  const [riskPct, setRiskPct] = useState(1.0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Monte Carlo Prop-Firm Survival state
  const [dailyLossLimit, setDailyLossLimit] = useState(5.0);
  const [maxDdLimit, setMaxDdLimit] = useState(10.0);
  const [profitTarget, setProfitTarget] = useState(8.0);
  const [trailingDd, setTrailingDd] = useState(true);
  const [numSims, setNumSims] = useState(1000);
  const [mcReport, setMcReport] = useState<any>(null);

  // Walk-Forward + Broker CSV state
  const [wfFolds, setWfFolds] = useState(3);
  const [csvText, setCsvText] = useState("");
  const [wfReport, setWfReport] = useState<any>(null);

  // Stress & Replay Lab state
  const [dataSource, setDataSource] = useState<"auto" | "broker_or_live" | "synthetic_reference">("auto");
  const [stressReport, setStressReport] = useState<any>(null);
  const [frameIdx, setFrameIdx] = useState(0);

  // Tick-Level Variable-Spread Replay state
  const [tickCsv, setTickCsv] = useState("");
  const [tickReport, setTickReport] = useState<any>(null);

  // 5-Year Historical Execution state
  const [histTimeframe, setHistTimeframe] = useState<"H1" | "M15">("H1");
  const [histYears, setHistYears] = useState(5);
  const [histCsv, setHistCsv] = useState("");
  const [histReport, setHistReport] = useState<any>(null);

  async function runHistorical5Year() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    setError(null);
    try {
      const res = await cyrvantaApi.runHistorical5Y(token, activeWorkspace.id, {
        strategy_id: strategyId,
        symbol: simSymbol,
        timeframe: histTimeframe,
        years: Number(histYears),
        initial_capital_usd: Number(capital),
        spread_pips: 1.0,
        commission_per_lot_usd: 7.0,
        slippage_pips: 0.3,
        csv_content: histCsv.trim() || null,
        data_source: histCsv.trim() ? "csv" : "synthetic_benchmark",
      });
      setHistReport(res.report);
    } catch (e: any) {
      setError(e?.message || "5-Year historical execution failed.");
    } finally {
      setBusy(false);
    }
  }

  function loadSampleTickCsv() {
    const lines = ["timestamp,bid,ask"];
    const base = new Date("2026-12-01T12:00:00Z").getTime();
    let px = 1.0865;
    for (let i = 0; i < 60; i++) {
      px += Math.sin(i * 0.35) * 0.00018 + (i % 7 === 0 ? 0.00012 : -0.00004);
      const spread = i === 25 ? 0.00042 : 0.00009 + (i % 4) * 0.00002;
      const ts = new Date(base + i * 30000).toISOString();
      lines.push(`${ts},${px.toFixed(5)},${(px + spread).toFixed(5)}`);
    }
    setTickCsv(lines.join("\n"));
  }

  async function runTickReplay() {
    if (!token || !activeWorkspace || !tickCsv.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await cyrvantaApi.runTickReplay(token, activeWorkspace.id, {
        symbol: simSymbol,
        timeframe: "M15",
        csv_content: tickCsv,
      });
      setTickReport(res.report);
    } catch (e: any) {
      setError(e?.message || "Tick replay parsing failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runMonteCarlo() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    setError(null);
    try {
      setMcReport(
        await cyrvantaApi.runMonteCarlo(token, activeWorkspace.id, {
          strategy_id: strategyId,
          symbol: simSymbol,
          initial_capital_usd: Number(capital),
          daily_loss_limit_pct: Number(dailyLossLimit),
          max_drawdown_limit_pct: Number(maxDdLimit),
          profit_target_pct: Number(profitTarget),
          trailing_drawdown: trailingDd,
          num_simulations: Number(numSims),
          risk_per_trade_pct: Number(riskPct),
        }),
      );
    } catch (e: any) {
      setError(e?.message || "Monte Carlo simulation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runWalkForward() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    setError(null);
    try {
      setWfReport(
        await cyrvantaApi.runWalkForward(token, activeWorkspace.id, {
          strategy_id: strategyId,
          symbol: simSymbol,
          folds: Number(wfFolds),
          initial_capital_usd: Number(capital),
          csv_content: csvText.trim() || null,
        }),
      );
    } catch (e: any) {
      setError(e?.message || "Walk-Forward validation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function runStressLab() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    setError(null);
    try {
      setStressReport(
        await cyrvantaApi.runSimulation(token, activeWorkspace.id, {
          strategy_id: strategyId,
          symbol: simSymbol,
          num_bars: 1800,
          initial_capital_usd: Number(capital),
          base_risk_pct: Number(riskPct),
          data_source: dataSource,
        }),
      );
      setFrameIdx(0);
    } catch (e: any) {
      setError(e?.message || "Stress Lab failed.");
    } finally {
      setBusy(false);
    }
  }

  const timeline: any[] = stressReport?.replay_timeline ?? [];
  const activeFrame = timeline[frameIdx];

  return (
    <AppShell
      title="Quantitative Simulation & Prop-Firm Survival Lab"
      subtitle="Monte Carlo Drawdown Survival, Multi-Fold Walk-Forward + Broker CSV Importer & Causal Trade Replay"
    >
      {/* Mode Switcher Tabs (URL-Synced) */}
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
        <button
          type="button"
          className={`cy-btn ${mode === "monte_carlo" ? "cy-btn-primary" : "cy-btn-secondary"}`}
          onClick={() => setMode("monte_carlo")}
        >
          <ShieldAlert size={14} /> Prop-Firm Monte Carlo Survival
        </button>
        <button
          type="button"
          className={`cy-btn ${mode === "walk_forward" ? "cy-btn-primary" : "cy-btn-secondary"}`}
          onClick={() => setMode("walk_forward")}
        >
          <Layers size={14} /> Multi-Fold Walk-Forward & CSV Import
        </button>
        <button
          type="button"
          className={`cy-btn ${mode === "historical_5y" ? "cy-btn-primary" : "cy-btn-secondary"}`}
          onClick={() => setMode("historical_5y")}
        >
          <Layers size={14} /> 5-Year Historical Execution
        </button>
        <button
          type="button"
          className={`cy-btn ${mode === "stress_lab" ? "cy-btn-primary" : "cy-btn-secondary"}`}
          onClick={() => setMode("stress_lab")}
        >
          <FlaskConical size={14} /> Stress Scenarios &amp; Replay Timeline
        </button>
        <button
          type="button"
          className={`cy-btn ${mode === "tick_replay" ? "cy-btn-primary" : "cy-btn-secondary"}`}
          onClick={() => setMode("tick_replay")}
        >
          Tick-Level Variable Spread
        </button>
      </div>

      {error && (
        <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "#EF4444", color: "#FCA5A5", fontSize: 13 }}>
          {error}
        </div>
      )}

      {/* MODE 1: PROP-FIRM MONTE CARLO SURVIVAL SIMULATOR */}
      {mode === "monte_carlo" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="cy-card">
            <h3 style={{ margin: "0 0 6px", fontSize: 15.5 }}>Will This Strategy Survive Your Drawdown Limits?</h3>
            <p style={{ margin: "0 0 14px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Runs bootstrap trade-sequence permutations with slippage stress against exact Prop-Firm or personal equity rules ($10 – $200K).
            </p>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(155px, 1fr))", gap: 10, alignItems: "end" }}>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Strategy</label>
                <select className="cy-select" value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
                  {STRATEGIES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Instrument</label>
                <select className="cy-select" value={simSymbol} onChange={(e) => setSimSymbol(e.target.value)}>
                  {SIM_SYMBOLS.map((sym) => <option key={sym} value={sym}>{sym}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Account Size ($10+)</label>
                <input className="cy-input cy-tabular" type="number" min={10} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Daily Loss Cap (%)</label>
                <input className="cy-input cy-tabular" type="number" step={0.5} value={dailyLossLimit} onChange={(e) => setDailyLossLimit(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Max Drawdown (%)</label>
                <input className="cy-input cy-tabular" type="number" step={1} value={maxDdLimit} onChange={(e) => setMaxDdLimit(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Profit Target (%)</label>
                <input className="cy-input cy-tabular" type="number" step={1} value={profitTarget} onChange={(e) => setProfitTarget(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Paths (100–2500)</label>
                <input className="cy-input cy-tabular" type="number" min={100} max={2500} step={100} value={numSims} onChange={(e) => setNumSims(Number(e.target.value))} />
              </div>
              <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12 }}>
                <input type="checkbox" checked={trailingDd} onChange={(e) => setTrailingDd(e.target.checked)} />
                Trailing HWM DD
              </label>
              <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runMonteCarlo}>
                {busy ? "Simulating Paths..." : "Run Survival Monte Carlo"}
              </button>
            </div>
          </div>

          {busy && (
            <div style={{ display: "grid", gap: 12 }}>
              <CyrvantaCardSkeleton count={4} />
              <CyrvantaChartSkeleton height={240} />
            </div>
          )}

          {!busy && mcReport && (
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 14 }}>
                <h3 style={{ margin: 0, fontSize: 15.5 }}>Survival Verdict: {mcReport.survival_verdict}</h3>
                <span className="cy-badge cy-badge-neutral">Basis: {mcReport.data_basis}</span>
              </div>
              <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 16 }}>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>PASS PROBABILITY</div>
                  <div style={{ fontSize: 24, fontWeight: 800, color: "#4ADE80" }}>{mcReport.pass_probability_pct}%</div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>BREACH / BLOWUP RISK</div>
                  <div style={{ fontSize: 24, fontWeight: 800, color: "#F87171" }}>{mcReport.breach_probability_pct}%</div>
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                    Daily {mcReport.daily_breach_pct}% · MaxDD {mcReport.max_dd_breach_pct}%
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>MEDIAN FINAL EQUITY</div>
                  <div style={{ fontSize: 22, fontWeight: 800, color: "#00D5EB" }}>${mcReport.median_final_equity_usd.toLocaleString()}</div>
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                    P5 ${mcReport.p5_final_equity_usd.toLocaleString()} · P95 ${mcReport.p95_final_equity_usd.toLocaleString()}
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>WORST SIMULATED DD</div>
                  <div style={{ fontSize: 24, fontWeight: 800, color: "#FBBF24" }}>{mcReport.worst_simulated_drawdown_pct}%</div>
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Median DD {mcReport.median_max_drawdown_pct}%</div>
                </div>
              </div>

              <div className="cy-table-wrap">
                <table className="cy-table cy-tabular">
                  <thead>
                    <tr>
                      <th>Trade Step</th>
                      <th>5th Percentile (Tail Risk)</th>
                      <th>50th Percentile (Median)</th>
                      <th>95th Percentile (Upside)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(mcReport.equity_fan ?? []).map((pt: any) => (
                      <tr key={pt.trade_step}>
                        <td>Trade #{pt.trade_step}</td>
                        <td style={{ color: "#FCA5A5" }}>${pt.p5_equity.toLocaleString()}</td>
                        <td style={{ fontWeight: 700, color: "#00D5EB" }}>${pt.p50_equity.toLocaleString()}</td>
                        <td style={{ color: "#86EFAC" }}>${pt.p95_equity.toLocaleString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODE 2: MULTI-FOLD WALK-FORWARD + BROKER CSV IMPORTER */}
      {mode === "walk_forward" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="cy-card">
            <h3 style={{ margin: "0 0 6px", fontSize: 15.5 }}>Rolling Walk-Forward Validator & Broker CSV OHLCV Importer</h3>
            <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Paste real MT5 / Dukascopy / TradingView M15 OHLCV CSV (columns: <code>timestamp,open,high,low,close,volume</code>) or leave blank to run multi-fold rolling validation on reference bars with overnight swap drag.
            </p>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 10, marginBottom: 10, alignItems: "end" }}>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Strategy</label>
                <select className="cy-select" value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
                  {STRATEGIES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Instrument</label>
                <select className="cy-select" value={simSymbol} onChange={(e) => setSimSymbol(e.target.value)}>
                  {SIM_SYMBOLS.map((sym) => <option key={sym} value={sym}>{sym}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Walk-Forward Folds (2–6)</label>
                <input className="cy-input" type="number" min={2} max={6} value={wfFolds} onChange={(e) => setWfFolds(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Capital ($10+)</label>
                <input className="cy-input" type="number" min={10} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
              </div>
              <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runWalkForward}>
                {busy ? "Evaluating Folds..." : "Run Walk-Forward Validation"}
              </button>
            </div>
            <textarea
              className="cy-input"
              rows={3}
              placeholder="Optional: paste real broker OHLCV CSV rows (200+ bars: timestamp,open,high,low,close,volume)..."
              value={csvText}
              onChange={(e) => setCsvText(e.target.value)}
            />
          </div>

          {busy && <CyrvantaTableSkeleton rows={5} />}

          {!busy && wfReport && (
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
                <h3 style={{ margin: 0, fontSize: 15.5 }}>
                  Walk-Forward Efficiency: {wfReport.walk_forward_efficiency_ratio} · Overfitting Risk:{" "}
                  <span style={{ color: wfReport.overfitting_risk === "low" ? "#4ADE80" : "#FBBF24", textTransform: "uppercase" }}>
                    {wfReport.overfitting_risk}
                  </span>
                </h3>
                <span className="cy-badge cy-badge-cyan">{wfReport.data_source} ({wfReport.total_bars} bars)</span>
              </div>
              <div className="cy-table-wrap">
                <table className="cy-table cy-tabular">
                  <thead>
                    <tr>
                      <th>Fold</th>
                      <th>Train / Test Bars</th>
                      <th>IS Return</th>
                      <th>OOS Return</th>
                      <th>OOS Trades</th>
                      <th>OOS Max DD</th>
                      <th>Swap Drag</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(wfReport.folds ?? []).map((f: any) => (
                      <tr key={f.fold_index}>
                        <td style={{ fontWeight: 700 }}>Fold #{f.fold_index}</td>
                        <td>{f.train_bars} / {f.test_bars}</td>
                        <td>{f.in_sample.total_return_pct}%</td>
                        <td style={{ color: f.out_of_sample.total_return_pct >= 0 ? "#4ADE80" : "#F87171", fontWeight: 700 }}>
                          {f.out_of_sample.total_return_pct}%
                        </td>
                        <td>{f.out_of_sample.total_trades}</td>
                        <td>{f.out_of_sample.max_drawdown_pct}%</td>
                        <td style={{ color: "#FBBF24" }}>${f.estimated_swap_drag_usd}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* MODE 3: 4-SCENARIO STRESS LAB & CAUSAL REPLAY */}
      {mode === "stress_lab" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="cy-card">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 10, alignItems: "end" }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Strategy</label>
                <select className="cy-select" value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
                  {STRATEGIES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Instrument</label>
                <select className="cy-select" value={simSymbol} onChange={(e) => setSimSymbol(e.target.value)}>
                  {SIM_SYMBOLS.map((sym) => <option key={sym} value={sym}>{sym}</option>)}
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
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Candle Data</label>
                <select className="cy-select" value={dataSource} onChange={(e) => setDataSource(e.target.value as any)}>
                  <option value="auto">Auto (Real -&gt; Synth)</option>
                  <option value="broker_or_live">Real Market Only</option>
                  <option value="synthetic_reference">Synthetic Reference</option>
                </select>
              </div>
              <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runStressLab}>
                {busy ? "Simulating..." : "Run 4-Scenario Stress Lab"}
              </button>
            </div>
          </div>

          {busy && <CyrvantaChartSkeleton height={280} />}

          {!busy && stressReport && (
            <>
              <div className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
                  <h3 style={{ margin: 0, fontSize: 15 }}>Scenario &amp; Stress Test Matrix</h3>
                  <span className={`cy-badge ${stressReport.is_synthetic_data ? "cy-badge-amber" : "cy-badge-green"}`}>
                    Candle Source: {stressReport.candle_source || "synthetic_reference"} ({stressReport.bars_count ?? 1800} bars)
                  </span>
                </div>
                <div className="cy-table-wrap">
                  <table className="cy-table cy-tabular">
                    <thead>
                      <tr>
                        <th>Scenario</th>
                        <th>Trades</th>
                        <th>Win Rate</th>
                        <th>Profit Factor</th>
                        <th>Net P/L</th>
                        <th>Max DD</th>
                        <th>Cost Drag</th>
                      </tr>
                    </thead>
                    <tbody>
                      {stressReport.scenarios.map((sc: any) => (
                        <tr key={sc.scenario_name}>
                          <td style={{ fontWeight: 700, color: "#00D5EB" }}>{sc.scenario_name}</td>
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
                  <p style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>No trade events generated.</p>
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
                      <div className="cy-card-elevated cy-tabular" style={{ marginTop: 12, fontSize: 13 }}>
                        <strong>Frame {frameIdx + 1}/{timeline.length} · {activeFrame.event_type}</strong> — Price {activeFrame.close_price} · Equity ${activeFrame.equity_usd}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* MODE 3B: 5-YEAR HISTORICAL EXECUTION */}
      {mode === "historical_5y" && (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="cy-card">
            <h3 style={{ margin: "0 0 6px", fontSize: 16 }}>5-Year Multi-Regime Historical Execution Engine</h3>
            <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Upload a real 5-year MT5 History Center CSV/TSV export (up to 125,000 bars) or benchmark on 5 years of
              deterministic multi-regime bars with Year-by-Year and UTC Session attribution.
            </p>
            <div className="cy-grid-4" style={{ marginBottom: 12 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>Strategy</label>
                <select className="cy-select" value={strategyId} onChange={(e) => setStrategyId(e.target.value)}>
                  {STRATEGIES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>Symbol</label>
                <select className="cy-select" value={simSymbol} onChange={(e) => setSimSymbol(e.target.value)}>
                  {SIM_SYMBOLS.map((sym) => <option key={sym} value={sym}>{sym}</option>)}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>Timeframe</label>
                <select className="cy-select" value={histTimeframe} onChange={(e) => setHistTimeframe(e.target.value as "H1" | "M15")}>
                  <option value="H1">H1 (5y ≈ 31,200 bars)</option>
                  <option value="M15">M15 (5y Scalping)</option>
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>Years (Benchmark)</label>
                <input className="cy-input cy-tabular" type="number" min={1} max={10} value={histYears} onChange={(e) => setHistYears(Number(e.target.value))} />
              </div>
            </div>
            <div style={{ marginBottom: 10 }}>
              <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                Optional Real MT5 / Broker CSV File or Paste (timestamp,open,high,low,close,volume)
              </label>
              <input
                type="file"
                accept=".csv,.tsv,.txt"
                style={{ fontSize: 12, marginBottom: 8, color: "var(--cy-text-secondary)" }}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  file.text().then(setHistCsv).catch(() => {});
                }}
              />
              <textarea
                className="cy-input"
                rows={4}
                value={histCsv}
                onChange={(e) => setHistCsv(e.target.value)}
                placeholder="Optional: paste MT5 History CSV/TSV here (leave empty to run 5-year multi-regime benchmark)..."
                style={{ fontFamily: "monospace", fontSize: 11.5 }}
              />
            </div>
            <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runHistorical5Year}>
              {busy ? "Executing 5-Year Historical Run..." : "Run 5-Year Historical Execution"}
            </button>
          </div>

          {busy && (
            <div style={{ display: "grid", gap: 12 }}>
              <CyrvantaCardSkeleton count={4} />
              <CyrvantaTableSkeleton rows={5} />
            </div>
          )}

          {histReport && (
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15.5 }}>
                    5-Year Execution Results · {histReport.symbol} ({histReport.strategy_id})
                  </h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                    {histReport.bars_analyzed?.toLocaleString()} {histReport.timeframe} bars · {histReport.span_years} yrs ·
                    Provenance: <code>{histReport.data_source}</code>
                  </div>
                </div>
                <span className={`cy-badge ${histReport.is_synthetic_data ? "cy-badge-amber" : "cy-badge-green"}`}>
                  {histReport.is_synthetic_data ? "SYNTHETIC BENCHMARK" : "HISTORICAL CSV"}
                </span>
              </div>

              <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 14 }}>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>TOTAL TRADES / WR</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                    {histReport.overall_summary?.total_trades ?? 0} ({histReport.overall_summary?.win_rate_pct ?? 0}%)
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>NET P/L (AFTER COSTS)</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, color: (histReport.overall_summary?.net_pnl_usd ?? 0) >= 0 ? "#4ADE80" : "#F87171" }}>
                    ${Number(histReport.overall_summary?.net_pnl_usd ?? 0).toFixed(2)}
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>MAX DRAWDOWN</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
                    {histReport.overall_summary?.max_drawdown_pct ?? 0}%
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>WFE / SHARPE</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, color: "#00D5EB" }}>
                    {histReport.scalping_diagnostics?.walk_forward_efficiency ?? 0} / {histReport.overall_summary?.sharpe_ratio ?? 0}
                  </div>
                </div>
              </div>

              <div className="cy-grid-2" style={{ gap: 14, marginBottom: 12 }}>
                <div className="cy-table-wrap">
                  <table className="cy-table cy-tabular">
                    <thead>
                      <tr><th>Year</th><th>Trades</th><th>Win %</th><th>PF</th><th>Net P/L</th></tr>
                    </thead>
                    <tbody>
                      {(histReport.yearly_breakdown ?? []).map((y: any) => (
                        <tr key={y.year}>
                          <td><strong>{y.year}</strong></td>
                          <td>{y.trades}</td>
                          <td>{y.win_rate_pct}%</td>
                          <td>{y.profit_factor}</td>
                          <td style={{ color: y.net_pnl_usd >= 0 ? "#4ADE80" : "#F87171" }}>${y.net_pnl_usd}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="cy-table-wrap">
                  <table className="cy-table cy-tabular">
                    <thead>
                      <tr><th>UTC Session</th><th>Trades</th><th>Win %</th><th>Expectancy</th><th>Net P/L</th></tr>
                    </thead>
                    <tbody>
                      {(histReport.session_breakdown ?? []).map((s: any) => (
                        <tr key={s.session_name}>
                          <td>{s.session_name}</td>
                          <td>{s.trades}</td>
                          <td>{s.win_rate_pct}%</td>
                          <td>${s.expectancy_usd}</td>
                          <td style={{ color: s.net_pnl_usd >= 0 ? "#4ADE80" : "#F87171" }}>${s.net_pnl_usd}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {(histReport.recommendations ?? []).map((r: string, i: number) => (
                <div key={i} style={{ fontSize: 12.5, color: "var(--cy-text-secondary)", marginTop: 4 }}>• {r}</div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* TAB 4: TICK-LEVEL VARIABLE-SPREAD CSV REPLAY */}
      {mode === "tick_replay" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 15.5 }}>Tick-Level Variable-Spread Microstructure Audit</h3>
                <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                  Paste raw Dukascopy, MetaTrader 5, or TrueFX tick CSV (<code>timestamp,bid,ask</code>) to measure true P95 spread, spike frequency &amp; causal bar reconstruction.
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <select className="cy-select" style={{ width: 125 }} value={simSymbol} onChange={(e) => setSimSymbol(e.target.value)}>
                  {SIM_SYMBOLS.map((sym) => <option key={sym} value={sym}>{sym}</option>)}
                </select>
                <button type="button" className="cy-btn cy-btn-secondary" style={{ fontSize: 12 }} onClick={loadSampleTickCsv}>
                  Load Sample Tick CSV (60 Ticks)
                </button>
              </div>
            </div>
            <textarea
              className="cy-input"
              rows={6}
              value={tickCsv}
              onChange={(e) => setTickCsv(e.target.value)}
              placeholder={"timestamp,bid,ask\n2026-12-01T12:00:00Z,1.08650,1.08660"}
              style={{ fontFamily: "monospace", fontSize: 11.5 }}
            />
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              disabled={busy || !tickCsv.trim()}
              onClick={runTickReplay}
              style={{ marginTop: 10 }}
            >
              {busy ? "Auditing Variable-Spread Ticks..." : "Run Tick-Level Microstructure Replay"}
            </button>
          </div>

          {tickReport && (
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
                <h3 style={{ margin: 0, fontSize: 15 }}>Tick Audit Result ({tickReport.symbol})</h3>
                <span className="cy-badge cy-badge-green">QUALITY GRADE: {tickReport.data_quality_grade}</span>
              </div>
              <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 12 }}>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>TICKS PARSED</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>{tickReport.ticks_parsed}</div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>MEDIAN / P95 SPREAD</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, color: "#00D5EB" }}>
                    {tickReport.median_spread_pips}p / {tickReport.p95_spread_pips}p
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>SPREAD CAP SPIKES</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4, color: tickReport.spread_spike_count > 0 ? "#F59E0B" : "#4ADE80" }}>
                    {tickReport.spread_spike_count}
                  </div>
                </div>
                <div className="cy-card-elevated">
                  <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>EST. SPREAD COST / LOT</div>
                  <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>${tickReport.estimated_round_turn_spread_cost_usd_per_lot}</div>
                </div>
              </div>
              {(tickReport.notes ?? []).map((n: string, idx: number) => (
                <div key={idx} style={{ fontSize: 12.5, color: "var(--cy-text-secondary)", marginTop: 4 }}>• {n}</div>
              ))}
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
