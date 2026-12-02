"use client";

import React, { useRef, useState } from "react";
import { Play, Pause, RefreshCw, Plus, ShieldCheck, AlertTriangle } from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { useInView, useReducedMotion } from "@/hooks/useMotion";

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

  const status = scanData?.scanner_status ?? config?.status ?? "idle";
  const opportunities: any[] = scanData?.opportunities ?? [];
  const isActivelySweeping = status === "scanning" && inView && !reduced;

  const statusBadgeClass =
    status === "scanning"
      ? "cy-badge-cyan"
      : status === "paused"
        ? "cy-badge-amber"
        : status === "disconnected" || status === "stale_data"
          ? "cy-badge-red"
          : "cy-badge-neutral";

  return (
    <div ref={radarRef} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {/* Controls & Filters */}
      <div className="cy-card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <h2 style={{ margin: 0, fontSize: 18, fontFamily: "var(--cy-font-display)" }}>
                CYRVANTA RADAR
              </h2>
              <span className={`cy-badge ${statusBadgeClass}`}>{status}</span>
            </div>
            <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Real-analysis multi-pair Forex scanner · Never fabricates signals · Quality score ≠ profit probability
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            {status === "paused" ? (
              <button type="button" className="cy-btn cy-btn-primary" onClick={() => onAction("resume")}>
                <Play size={14} /> Resume
              </button>
            ) : (
              <button type="button" className="cy-btn cy-btn-secondary" onClick={() => onAction("pause")}>
                <Pause size={14} /> Pause
              </button>
            )}
            <button type="button" className="cy-btn cy-btn-secondary" onClick={onRefresh} disabled={loading}>
              <RefreshCw size={14} /> {loading ? "Scanning..." : "Scan Now"}
            </button>
          </div>
        </div>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
            gap: 10,
            marginTop: 14,
          }}
        >
          <div>
            <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Instrument Group
            </label>
            <select
              className="cy-select"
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

      {/* Holographic Circular Radar + Ranked Signals */}
      <div className="cy-grid-dashboard">
        {/* Circular Holographic Scanner */}
        <div
          className="cy-card"
          style={{
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            minHeight: 390,
            background: "radial-gradient(circle at 50% 50%, #0D2645 0%, #071426 72%)",
          }}
        >
          <div
            style={{
              position: "relative",
              width: "min(330px, 82vw)",
              height: "min(330px, 82vw)",
              borderRadius: "9999px",
              border: "1px solid rgba(0, 213, 235, 0.35)",
              boxShadow: "inset 0 0 40px rgba(0, 213, 235, 0.14), 0 0 36px rgba(0, 213, 235, 0.12)",
              overflow: "hidden",
            }}
          >
            {/* Concentric Rings */}
            {[25, 50, 75].map((pct) => (
              <div
                key={pct}
                style={{
                  position: "absolute",
                  inset: `${(100 - pct) / 2}%`,
                  borderRadius: "9999px",
                  border: "1px dashed rgba(0, 213, 235, 0.22)",
                }}
              />
            ))}
            {/* Crosshair axes */}
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: 0,
                bottom: 0,
                width: 1,
                background: "rgba(0, 213, 235, 0.16)",
              }}
            />
            <div
              style={{
                position: "absolute",
                top: "50%",
                left: 0,
                right: 0,
                height: 1,
                background: "rgba(0, 213, 235, 0.16)",
              }}
            />

            {/* Rotating Radial Beam */}
            <div
              className={`cy-radar-sweep ${isActivelySweeping ? "" : "paused"}`}
              style={{
                position: "absolute",
                inset: 0,
                borderRadius: "9999px",
                background:
                  "conic-gradient(from 0deg, rgba(0, 213, 235, 0.34) 0deg, rgba(0, 213, 235, 0.08) 42deg, transparent 78deg)",
                opacity: status === "disconnected" ? 0.1 : 1,
              }}
            />

            {/* Central CYRVANTA Emblem */}
            <div
              style={{
                position: "absolute",
                left: "50%",
                top: "50%",
                transform: "translate(-50%, -50%)",
                width: 58,
                height: 58,
                borderRadius: "9999px",
                background: "#071426",
                border: "1px solid rgba(0, 213, 235, 0.55)",
                boxShadow: "0 0 24px rgba(0, 213, 235, 0.3)",
                display: "grid",
                placeItems: "center",
                zIndex: 4,
              }}
            >
              <CyrvantaLogo size={30} showWordmark={false} />
            </div>

            {/* Verified Opportunity Blips */}
            {opportunities.map((opp) => {
              const rad = (opp.radar_angle_deg * Math.PI) / 180;
              const r = (opp.radar_radius_pct / 100) * 44; // percent from center
              const leftPct = 50 + r * Math.cos(rad);
              const topPct = 50 + r * Math.sin(rad);
              const color = opp.direction === "bullish" ? "#22C55E" : "#EF4444";
              const isSelected = selectedOpp?.opportunity_id === opp.opportunity_id;
              return (
                <button
                  key={opp.opportunity_id}
                  type="button"
                  onClick={() => setSelectedOpp(opp)}
                  title={`${opp.symbol} (${opp.direction}) — Quality ${opp.signal_quality_score}`}
                  style={{
                    position: "absolute",
                    left: `${leftPct}%`,
                    top: `${topPct}%`,
                    transform: "translate(-50%, -50%)",
                    zIndex: 5,
                    background: "rgba(7, 20, 38, 0.92)",
                    border: `1.5px solid ${color}`,
                    color: "#F8FAFC",
                    borderRadius: 999,
                    padding: "3px 7px",
                    fontSize: 10,
                    fontWeight: 700,
                    cursor: "pointer",
                    boxShadow: isSelected ? `0 0 18px ${color}` : `0 0 8px ${color}66`,
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 4,
                  }}
                >
                  <span
                    className={!reduced ? "cy-blip-pulse" : ""}
                    style={{ width: 6, height: 6, borderRadius: 999, background: color }}
                  />
                  {opp.symbol}
                </button>
              );
            })}
          </div>

          {/* Telemetry Footer */}
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "center",
              gap: 14,
              marginTop: 16,
              fontSize: 12,
              color: "var(--cy-text-secondary)",
            }}
          >
            <span>
              Scanned: <strong style={{ color: "#F8FAFC" }}>{scanData?.instruments_scanned ?? 0}</strong> /{" "}
              {scanData?.instruments_requested ?? 0}
            </span>
            <span>
              Strongest: <strong style={{ color: "#22C55E" }}>{scanData?.strongest_currency ?? "—"}</strong>
            </span>
            <span>
              Weakest: <strong style={{ color: "#EF4444" }}>{scanData?.weakest_currency ?? "—"}</strong>
            </span>
            <span>
              Opportunities: <strong style={{ color: "#00D5EB" }}>{opportunities.length}</strong>
            </span>
          </div>
        </div>

        {/* Opportunity Detail / Inspector Panel */}
        <div className="cy-card" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>
            {selectedOpp ? `${selectedOpp.symbol} Opportunity Breakdown` : "Scanner Telemetry & Details"}
          </h3>

          {selectedOpp ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 10, fontSize: 13 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <span className={`cy-badge ${selectedOpp.direction === "bullish" ? "cy-badge-green" : "cy-badge-red"}`}>
                  {selectedOpp.direction} · {selectedOpp.timeframe}
                </span>
                <span className="cy-badge cy-badge-cyan">
                  Quality {selectedOpp.signal_quality_score}
                </span>
              </div>
              <div className="cy-card-elevated cy-tabular" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, fontSize: 12.5 }}>
                <div>
                  <span style={{ color: "var(--cy-text-secondary)" }}>Entry:</span> {selectedOpp.entry_price}
                </div>
                <div>
                  <span style={{ color: "var(--cy-text-secondary)" }}>R:R:</span> {selectedOpp.risk_reward_ratio}:1
                </div>
                <div>
                  <span style={{ color: "var(--cy-text-secondary)" }}>Stop Loss:</span> {selectedOpp.stop_loss}
                </div>
                <div>
                  <span style={{ color: "var(--cy-text-secondary)" }}>Take Profit:</span> {selectedOpp.take_profit}
                </div>
                <div>
                  <span style={{ color: "var(--cy-text-secondary)" }}>Spread:</span> {selectedOpp.spread_pips}p
                </div>
                <div>
                  <span style={{ color: "var(--cy-text-secondary)" }}>Freshness:</span> {selectedOpp.data_freshness_seconds}s
                </div>
              </div>
              <div style={{ fontSize: 12.5, color: "#CBD5E1", lineHeight: 1.5 }}>
                <strong>Strategy:</strong> {selectedOpp.strategy_id} (v{selectedOpp.strategy_version})
                <br />
                <strong>Regime:</strong> {selectedOpp.market_regime} · <strong>Session:</strong>{" "}
                {selectedOpp.session_context}
                <br />
                <strong>Rationale:</strong> {selectedOpp.explanation}
              </div>
              <div
                style={{
                  fontSize: 12,
                  color: "#FCD34D",
                  background: "rgba(245,158,11,0.1)",
                  border: "1px solid rgba(245,158,11,0.3)",
                  padding: 8,
                  borderRadius: 8,
                }}
              >
                <ShieldCheck size={13} style={{ verticalAlign: "middle", marginRight: 5 }} />
                {selectedOpp.risk_assessment} {selectedOpp.quality_disclaimer}
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                {onSelectSymbol && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-primary"
                    style={{ flex: 1, fontSize: 12.5 }}
                    onClick={() => onSelectSymbol(selectedOpp.symbol)}
                  >
                    Open in Trade Ticket
                  </button>
                )}
                {onAddWatchlist && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ fontSize: 12.5 }}
                    onClick={() => onAddWatchlist(selectedOpp.symbol)}
                  >
                    <Plus size={14} /> Watchlist
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div style={{ fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.55 }}>
              {opportunities.length === 0 ? (
                <p style={{ margin: 0 }}>
                  No validated strategy signals met all regime, spread, and freshness filters on the
                  latest scan. CYRVANTA Radar strictly refuses to invent opportunities.
                </p>
              ) : (
                <p style={{ margin: 0 }}>
                  Click any blip on the holographic radar or row below to inspect entry/SL/TP,
                  regime context, spread freshness, and risk assessment.
                </p>
              )}
              {(scanData?.data_quality_issues?.length ?? 0) > 0 && (
                <div
                  style={{
                    marginTop: 12,
                    padding: 10,
                    borderRadius: 10,
                    background: "rgba(245,158,11,0.12)",
                    border: "1px solid rgba(245,158,11,0.3)",
                    color: "#FDE68A",
                    fontSize: 12,
                  }}
                >
                  <AlertTriangle size={13} style={{ verticalAlign: "middle", marginRight: 6 }} />
                  {scanData.data_quality_issues.length} data-quality / stale-data warning(s) flagged.
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Ranked Opportunity Table */}
      <div className="cy-card">
        <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Ranked Validated Opportunities</h3>
        {opportunities.length === 0 ? (
          <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>
            Zero validated opportunities at this candle close. Try expanding to All Enabled Pairs (43) or Multi-Timeframe mode.
          </p>
        ) : (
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
                  <th>Spread</th>
                  <th>Freshness</th>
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
                    <td>{o.strategy_id}</td>
                    <td style={{ color: "var(--cy-text-secondary)" }}>{o.market_regime}</td>
                    <td style={{ color: "#00D5EB", fontWeight: 700 }}>{o.signal_quality_score}</td>
                    <td>{o.spread_pips}p</td>
                    <td>{o.data_freshness_seconds}s</td>
                    <td>
                      <button
                        type="button"
                        className="cy-btn cy-btn-secondary"
                        style={{ padding: "5px 10px", fontSize: 12 }}
                        onClick={() => setSelectedOpp(o)}
                      >
                        Inspect
                      </button>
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
