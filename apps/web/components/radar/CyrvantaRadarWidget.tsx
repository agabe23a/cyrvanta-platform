"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Play,
  Pause,
  RefreshCw,
  Plus,
  ShieldCheck,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Lock,
  Search,
  Zap,
  Volume2,
  VolumeX,
  Bell,
  Layers,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { useInView, useReducedMotion } from "@/hooks/useMotion";
import { useAPlusSound } from "@/hooks/useAPlusSound";

const GRADE_STYLE: Record<string, { badge: string; color: string; label: string }> = {
  "A+": { badge: "cy-badge-green", color: "#22C55E", label: "A+ CONFIRMED" },
  A: { badge: "cy-badge-cyan", color: "#00D5EB", label: "GRADE A SETUP" },
  B: { badge: "cy-badge-amber", color: "#F59E0B", label: "GRADE B WATCH" },
  Monitoring: { badge: "cy-badge-neutral", color: "#94A3B8", label: "MONITORING" },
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
  onOneClickOrder,
  onScalpBurst,
}: {
  scanData: any;
  config: any;
  loading?: boolean;
  onRefresh: () => void;
  onAction: (action: "start" | "pause" | "resume") => void;
  onConfigChange: (patch: any) => void;
  onAddWatchlist?: (symbol: string) => void;
  onSelectSymbol?: (symbol: string) => void;
  onOneClickOrder?: (payload: {
    symbol: string;
    side: "buy" | "sell";
    stop_loss: number;
    take_profit: number;
    setup_grade: string;
    confluence_pct: number;
    strict_a_plus_only: boolean;
    strategy_id: string;
    rationale: string;
  }) => Promise<void>;
  onScalpBurst?: (payload: {
    symbol: string;
    side: "buy" | "sell";
    stop_loss: number;
    setup_grade: string;
    confluence_pct: number;
  }) => Promise<void>;
}) {
  const radarRef = useRef<HTMLDivElement>(null);
  const inView = useInView(radarRef);
  const reduced = useReducedMotion();
  const {
    soundEnabled,
    toggleSound,
    playAPlusChime,
    pushEnabled,
    togglePushNotifications,
    notifyAPlusSetup,
  } = useAPlusSound();
  const seenAPlusRef = useRef<Set<string>>(new Set());
  const [selectedSymbol, setSelectedSymbol] = useState<string | null>(null);
  const [strictOnly, setStrictOnly] = useState(true);
  const [orderBusy, setOrderBusy] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [gradeFilter, setGradeFilter] = useState<string>("ALL");

  const status = scanData?.scanner_status ?? config?.status ?? "idle";
  const opportunities: any[] = scanData?.opportunities ?? [];
  const scannedInstruments: any[] = scanData?.scanned_instruments ?? [];
  const gradeCounts = scanData?.grade_counts ?? { "A+": 0, A: 0, B: 0, Monitoring: 0 };
  const isActivelySweeping = status === "scanning" && inView && !reduced;

  // Trigger audio chime + background OS notification STRICTLY for newly detected Grade A+ setups
  useEffect(() => {
    const newAPlus: any[] = [];
    for (const o of opportunities) {
      if (o?.setup_grade === "A+" && o?.recommended_side && o.recommended_side !== "neutral") {
        const key = `${o.symbol}:${o.recommended_side}`;
        if (!seenAPlusRef.current.has(key)) {
          seenAPlusRef.current.add(key);
          newAPlus.push(o);
        }
      }
    }
    if (newAPlus.length > 0) {
      playAPlusChime();
      for (const item of newAPlus.slice(0, 2)) {
        notifyAPlusSetup(item.symbol, item.recommended_side, Number(item.confluence_pct ?? 85));
      }
    }
  }, [opportunities, playAPlusChime, notifyAPlusSetup]);

  // Auto-focus highest-graded active setup around the spinning Radar dial unless user clicked a specific blip
  const activeItem = useMemo(() => {
    if (selectedSymbol) {
      const opp = opportunities.find((o) => o.symbol === selectedSymbol);
      if (opp) return opp;
      const row = scannedInstruments.find((r) => r.symbol === selectedSymbol);
      if (row) return row;
    }
    return opportunities[0] || scannedInstruments[0] || null;
  }, [selectedSymbol, opportunities, scannedInstruments]);

  const filteredMatrix = useMemo(() => {
    const q = searchQuery.trim().toUpperCase();
    return scannedInstruments.filter((row) => {
      if (q && !String(row.symbol).toUpperCase().includes(q) && !String(row.asset_class || "").toUpperCase().includes(q)) {
        return false;
      }
      if (gradeFilter !== "ALL" && row.setup_grade !== gradeFilter) return false;
      return true;
    });
  }, [scannedInstruments, searchQuery, gradeFilter]);

  const statusBadgeClass =
    status === "scanning"
      ? "cy-badge-cyan"
      : status === "paused"
        ? "cy-badge-amber"
        : status === "disconnected" || status === "stale_data"
          ? "cy-badge-red"
          : "cy-badge-neutral";

  const activeGrade = activeItem?.setup_grade || "Monitoring";
  const activeGradeMeta = GRADE_STYLE[activeGrade] || GRADE_STYLE.Monitoring;
  const activeSide: "buy" | "sell" | "neutral" = activeItem?.recommended_side || "neutral";
  const canExecuteActive =
    Boolean(onOneClickOrder) &&
    activeSide !== "neutral" &&
    (!strictOnly || activeGrade === "A+") &&
    Number(activeItem?.stop_loss || 0) > 0 &&
    Number(activeItem?.take_profit || 0) > 0;

  async function fireOneClick(item: any) {
    if (!onOneClickOrder || !item || item.recommended_side === "neutral") return;
    setOrderBusy(true);
    try {
      await onOneClickOrder({
        symbol: item.symbol,
        side: item.recommended_side,
        stop_loss: Number(item.stop_loss),
        take_profit: Number(item.take_profit),
        setup_grade: item.setup_grade || "A",
        confluence_pct: Number(item.confluence_pct || 0),
        strict_a_plus_only: strictOnly,
        strategy_id: item.strategy_id || "multi_strategy_confluence",
        rationale: item.one_click_rationale || item.explanation || "",
      });
    } finally {
      setOrderBusy(false);
    }
  }

  return (
    <div ref={radarRef} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Institutional Radar Control Header */}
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
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <h2 style={{ margin: 0, fontSize: 16.5, fontFamily: "var(--cy-font-display)" }}>
                CYRVANTA RADAR
              </h2>
              <span className={`cy-badge ${statusBadgeClass}`}>{status}</span>
              <span className="cy-badge cy-badge-green">A+: {gradeCounts["A+"] ?? 0}</span>
              <span className="cy-badge cy-badge-cyan">A: {gradeCounts.A ?? 0}</span>
              <span className="cy-badge cy-badge-amber">B: {gradeCounts.B ?? 0}</span>
            </div>
            <p style={{ margin: "3px 0 0", fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Multi-Strategy Weighted Confluence across 112 global instruments · Zero fabricated signals · Strict Risk-Checked Execution
            </p>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button
              type="button"
              className={`cy-btn ${soundEnabled ? "cy-btn-secondary" : "cy-btn-secondary"}`}
              style={{
                padding: "7px 11px",
                fontSize: 12,
                borderColor: soundEnabled ? "rgba(34,197,94,0.45)" : undefined,
              }}
              onClick={() => {
                toggleSound();
                if (!soundEnabled) playAPlusChime(true);
              }}
              title="Audio chime triggers strictly on Grade A+ confirmed setups only"
            >
              {soundEnabled ? <Volume2 size={13} color="#4ADE80" /> : <VolumeX size={13} color="#94A3B8" />}
              {soundEnabled ? "A+ Sound: ON" : "A+ Sound: OFF"}
            </button>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{
                padding: "7px 11px",
                fontSize: 12,
                borderColor: pushEnabled ? "rgba(0,213,235,0.5)" : undefined,
              }}
              onClick={() => togglePushNotifications()}
              title="Background OS desktop push notifications strictly for Grade A+ confirmed setups"
            >
              <Bell size={12} color={pushEnabled ? "#00D5EB" : "#94A3B8"} />
              {pushEnabled ? "A+ Push: ON" : "A+ Push: OFF"}
            </button>
            <button
              type="button"
              className={`cy-btn ${strictOnly ? "cy-btn-primary" : "cy-btn-secondary"}`}
              style={{ padding: "7px 11px", fontSize: 12 }}
              onClick={() => setStrictOnly((v) => !v)}
              title="Strict Confirmed Order Mode permits One-Click execution ONLY on Grade A+ confirmed setups"
            >
              <Lock size={12} /> {strictOnly ? "Strict A+ Lock: ON" : "Strict A+ Lock: OFF"}
            </button>
            {status === "paused" ? (
              <button
                type="button"
                className="cy-btn cy-btn-primary"
                style={{ padding: "7px 12px", fontSize: 12 }}
                onClick={() => onAction("resume")}
              >
                <Play size={13} /> Resume
              </button>
            ) : (
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: "7px 12px", fontSize: 12 }}
                onClick={() => onAction("pause")}
              >
                <Pause size={13} /> Pause
              </button>
            )}
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 12px", fontSize: 12 }}
              onClick={onRefresh}
              disabled={loading}
            >
              <RefreshCw size={13} className={loading && !reduced ? "cy-orbit-spin" : ""} />{" "}
              {loading ? "Scanning..." : "Scan Now"}
            </button>
          </div>
        </div>

        {/* Filter Bar */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(155px, 1fr))",
            gap: 10,
            marginTop: 12,
          }}
        >
          <div>
            <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Global Instrument Universe
            </label>
            <select
              className="cy-select"
              style={{ padding: "7px 10px", fontSize: 12.5 }}
              value={config?.instrument_group ?? "majors"}
              onChange={(e) => onConfigChange({ instrument_group: e.target.value })}
            >
              <option value="majors">Forex Majors (7)</option>
              <option value="minors">Forex Minors &amp; Crosses (21)</option>
              <option value="exotics">Forex Exotics (15)</option>
              <option value="forex">All Forex Pairs (62)</option>
              <option value="commodities">Metals &amp; Commodities (14)</option>
              <option value="indices">Global Equity Indices (16)</option>
              <option value="crypto">Digital Assets / Crypto (20)</option>
              <option value="all_global">All Global Markets (112)</option>
            </select>
          </div>
          <div>
            <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
              Min Confluence Acceptance
            </label>
            <select
              className="cy-select"
              style={{ padding: "7px 10px", fontSize: 12.5 }}
              value={String(config?.min_confluence_pct ?? 70)}
              onChange={(e) => onConfigChange({ min_confluence_pct: Number(e.target.value) })}
            >
              <option value="60">60% Balanced Ensemble</option>
              <option value="70">70% Institutional Standard</option>
              <option value="76">76% High-Conviction A+</option>
              <option value="82">82% Ultra-Strict Desk</option>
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
              Market Regime Filter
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

      {/* Main Radar Band: Precision Dial + Right-Beside One-Click Confirmed Execution Card */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(320px, 1fr))",
          gap: 14,
          alignItems: "stretch",
        }}
      >
        {/* Left: Compact Spinning Radar + Macro Telemetry */}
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
          <div
            style={{
              position: "relative",
              width: 192,
              height: 192,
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
            <div style={{ position: "absolute", left: "50%", top: 0, bottom: 0, width: 1, background: "rgba(0, 213, 235, 0.14)" }} />
            <div style={{ position: "absolute", top: "50%", left: 0, right: 0, height: 1, background: "rgba(0, 213, 235, 0.14)" }} />

            <div
              className={`cy-radar-sweep ${isActivelySweeping ? "" : "paused"}`}
              style={{
                position: "absolute",
                inset: 0,
                borderRadius: "9999px",
                background:
                  "conic-gradient(from 0deg, rgba(0, 213, 235, 0.38) 0deg, rgba(0, 213, 235, 0.08) 42deg, transparent 78deg)",
                opacity: status === "disconnected" ? 0.1 : 1,
              }}
            />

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

            {scannedInstruments.slice(0, 28).map((row) => {
              const rad = ((row.radar_angle_deg ?? 0) * Math.PI) / 180;
              const r = ((row.radar_radius_pct ?? 78) / 100) * 43;
              const leftPct = 50 + r * Math.cos(rad);
              const topPct = 50 + r * Math.sin(rad);
              const isSelected = activeItem?.symbol === row.symbol;
              const dotColor =
                row.setup_grade === "A+"
                  ? "#22C55E"
                  : row.setup_grade === "A"
                    ? "#00D5EB"
                    : row.setup_grade === "B"
                      ? "#F59E0B"
                      : "#64748B";
              return (
                <button
                  key={`blip-${row.symbol}`}
                  type="button"
                  onClick={() => setSelectedSymbol(row.symbol)}
                  title={`${row.symbol} · ${row.setup_grade} (${row.confluence_pct}%) · ${String(row.recommended_side || "neutral").toUpperCase()}`}
                  style={{
                    position: "absolute",
                    left: `${leftPct}%`,
                    top: `${topPct}%`,
                    transform: "translate(-50%, -50%)",
                    width: isSelected ? 13 : row.setup_grade === "A+" ? 10 : 7,
                    height: isSelected ? 13 : row.setup_grade === "A+" ? 10 : 7,
                    borderRadius: "9999px",
                    background: dotColor,
                    border: isSelected ? "2px solid #FFFFFF" : "1px solid rgba(7,20,38,0.9)",
                    boxShadow: `0 0 ${isSelected ? 14 : 8}px ${dotColor}`,
                    cursor: "pointer",
                    padding: 0,
                    zIndex: isSelected ? 8 : 5,
                  }}
                />
              );
            })}
          </div>

          {/* Crisp Telemetry Grid beside the dial */}
          <div style={{ flex: 1, minWidth: 190, display: "grid", gap: 8 }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div className="cy-card-elevated" style={{ padding: 10 }}>
                <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>SCANNED LIVE</div>
                <div style={{ fontSize: 18, fontWeight: 800, marginTop: 2 }}>
                  {scanData?.instruments_scanned ?? 0}
                  <span style={{ fontSize: 11, color: "var(--cy-text-secondary)", fontWeight: 500 }}>
                    /{scanData?.instruments_requested ?? 0}
                  </span>
                </div>
              </div>
              <div className="cy-card-elevated" style={{ padding: 10 }}>
                <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>A+ CONFIRMED</div>
                <div style={{ fontSize: 18, fontWeight: 800, marginTop: 2, color: "#4ADE80" }}>
                  {gradeCounts["A+"] ?? 0}
                  <span style={{ fontSize: 11, color: "#00D5EB", fontWeight: 600 }}>
                    {" "}· A:{gradeCounts.A ?? 0}
                  </span>
                </div>
              </div>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              <div className="cy-card-elevated" style={{ padding: 10 }}>
                <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>STRONGEST CCY</div>
                <div style={{ fontSize: 15, fontWeight: 800, marginTop: 2, color: "#4ADE80" }}>
                  {scanData?.strongest_currency ?? "—"}
                </div>
              </div>
              <div className="cy-card-elevated" style={{ padding: 10 }}>
                <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>WEAKEST CCY</div>
                <div style={{ fontSize: 15, fontWeight: 800, marginTop: 2, color: "#F87171" }}>
                  {scanData?.weakest_currency ?? "—"}
                </div>
              </div>
            </div>
            <div style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "flex", gap: 10, flexWrap: "wrap" }}>
              <span><strong style={{ color: "#22C55E" }}>● A+</strong> Confirmed</span>
              <span><strong style={{ color: "#00D5EB" }}>● A</strong> High-Conviction</span>
              <span><strong style={{ color: "#F59E0B" }}>● B</strong> Watch</span>
              <span><strong style={{ color: "#64748B" }}>●</strong> Monitoring</span>
            </div>
          </div>
        </div>

        {/* Right: Around-Scanner One-Click BUY/SELL Confirmed Execution & Rationale Panel */}
        <div className="cy-card" style={{ padding: 16, display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12 }}>
          {activeItem ? (
            <>
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span style={{ fontSize: 19, fontWeight: 800, fontFamily: "var(--cy-font-display)" }}>
                      {activeItem.symbol}
                    </span>
                    <span className={`cy-badge ${activeGradeMeta.badge}`}>{activeGradeMeta.label}</span>
                    {activeSide !== "neutral" && (
                      <span className={`cy-badge ${activeSide === "buy" ? "cy-badge-green" : "cy-badge-red"}`}>
                        {activeSide.toUpperCase()} BIAS
                      </span>
                    )}
                  </div>
                  <span style={{ fontSize: 12.5, fontWeight: 700, color: activeGradeMeta.color }}>
                    {Number(activeItem.confluence_pct ?? 0).toFixed(0)}% Confluence ({activeItem.strategies_aligned ?? 0}/
                    {activeItem.strategies_total ?? 6})
                  </span>
                </div>

                {/* Confluence Meter */}
                <div style={{ height: 6, borderRadius: 999, background: "rgba(148,163,184,0.16)", marginTop: 8, overflow: "hidden" }}>
                  <div
                    style={{
                      width: `${Math.min(100, Number(activeItem.confluence_pct ?? 0))}%`,
                      height: "100%",
                      background: activeGradeMeta.color,
                      borderRadius: 999,
                      transition: "width 260ms ease",
                    }}
                  />
                </div>

                {/* Plain-English Strategy Rationale */}
                <div
                  className="cy-card-elevated"
                  style={{ marginTop: 10, padding: 10, fontSize: 12.5, lineHeight: 1.5, color: "#E2E8F0" }}
                >
                  <div style={{ fontSize: 10.5, fontWeight: 700, color: "#00D5EB", marginBottom: 4, letterSpacing: "0.06em" }}>
                    WHY THIS SIGNAL WAS SELECTED
                  </div>
                  {activeItem.one_click_rationale || activeItem.explanation || activeItem.setup_note}
                </div>

                {/* Aligned Institutional Strategy Chips */}
                {(activeItem.aligned_strategy_names ?? []).length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                    {(activeItem.aligned_strategy_names ?? []).map((name: string) => (
                      <span key={name} className="cy-badge cy-badge-cyan" style={{ fontSize: 10 }}>
                        <CheckCircle2 size={10} /> {name}
                      </span>
                    ))}
                  </div>
                )}

                {/* Pre-computed Risk-Disciplined Execution Levels */}
                {activeSide !== "neutral" && Number(activeItem.stop_loss || 0) > 0 && (
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(4, minmax(0, 1fr))",
                      gap: 8,
                      marginTop: 10,
                      fontSize: 11.5,
                    }}
                  >
                    <div className="cy-card-elevated" style={{ padding: 7 }}>
                      <div style={{ color: "var(--cy-text-secondary)", fontSize: 10 }}>ENTRY</div>
                      <div style={{ fontWeight: 700 }}>{activeItem.entry_price}</div>
                    </div>
                    <div className="cy-card-elevated" style={{ padding: 7 }}>
                      <div style={{ color: "var(--cy-text-secondary)", fontSize: 10 }}>STOP LOSS</div>
                      <div style={{ fontWeight: 700, color: "#F87171" }}>{activeItem.stop_loss}</div>
                    </div>
                    <div className="cy-card-elevated" style={{ padding: 7 }}>
                      <div style={{ color: "var(--cy-text-secondary)", fontSize: 10 }}>TAKE PROFIT</div>
                      <div style={{ fontWeight: 700, color: "#4ADE80" }}>{activeItem.take_profit}</div>
                    </div>
                    <div className="cy-card-elevated" style={{ padding: 7 }}>
                      <div style={{ color: "var(--cy-text-secondary)", fontSize: 10 }}>TARGET R:R</div>
                      <div style={{ fontWeight: 700, color: "#00D5EB" }}>{activeItem.risk_reward_ratio}R</div>
                    </div>
                  </div>
                )}
              </div>

              {/* One-Click Risk-Checked Execution Controls */}
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                {activeSide !== "neutral" ? (
                  <button
                    type="button"
                    disabled={!canExecuteActive || orderBusy}
                    className={`cy-btn ${activeSide === "buy" ? "cy-btn-buy" : "cy-btn-sell"}`}
                    style={{ flex: 1, minWidth: 190, fontSize: 13 }}
                    onClick={() => fireOneClick(activeItem)}
                  >
                    <Zap size={14} />
                    {orderBusy
                      ? "Validating 17 Risk Rules & Executing..."
                      : !canExecuteActive && strictOnly
                        ? `Grade ${activeGrade} — Unlock Strict A+ to Trade`
                        : `One-Click ${activeSide.toUpperCase()} ${activeItem.symbol} (${activeGrade} Demo)`}
                  </button>
                ) : (
                  <div
                    style={{
                      flex: 1,
                      fontSize: 12,
                      color: "var(--cy-text-secondary)",
                      display: "flex",
                      alignItems: "center",
                      gap: 6,
                    }}
                  >
                    <ShieldCheck size={14} color="#00D5EB" />
                    Neutral / Monitoring — click any green (A+) or cyan (A) blip to inspect &amp; trade.
                  </div>
                )}

                {activeSide !== "neutral" && onScalpBurst && (
                  <button
                    type="button"
                    disabled={activeGrade !== "A+" || orderBusy || Number(activeItem?.stop_loss || 0) <= 0}
                    className="cy-btn cy-btn-secondary"
                    style={{
                      padding: "9px 12px",
                      fontSize: 12,
                      borderColor: activeGrade === "A+" ? "rgba(0,213,235,0.55)" : undefined,
                    }}
                    title="Split single-trade risk budget into 4 staggered micro-scalp legs (strict A+ only) with Immediate-Cut guard"
                    onClick={async () => {
                      setOrderBusy(true);
                      try {
                        await onScalpBurst({
                          symbol: activeItem.symbol,
                          side: activeSide,
                          stop_loss: Number(activeItem.stop_loss),
                          setup_grade: activeGrade,
                          confluence_pct: Number(activeItem.confluence_pct || 0),
                        });
                      } finally {
                        setOrderBusy(false);
                      }
                    }}
                  >
                    <Layers size={13} color="#00D5EB" /> 4-Leg A+ Scalp
                  </button>
                )}

                {onSelectSymbol && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "9px 12px", fontSize: 12 }}
                    onClick={() => onSelectSymbol(activeItem.symbol)}
                  >
                    Open Desk <ArrowUpRight size={13} />
                  </button>
                )}
                {onAddWatchlist && (
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "9px 10px", fontSize: 12 }}
                    title="Add to Watchlist"
                    onClick={() => onAddWatchlist(activeItem.symbol)}
                  >
                    <Plus size={13} />
                  </button>
                )}
              </div>
            </>
          ) : (
            <div style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>
              Click Scan Now to evaluate live multi-strategy confluence across the selected universe.
            </div>
          )}

          {(scanData?.data_quality_issues ?? []).length > 0 && (
            <div
              style={{
                padding: "7px 10px",
                borderRadius: 8,
                background: "rgba(245,158,11,0.12)",
                border: "1px solid rgba(245,158,11,0.3)",
                fontSize: 11.5,
                color: "#FCD34D",
                display: "flex",
                alignItems: "center",
                gap: 6,
              }}
            >
              <AlertTriangle size={13} />
              {scanData.data_quality_issues.length} spread / freshness filter notice(s).
            </div>
          )}
        </div>
      </div>

      {/* Graded Multi-Asset Telemetry Matrix (Natural Page Scroll — Zero Nested Scroll Traps!) */}
      <div className="cy-card">
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            flexWrap: "wrap",
            gap: 10,
            marginBottom: 12,
          }}
        >
          <div>
            <h3 style={{ margin: 0, fontSize: 15 }}>
              Live Graded Confluence Matrix ({filteredMatrix.length})
            </h3>
            <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
              Ranked by Setup Grade &amp; Weighted Strategy Confluence · Click any row to focus on Radar
            </span>
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
            {["ALL", "A+", "A", "B", "Monitoring"].map((g) => (
              <button
                key={g}
                type="button"
                className={`cy-btn ${gradeFilter === g ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "5px 10px", fontSize: 11.5 }}
                onClick={() => setGradeFilter(g)}
              >
                {g}
              </button>
            ))}
            <div style={{ position: "relative" }}>
              <Search
                size={13}
                color="#94A3B8"
                style={{ position: "absolute", left: 9, top: "50%", transform: "translateY(-50%)" }}
              />
              <input
                className="cy-input"
                placeholder="Search symbol..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                style={{ padding: "5px 10px 5px 28px", fontSize: 12, width: 145 }}
              />
            </div>
          </div>
        </div>

        <div className="cy-table-wrap">
          <table className="cy-table">
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Grade</th>
                <th>Confluence</th>
                <th>Bias</th>
                <th>Price / Spread</th>
                <th>H4 ADX / M15 RSI</th>
                <th>Regime</th>
                <th>One-Click Action</th>
              </tr>
            </thead>
            <tbody>
              {filteredMatrix.slice(0, 60).map((row) => {
                const gm = GRADE_STYLE[row.setup_grade] || GRADE_STYLE.Monitoring;
                const rowExecutable =
                  Boolean(onOneClickOrder) &&
                  row.recommended_side !== "neutral" &&
                  (!strictOnly || row.setup_grade === "A+");
                return (
                  <tr
                    key={row.symbol}
                    onClick={() => setSelectedSymbol(row.symbol)}
                    style={{
                      cursor: "pointer",
                      background:
                        activeItem?.symbol === row.symbol ? "rgba(0, 213, 235, 0.08)" : undefined,
                    }}
                  >
                    <td>
                      <div style={{ fontWeight: 700 }}>{row.symbol}</div>
                      <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)", textTransform: "uppercase" }}>
                        {row.category}
                      </div>
                    </td>
                    <td>
                      <span className={`cy-badge ${gm.badge}`}>{row.setup_grade}</span>
                    </td>
                    <td>
                      <div style={{ fontWeight: 700, color: gm.color }}>
                        {Number(row.confluence_pct ?? 0).toFixed(0)}%
                      </div>
                      <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>
                        {row.strategies_aligned ?? 0}/6 aligned
                      </div>
                    </td>
                    <td>
                      <span
                        style={{
                          fontWeight: 700,
                          color:
                            row.recommended_side === "buy"
                              ? "#4ADE80"
                              : row.recommended_side === "sell"
                                ? "#F87171"
                                : "#94A3B8",
                        }}
                      >
                        {String(row.recommended_side || "neutral").toUpperCase()}
                      </span>
                    </td>
                    <td>
                      <div>{row.price}</div>
                      <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>
                        {row.spread_pips}p spread
                      </div>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      ADX <strong>{row.h4_adx}</strong> · RSI <strong>{row.m15_rsi}</strong>
                    </td>
                    <td style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                      {String(row.market_regime || "").replace(/_/g, " ")}
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <div style={{ display: "flex", gap: 6 }}>
                        {row.recommended_side !== "neutral" && onOneClickOrder && (
                          <button
                            type="button"
                            disabled={!rowExecutable || orderBusy}
                            className={`cy-btn ${row.recommended_side === "buy" ? "cy-btn-buy" : "cy-btn-sell"}`}
                            style={{ padding: "5px 9px", fontSize: 11.5 }}
                            onClick={() => fireOneClick(row)}
                          >
                            {row.recommended_side.toUpperCase()}
                          </button>
                        )}
                        {onSelectSymbol && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-secondary"
                            style={{ padding: "5px 8px", fontSize: 11.5 }}
                            onClick={() => onSelectSymbol(row.symbol)}
                          >
                            Desk
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
              {filteredMatrix.length === 0 && (
                <tr>
                  <td colSpan={8} style={{ textAlign: "center", color: "var(--cy-text-secondary)", padding: 20 }}>
                    No instruments match the current grade or search filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
