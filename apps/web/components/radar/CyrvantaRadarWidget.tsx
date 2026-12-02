"use client";

import React, { useRef, useState } from "react";
import {
  Play,
  Pause,
  RefreshCw,
  Plus,
  ShieldCheck,
  AlertTriangle,
  ArrowUpRight,
  Crosshair,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { useInView, useReducedMotion } from "@/hooks/useMotion";

const STRATEGY_LABELS: Record<string, string> = {
  eurusd_trend_following: "Trend Following",
  multi_pair_trend_following: "Multi-Pair Trend",
  mean_reversion: "Mean Reversion",
  breakout_strategy: "Volatility Breakout",
  macd_momentum: "MACD Momentum",
  ema_scalping: "EMA Scalping",
  smc_structure_pullback: "SMC Structure",
};

export function CyrvantaRadarWidget({
  scanData,
  config,
  loading,
  onRefresh,
  onAction,
  onConfigChange,
  onAddWatchlist,
  onSelectSymbol,
}: {
  scanData: any;
  config: any;
  loading?: boolean;
  onRefresh: () => void;
  onAction: (action: "start" | "pause" | "resume") => void;
  onConfigChange: (patch: any) => void;
  onAddWatchlist?: (symbol: string) => void;
  onSelectSymbol?: (symbol: string) => void;
}) {
  const radarRef = useRef<HTMLDivElement>(null);
  const inView = useInView(radarRef);
  const reduced = useReducedMotion();
  const [selectedOpp, setSelectedOpp] = useState<any>(null);
  const [selectedRow, setSelectedRow] = useState<any>(null);

  const status = scanData?.scanner_status ?? config?.status ?? "idle";
  const opportunities: any[] = scanData?.opportunities ?? [];
  const scannedInstruments: any[] = scanData?.scanned_instruments ?? [];
  const isActivelySweeping = status === "scanning" && inView && !reduced;

  const nearSetupCount = scannedInstruments.filter((r) => r.setup_state === "near_setup").length;

  const statusBadgeClass =
    status === "scanning"
      ? "cy-badge-cyan"
      : status === "paused"
        ? "cy-badge-amber"
        : status === "disconnected" || status === "stale_data"
          ? "cy-badge-red"
          : "cy-badge-neutral";

  const setupBadge = (state: string) => {
    if (state === "validated_signal") return "cy-badge-green";
    if (state === "near_setup") return "cy-badge-amber";
    return "cy-badge-neutral";
  };

  return (
    <div ref={radarRef} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Compact Precision Header + Filters */}
      <div className="cy-card" style={{ padding: 14 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 10,
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 9, flexWrap: "wrap" }}>
              <h2 style={{ margin: 0, fontSize: 16.5, fontFamily: "var(--cy-font-display)" }}>
                CYRVANTA RADAR
              </h2>
              <span className={`cy-badge ${statusBadgeClass}`}>{status}</span>
              <span className="cy-badge cy-badge-neutral">
                {(config?.strategies ?? scanData?.strategies_selected ?? []).length || 6} Strategies Armed
              </span>
            </div>
            <p style={{ margin: "3px 0 0", fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Live multi-pair telemetry across all scanned pairs · Zero fabricated signals · Quality score ≠ profit probability
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {status === "paused" ? (
              <button
                type="button"
                className="cy-btn cy-btn-primary"
                style={{ padding: "7px 12px", fontSize: 12.5 }}
                onClick={() => onAction("resume")}
              >
                <Play size={13} /> Resume
              </button>
            ) : (
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: "7px 12px", fontSize: 12.5 }}
                onClick={() => onAction("pause")}
              >
                <Pause size={13} /> Pause
              </button>
            )}
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 12px", fontSize: 12.5 }}
              onClick={onRefresh}
              disabled={loading}
            >
              <RefreshCw size={13} className={loading && !reduced ? "cy-orbit-spin" : ""} />{" "}
              {loading ? "Scanning..." : "Scan Now"}
            </button>
          </div>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(165px, 1fr))",
            gap: 10,
            marginTop: 12,
          }}
        >
          <div>
            <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Instrument Group
            </label>
            <select
              className="cy-select"
              style={{ padding: "7px 10px", fontSize: 12.5 }}
              value={config?.instrument_group ?? "majors"}
              onChange={(e) => onConfigChange({ instrument_group: e.target.value })}
            >
              <option value="majors">Majors Only (7)</option>
              <option value="minors">Minors / Crosses (21)</option>
              <option value="exotics">Exotics (15)</option>
              <option value="all">All Enabled Pairs (43)</option>
            </select>
          </div>
          <div>
            <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Timeframes
            </label>
            <select
              className="cy-select"
              style={{ padding: "7px 10px", fontSize: 12.5 }}
              value={(config?.timeframes ?? ["M15", "H4"]).join(",")}
              onChange={(e) => onConfigChange({ timeframes: e.target.value.split(",") })}
            >
              <option value="M15,H4">M15 + H4 (Core)</option>
              <option value="M15,M30,H1">Intraday (M15, M30, H1)</option>
              <option value="H1,H4,D1">Swing (H1, H4, D1)</option>
              <option value="M15,M30,H1,H4,D1">Full Multi-TF (M15–D1)</option>
            </select>
          </div>
          <div>
            <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Market Condition Filter
            </label>
            <select
              className="cy-select"
              style={{ padding: "7px 10px", fontSize: 12.5 }}
              value={config?.market_condition_filter ?? ""}
              onChange={(e) =>
                onConfigChange({ market_condition_filter: e.target.value || null })
              }
            >
              <option value="">All Regimes</option>
              <option value="trending_bullish">Trending Bullish</option>
              <option value="trending_bearish">Trending Bearish</option>
              <option value="ranging">Ranging / Mean-Reversion</option>
              <option value="high_volatility">High Volatility</option>
            </select>
          </div>
        </div>
      </div>

      {/* Compact Top Telemetry Band: 185px Precision Dial + Live Metrics + Inspector */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))",
          gap: 14,
          alignItems: "stretch",
        }}
      >
        {/* Compact Holographic Dial + KPIs */}
        <div
          className="cy-card"
          style={{
            display: "flex",
            alignItems: "center",
            gap: 18,
            flexWrap: "wrap",
            justifyContent: "center",
            padding: 16,
            background: "radial-gradient(circle at 28% 50%, #0D2645 0%, #071426 78%)",
          }}
        >
          {/* Compact 185px Radar Dial */}
          <div
            style={{
              position: "relative",
              width: 185,
              height: 185,
              flexShrink: 0,
              borderRadius: "9999px",
              border: "1px solid rgba(0, 213, 235, 0.38)",
              boxShadow: "inset 0 0 28px rgba(0, 213, 235, 0.14), 0 0 24px rgba(0, 213, 235, 0.12)",
              overflow: "hidden",
            }}
          >
            {[32, 62, 86].map((pct) => (
              <div
                key={pct}
                style={{
                  position: "absolute",
                  inset: `${(100 - pct) / 2}%`,
                  borderRadius: "9999px",
                  border: "1px dashed rgba(0, 213, 235, 0.2)",
                }}
              />
            ))}
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: 0,
                bottom: 0,
                width: 1,
                background: "rgba(0, 213, 235, 0.14)",
              }}
            />
            <div
              style={{
                position: "absolute",
                top: "50%",
                left: 0,
                right: 0,
                height: 1,
                background: "rgba(0, 213, 235, 0.14)",
              }}
            />

            {/* Rotating Sweep */}
            <div
              className={`cy-radar-sweep ${isActivelySweeping ? "" : "paused"}`}
              style={{
                position: "absolute",
                inset: 0,
                borderRadius: "9999px",
                background:
                  "conic-gradient(from 0deg, rgba(0, 213, 235, 0.36) 0deg, rgba(0, 213, 235, 0.08) 42deg, transparent 78deg)",
                opacity: status === "disconnected" ? 0.1 : 1,
              }}
            />

            {/* Central Emblem */}
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: "50%",
                transform: "translate(-50%, -50%)",
                width: 38,
                height: 38,
                borderRadius: "9999px",
                background: "#071426",
                border: "1px solid rgba(0, 213, 235, 0.55)",
                display: "grid",
                placeItems: "center",
                zIndex: 4,
              }}
            >
              <CyrvantaLogo size={20} showWordmark={false} />
            </div>

            {/* Subtle real telemetry blips for every scanned instrument */}
            {scannedInstruments.slice(0, 24).map((row) => {
              const rad = ((row.radar_angle_deg ?? 0) * Math.PI) / 180;
              const r = ((row.radar_radius_pct ?? 75) / 100) * 43;
              const leftPct = 50 + r * Math.cos(rad);
              const topPct = 50 + r * Math.sin(rad);
              const dotColor =
                row.setup_state === "validated_signal"
                  ? "#22C55E"
                  : row.setup_state === "near_setup"
                    ? "#F59E0B"
                    : "#38BDF8";
              return (
                <button
                  key={`tel-${row.symbol}`}
                  type="button"
                  onClick={() => {
                    setSelectedOpp(null);
                    setSelectedRow(row);
                  }}
                  title={`${row.symbol} · ${row.setup_state} · ADX ${row.h4_adx} · RSI ${row.m15_rsi}`}
                  style={{
                    position: "absolute",
                    left: `${leftPct}%`,
                    top: `${topPct}%`,
                    transform: "translate(-50%, -50%)",
                    width: row.setup_state === "validated_signal" ? 10 : 7,
                    height: row.setup_state === "validated_signal" ? 10 : 7,
                    borderRadius: "9999px",
                    background: dotColor,
                    border: "1px solid rgba(7,20,38,0.9)",
                    boxShadow: `0 0 8px ${dotColor}`,
                    cursor: "pointer",
                    padding: 0,
                    zIndex: 5,
                  }}
                />
              );
            })}

            {/* Validated Opportunity Highlights */}
            {opportunities.slice(0, 8).map((opp) => {
              const rad = (opp.radar_angle_deg * Math.PI) / 180;
              const r = (opp.radar_radius_pct / 100) * 40;
              const leftPct = 50 + r * Math.cos(rad);
              const topPct = 50 + r * Math.sin(rad);
              const color = opp.direction === "bullish" ? "#22C55E" : "#EF4444";
              return (
                <button
                  key={opp.opportunity_id}
                  type="button"
                  onClick={() => {
                    setSelectedRow(null);
                    setSelectedOpp(opp);
                  }}
                  title={`${opp.symbol} (${opp.direction}) — Quality ${opp.signal_quality_score}`}
                  style={{
                    position: "absolute",
                    left: `${leftPct}%`,
                    top: `${topPct}%`,
                    transform: "translate(-50%, -50%)",
                    zIndex: 6,
                    background: "rgba(7, 20, 38, 0.94)",
                    border: `1.5px solid ${color}`,
                    color: "#F8FAFC",
                    borderRadius: 999,
                    padding: "2px 6px",
                    fontSize: 9,
                    fontWeight: 700,
                    cursor: "pointer",
                    boxShadow: `0 0 12px ${color}88`,
                  }}
                >
                  {opp.symbol}
                </button>
              );
            })}
          </div>

          {/* Live Scanner Telemetry Summary */}
          <div style={{ flex: 1, minWidth: 190, display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div className="cy-card-elevated" style={{ padding: "9px 10px" }}>
                <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>PAIRS SCANNED</div>
                <div className="cy-tabular" style={{ fontSize: 17, fontWeight: 700, marginTop: 2 }}>
                  {scanData?.instruments_scanned ?? 0}
                  <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", fontWeight: 500 }}>
                    /{scanData?.instruments_requested ?? 0}
                  </span>
                </div>
              </div>
              <div className="cy-card-elevated" style={{ padding: "9px 10px" }}>
                <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>VALIDATED / NEAR</div>
                <div className="cy-tabular" style={{ fontSize: 17, fontWeight: 700, marginTop: 2 }}>
                  <span style={{ color: "#22C55E" }}>{opportunities.length}</span>
                  <span style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}> / </span>
                  <span style={{ color: "#F59E0B" }}>{nearSetupCount}</span>
                </div>
              </div>
              <div className="cy-card-elevated" style={{ padding: "9px 10px" }}>
                <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>STRONGEST CCY</div>
                <div style={{ fontSize: 15, fontWeight: 700, color: "#4ADE80", marginTop: 2 }}>
                  {scanData?.strongest_currency ?? "—"}
                </div>
              </div>
              <div className="cy-card-elevated" style={{ padding: "9px 10px" }}>
                <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>WEAKEST CCY</div>
                <div style={{ fontSize: 15, fontWeight: 700, color: "#F87171", marginTop: 2 }}>
                  {scanData?.weakest_currency ?? "—"}
                </div>
              </div>
            </div>
            <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "flex", gap: 10, flexWrap: "wrap" }}>
              <span>● <strong style={{ color: "#22C55E" }}>Green</strong> Validated</span>
              <span>● <strong style={{ color: "#F59E0B" }}>Amber</strong> Near Setup</span>
              <span>● <strong style={{ color: "#38BDF8" }}>Cyan</strong> Monitoring</span>
            </div>
          </div>
        </div>

        {/* Contextual Inspector Panel */}
        <div className="cy-card" style={{ display: "flex", flexDirection: "column", gap: 10, padding: 16 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <h3 style={{ margin: 0, fontSize: 14.5, display: "flex", alignItems: "center", gap: 7 }}>
              <Crosshair size={15} color="#00D5EB" />
              {selectedOpp
                ? `${selectedOpp.symbol} Validated Signal`
                : selectedRow
                  ? `${selectedRow.symbol} Live Pair Telemetry`
                  : "Scanner Inspector"}
            </h3>
            {scanData?.active_sessions?.length > 0 && (
              <span className="cy-badge cy-badge-cyan">
                {scanData.active_sessions.join(" + ")}
              </span>
            )}
          </div>

          {selectedOpp ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 9, fontSize: 12.5 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className={`cy-badge ${selectedOpp.direction === "bullish" ? "cy-badge-green" : "cy-badge-red"}`}>
                  {selectedOpp.direction} · {selectedOpp.timeframe}
                </span>
                <span className="cy-badge cy-badge-cyan">Quality {selectedOpp.signal_quality_score}</span>
              </div>
              <div className="cy-card-elevated cy-tabular" style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 6, fontSize: 12 }}>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>Entry:</span> {selectedOpp.entry_price}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>SL:</span> {selectedOpp.stop_loss}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>TP:</span> {selectedOpp.take_profit}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>R:R:</span> {selectedOpp.risk_reward_ratio}:1</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>Spread:</span> {selectedOpp.spread_pips}p</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>Age:</span> {selectedOpp.data_freshness_seconds}s</div>
              </div>
              <div style={{ color: "#CBD5E1", lineHeight: 1.45 }}>
                <strong>Strategy:</strong> {STRATEGY_LABELS[selectedOpp.strategy_id] ?? selectedOpp.strategy_id} ·{" "}
                <strong>Regime:</strong> {selectedOpp.market_regime}
                <br />
                {selectedOpp.explanation}
              </div>
              <div
                style={{
                  fontSize: 11.5,
                  color: "#FCD34D",
                  background: "rgba(245,158,11,0.1)",
                  border: "1px solid rgba(245,158,11,0.3)",
                  padding: "7px 9px",
                  borderRadius: 8,
                }}
              >
                <ShieldCheck size={12} style={{ verticalAlign: "middle", marginRight: 5 }} />
                {selectedOpp.risk_assessment}
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                {onSelectSymbol && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-primary"
                    style={{ flex: 1, padding: "7px 10px", fontSize: 12 }}
                    onClick={() => onSelectSymbol(selectedOpp.symbol)}
                  >
                    Open Trade Ticket <ArrowUpRight size={13} />
                  </button>
                )}
                {onAddWatchlist && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "7px 10px", fontSize: 12 }}
                    onClick={() => onAddWatchlist(selectedOpp.symbol)}
                  >
                    <Plus size={13} /> Watchlist
                  </button>
                )}
              </div>
            </div>
          ) : selectedRow ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 9, fontSize: 12.5 }}>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <span className={`cy-badge ${setupBadge(selectedRow.setup_state)}`}>
                  {selectedRow.setup_state.replace("_", " ")}
                </span>
                <span className="cy-badge cy-badge-neutral">{selectedRow.market_regime}</span>
              </div>
              <div className="cy-card-elevated cy-tabular" style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 6, fontSize: 12 }}>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>Price:</span> {selectedRow.price}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>Spread:</span> {selectedRow.spread_pips}p</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>H4 Bias:</span> {selectedRow.h4_bias}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>H4 ADX:</span> {selectedRow.h4_adx}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>M15 RSI:</span> {selectedRow.m15_rsi}</div>
                <div><span style={{ color: "var(--cy-text-secondary)" }}>M15 ATR:</span> {selectedRow.m15_atr_pips}p</div>
              </div>
              <div style={{ color: "#CBD5E1", lineHeight: 1.45 }}>{selectedRow.setup_note}</div>
              <div style={{ display: "flex", gap: 8 }}>
                {onSelectSymbol && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-primary"
                    style={{ flex: 1, padding: "7px 10px", fontSize: 12 }}
                    onClick={() => onSelectSymbol(selectedRow.symbol)}
                  >
                    Analyze / Trade {selectedRow.symbol}
                  </button>
                )}
                {onAddWatchlist && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "7px 10px", fontSize: 12 }}
                    onClick={() => onAddWatchlist(selectedRow.symbol)}
                  >
                    <Plus size={13} /> Watchlist
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div style={{ fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
              <p style={{ margin: 0 }}>
                {opportunities.length > 0
                  ? `${opportunities.length} validated opportunity(s) passed all spread, freshness & regime gates. Click any blip or table row to inspect.`
                  : "All 6 strategy families are actively monitoring live indicators below. Zero pairs triggered a full entry confluence on this candle close — CYRVANTA strictly refuses to fabricate signals."}
              </p>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 }}>
                {(scanData?.strategies_selected ?? Object.keys(STRATEGY_LABELS)).map((sid: string) => (
                  <span key={sid} className="cy-badge cy-badge-neutral" style={{ fontSize: 10 }}>
                    {STRATEGY_LABELS[sid] ?? sid}
                  </span>
                ))}
              </div>
              {(scanData?.data_quality_issues?.length ?? 0) > 0 && (
                <div
                  style={{
                    marginTop: 10,
                    padding: "7px 9px",
                    borderRadius: 8,
                    background: "rgba(245,158,11,0.12)",
                    border: "1px solid rgba(245,158,11,0.3)",
                    color: "#FDE68A",
                    fontSize: 11.5,
                  }}
                >
                  <AlertTriangle size={12} style={{ verticalAlign: "middle", marginRight: 5 }} />
                  {scanData.data_quality_issues.length} data-quality / stale-data warning(s).
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Validated Opportunities (shown prominently when present) */}
      {opportunities.length > 0 && (
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 14.5 }}>
            Ranked Validated Strategy Signals ({opportunities.length})
          </h3>
          <div className="cy-table-wrap">
            <table className="cy-table cy-tabular">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Direction</th>
                  <th>TF</th>
                  <th>Strategy</th>
                  <th>Regime</th>
                  <th>Quality*</th>
                  <th>R:R</th>
                  <th>Spread</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {opportunities.map((o) => (
                  <tr key={o.opportunity_id}>
                    <td style={{ fontWeight: 700 }}>{o.symbol}</td>
                    <td>
                      <span className={`cy-badge ${o.direction === "bullish" ? "cy-badge-green" : "cy-badge-red"}`}>
                        {o.direction}
                      </span>
                    </td>
                    <td>{o.timeframe}</td>
                    <td>{STRATEGY_LABELS[o.strategy_id] ?? o.strategy_id}</td>
                    <td style={{ color: "var(--cy-text-secondary)" }}>{o.market_regime}</td>
                    <td style={{ color: "#00D5EB", fontWeight: 700 }}>{o.signal_quality_score}</td>
                    <td>{o.risk_reward_ratio}:1</td>
                    <td>{o.spread_pips}p</td>
                    <td>
                      <div style={{ display: "flex", gap: 6 }}>
                        <button
                          type="button"
                          className="cy-btn cy-btn-secondary"
                          style={{ padding: "4px 9px", fontSize: 11.5 }}
                          onClick={() => {
                            setSelectedRow(null);
                            setSelectedOpp(o);
                          }}
                        >
                          Inspect
                        </button>
                        {onSelectSymbol && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-primary"
                            style={{ padding: "4px 9px", fontSize: 11.5 }}
                            onClick={() => onSelectSymbol(o.symbol)}
                          >
                            Trade
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Live Scanned Instruments Telemetry Matrix (Always Populated With Real Indicators) */}
      <div className="cy-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10, flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0, fontSize: 14.5 }}>
            Live Scanned Instruments Matrix ({scannedInstruments.length})
          </h3>
          <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
            Real H4 bias, ADX, M15 RSI, ATR & spread per scanned pair
          </span>
        </div>
        {scannedInstruments.length === 0 ? (
          <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>
            No pairs matched the active filter. Try switching Market Condition Filter back to All Regimes.
          </p>
        ) : (
          <div className="cy-table-wrap">
            <table className="cy-table cy-tabular">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Price</th>
                  <th>Spread</th>
                  <th>H4 Bias</th>
                  <th>H4 ADX</th>
                  <th>M15 RSI</th>
                  <th>ATR (p)</th>
                  <th>Regime</th>
                  <th>State</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {scannedInstruments.map((row) => (
                  <tr
                    key={row.symbol}
                    onClick={() => {
                      setSelectedOpp(null);
                      setSelectedRow(row);
                    }}
                    style={{ cursor: "pointer" }}
                  >
                    <td style={{ fontWeight: 700 }}>{row.symbol}</td>
                    <td>{row.price}</td>
                    <td>{row.spread_pips}p</td>
                    <td>
                      <span
                        style={{
                          color:
                            row.h4_bias === "bullish"
                              ? "#4ADE80"
                              : row.h4_bias === "bearish"
                                ? "#F87171"
                                : "#94A3B8",
                          fontWeight: 600,
                          textTransform: "uppercase",
                          fontSize: 11.5,
                        }}
                      >
                        {row.h4_bias}
                      </span>
                    </td>
                    <td>{row.h4_adx}</td>
                    <td
                      style={{
                        color:
                          row.m15_rsi <= 35 ? "#4ADE80" : row.m15_rsi >= 65 ? "#F87171" : "#E2E8F0",
                      }}
                    >
                      {row.m15_rsi}
                    </td>
                    <td>{row.m15_atr_pips}</td>
                    <td style={{ color: "var(--cy-text-secondary)", fontSize: 12 }}>{row.market_regime}</td>
                    <td>
                      <span className={`cy-badge ${setupBadge(row.setup_state)}`}>
                        {row.setup_state.replace("_", " ")}
                      </span>
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <div style={{ display: "flex", gap: 6 }}>
                        {onSelectSymbol && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-secondary"
                            style={{ padding: "4px 8px", fontSize: 11.5 }}
                            onClick={() => onSelectSymbol(row.symbol)}
                          >
                            Trade
                          </button>
                        )}
                        {onAddWatchlist && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-secondary"
                            style={{ padding: "4px 7px", fontSize: 11.5 }}
                            title="Add to watchlist"
                            onClick={() => onAddWatchlist(row.symbol)}
                          >
                            <Plus size={12} />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
