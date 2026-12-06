"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { FlaskConical, Trophy, Sliders, Vote, Brain, Building2, ShieldAlert } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function StrategiesPage() {
  const { token, activeWorkspace } = useAuth();
  const [strategies, setStrategies] = useState<any[]>([]);
  const [metaAlloc, setMetaAlloc] = useState<any>(null);
  const [voteReport, setVoteReport] = useState<any>(null);
  const [learner, setLearner] = useState<any>(null);
  const [desksData, setDesksData] = useState<any>(null);
  const [metaSymbol, setMetaSymbol] = useState("EURUSD");
  const [arena, setArena] = useState<any>(null);
  const [capital, setCapital] = useState(10000);
  const [arenaSource, setArenaSource] = useState<"auto" | "broker_or_live" | "synthetic_reference">("auto");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [res, meta, vote, lrn, desks] = await Promise.all([
        cyrvantaApi.strategies(token, activeWorkspace.id),
        cyrvantaApi.metaAllocation(token, activeWorkspace.id, metaSymbol),
        cyrvantaApi.votingEvaluate(token, activeWorkspace.id, metaSymbol).catch(() => null),
        cyrvantaApi.learnerStatus(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.desksEvaluate(token, activeWorkspace.id, metaSymbol).catch(() => null),
      ]);
      setStrategies(res.strategies ?? []);
      setMetaAlloc(meta);
      setVoteReport(vote);
      setLearner(lrn);
      setDesksData(desks);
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
        data_source: arenaSource,
      });
      setArena(res);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AppShell
      title="Quantitative Strategies, Meta-Allocator & Arena"
      subtitle="Regime-adaptive capital weights & multi-strategy out-of-sample Competition Arena"
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className="cy-badge cy-badge-cyan">{strategies.length} Registered Engines</span>
          <span className="cy-badge cy-badge-green">Out-of-Sample Arena Ready</span>
        </div>
        <Link href="/simulation" className="cy-btn cy-btn-secondary" style={{ padding: "7px 12px", fontSize: 12.5 }}>
          <FlaskConical size={14} /> Monte Carlo & Walk-Forward Lab →
        </Link>
      </div>

      {loading && strategies.length === 0 ? (
        <div className="cy-card"><CyrvantaLoader label="Loading quantitative strategies & computing live Regime-Adaptive Meta-Allocator..." /></div>
      ) : (
        <>
          {/* Multi-Timeframe Weighted Voting Engine & Hard Pre-Trade Gates */}
          {voteReport && (
            <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.4)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                    <Vote size={16} color="#00D5EB" /> Multi-Timeframe Weighted Voting ({voteReport.symbol})
                  </h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
                    M15: <strong>{String(voteReport.timeframe_alignment?.M15 || "—").toUpperCase()}</strong> · H1:{" "}
                    <strong>{String(voteReport.timeframe_alignment?.H1 || "—").toUpperCase()}</strong> · H4:{" "}
                    <strong>{String(voteReport.timeframe_alignment?.H4 || "—").toUpperCase()}</strong> · Spread:{" "}
                    <strong>{voteReport.spread_pips}p</strong> ({Math.round((voteReport.spread_to_atr_ratio ?? 0) * 100)}% ATR) · Est. Slippage:{" "}
                    <strong>{voteReport.estimated_slippage_pips}p</strong>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                  <span
                    className={`cy-badge ${
                      voteReport.verdict === "BUY"
                        ? "cy-badge-green"
                        : voteReport.verdict === "SELL"
                          ? "cy-badge-red"
                          : "cy-badge-amber"
                    }`}
                  >
                    VERDICT: {voteReport.verdict} ({voteReport.confidence}%)
                  </span>
                  <select className="cy-select" style={{ width: 125 }} value={metaSymbol} onChange={(e) => setMetaSymbol(e.target.value)}>
                    {["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "GBPJPY", "XAUUSD", "US100", "US500", "USOIL", "BTCUSD", "ETHUSD"].map((s) => (
                      <option key={s} value={s}>{s}</option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="cy-card-elevated" style={{ fontSize: 12.5, lineHeight: 1.5, marginBottom: 10 }}>
                {voteReport.explanation}
              </div>
              {(voteReport.hard_blocks ?? []).length > 0 && (
                <div style={{ display: "grid", gap: 6, marginBottom: 10 }}>
                  {voteReport.hard_blocks.map((b: any) => (
                    <div
                      key={b.code}
                      style={{
                        padding: "7px 10px",
                        borderRadius: 8,
                        background: "rgba(239,68,68,0.14)",
                        border: "1px solid rgba(239,68,68,0.38)",
                        color: "#FCA5A5",
                        fontSize: 12,
                        display: "flex",
                        alignItems: "center",
                        gap: 6,
                      }}
                    >
                      <ShieldAlert size={13} /> <strong>{b.code}:</strong> {b.message}
                    </div>
                  ))}
                </div>
              )}
              <div className="cy-grid-3" style={{ gap: 8 }}>
                {(voteReport.votes ?? []).map((v: any) => (
                  <div key={v.strategy_id} className="cy-card-elevated" style={{ padding: 10, fontSize: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                      <strong>{v.display_name}</strong>
                      <span
                        className={`cy-badge ${
                          v.benched
                            ? "cy-badge-red"
                            : v.vote === "BUY"
                              ? "cy-badge-green"
                              : v.vote === "SELL"
                                ? "cy-badge-red"
                                : "cy-badge-neutral"
                        }`}
                        style={{ fontSize: 10 }}
                      >
                        {v.benched ? "BENCHED" : v.vote}
                      </span>
                    </div>
                    <div style={{ fontSize: 11, color: "var(--cy-text-secondary)", marginTop: 4 }}>
                      Wt: {v.effective_weight} ({v.adaptive_multiplier}×) · {v.note}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Optional Adaptive Learner & 6 Specialist Desks Arena */}
          <div className="cy-grid-2" style={{ marginBottom: 16 }}>
            {learner && (
              <div className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, marginBottom: 10 }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                      <Brain size={15} color="#00D5EB" /> Optional Adaptive Learner
                    </h3>
                    <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                      Tracks per-market strategy expectancy (Demo/Live isolated), tunes bounded weights &amp; benches laggards.
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`cy-btn ${learner.config?.enabled ? "cy-btn-primary" : "cy-btn-secondary"}`}
                    style={{ padding: "6px 11px", fontSize: 12 }}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      await cyrvantaApi.learnerToggle(token, activeWorkspace.id, !learner.config?.enabled);
                      await load();
                    }}
                  >
                    {learner.config?.enabled ? "Learner: ON" : "Learner: OFF"}
                  </button>
                </div>
                {(learner.performance ?? []).length === 0 ? (
                  <div className="cy-card-elevated" style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                    Zero closed trades recorded in {String(learner.environment || "demo").toUpperCase()} yet. Enable Learner to adapt weights automatically once trades close.
                  </div>
                ) : (
                  <div style={{ display: "grid", gap: 7 }}>
                    {learner.performance.slice(0, 6).map((p: any) => (
                      <div key={`${p.symbol}-${p.strategy_id}`} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12 }}>
                        <div>
                          <strong>{p.symbol}</strong> · {p.strategy_id} ({p.trades} trades, {p.avg_r >= 0 ? "+" : ""}{p.avg_r}R)
                        </div>
                        <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                          <span className={`cy-badge ${p.benched ? "cy-badge-red" : "cy-badge-cyan"}`}>
                            {p.benched ? "BENCHED" : `${p.weight_multiplier}×`}
                          </span>
                          {p.benched && (
                            <button
                              type="button"
                              className="cy-btn cy-btn-secondary"
                              style={{ padding: "3px 8px", fontSize: 11 }}
                              onClick={async () => {
                                if (!token || !activeWorkspace) return;
                                await cyrvantaApi.learnerUnbench(token, activeWorkspace.id, p.symbol, p.strategy_id);
                                await load();
                              }}
                            >
                              Unbench
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {desksData && (
              <div className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                      <Building2 size={15} color="#00D5EB" /> 6 Specialist Desks ({String(desksData.environment || "demo").toUpperCase()})
                    </h3>
                    <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                      Shared account risk rules · Desk-tagged P&amp;L · Auto-rest after losing streaks
                    </div>
                  </div>
                  <span className="cy-badge cy-badge-cyan">LEAD: {desksData.lead_verdict}</span>
                </div>
                <div style={{ display: "grid", gap: 7 }}>
                  {(desksData.desks ?? []).map((d: any) => (
                    <div key={d.desk_id} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, fontSize: 12 }}>
                      <div>
                        <strong>{d.display_name}</strong>{" "}
                        <span style={{ color: "var(--cy-text-secondary)", fontSize: 11 }}>
                          ({d.trades} trades · ${Number(d.realized_pnl_usd ?? 0).toFixed(2)})
                        </span>
                      </div>
                      <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                        <span className={`cy-badge ${d.status === "ACTIVE" ? "cy-badge-green" : "cy-badge-amber"}`} style={{ fontSize: 10 }}>
                          {d.status}
                        </span>
                        {d.status === "RESTING" && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-secondary"
                            style={{ padding: "3px 8px", fontSize: 11 }}
                            onClick={async () => {
                              if (!token || !activeWorkspace) return;
                              await cyrvantaApi.deskResume(token, activeWorkspace.id, d.desk_id);
                              await load();
                            }}
                          >
                            Resume
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Regime-Adaptive Meta-Allocator */}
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
                  {["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "GBPJPY", "XAUUSD", "US100", "US500", "USOIL", "BTCUSD", "ETHUSD"].map((s) => (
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

          {/* Strategy Cards */}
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
                      {s.entry_timeframe} Entry / {s.context_timeframe} Context · Institutional Engine · {s.supported_symbols.length}+ Market(s)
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

          {/* Multi-Strategy Competition Arena */}
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
              <div>
                <h3 style={{ margin: 0, fontSize: 16, display: "flex", alignItems: "center", gap: 7 }}>
                  <Trophy size={16} color="#00D5EB" /> Strategy Competition Arena
                </h3>
                <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
                  Competes registered strategies on identical out-of-sample data with spread, commission & slippage drag.
                </p>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <select className="cy-select" style={{ width: 165, padding: 7, fontSize: 12 }} value={arenaSource} onChange={(e) => setArenaSource(e.target.value as any)}>
                  <option value="auto">Auto (Real Feed -&gt; Synth)</option>
                  <option value="broker_or_live">Real Historical Only</option>
                  <option value="synthetic_reference">Synthetic Reference</option>
                </select>
                <label style={{ fontSize: 12 }}>Capital ($):</label>
                <input className="cy-input" type="number" min={10} style={{ width: 96, padding: 7 }} value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
                <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={runArena}>
                  {busy ? "Running Arena..." : "Run Strategy Arena"}
                </button>
              </div>
            </div>

            {busy && <CyrvantaLoader compact label="Running out-of-sample competition with spread & commission drag..." />}

            {!busy && arena && (
              <>
              <div style={{ marginBottom: 10, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <span className={`cy-badge ${arena.is_synthetic_data ? "cy-badge-amber" : "cy-badge-green"}`}>
                  Candle Source: {arena.candle_source || "synthetic_reference"} ({arena.bars_count ?? 1800} bars)
                </span>
              </div>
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
              </>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
