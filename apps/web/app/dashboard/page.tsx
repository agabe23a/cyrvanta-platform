"use client";

import React, { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ShieldCheck, BrainCircuit, Radar, CalendarDays, Activity, RefreshCw, Bot, Bell, Check, X } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { useToast } from "@/components/common/ToastProvider";
import {
  CyrvantaChartSkeleton,
  CyrvantaSkeleton,
  CyrvantaWorkspaceSkeleton,
} from "@/components/motion/CyrvantaLoader";

const EmergencyStopPanel = dynamic(
  () => import("@/components/risk/EmergencyStopPanel").then((m) => m.EmergencyStopPanel),
  { ssr: false, loading: () => <CyrvantaSkeleton height={110} /> },
);
const TradingViewChart = dynamic(
  () => import("@/components/charts/TradingViewChart").then((m) => m.TradingViewChart),
  { ssr: false, loading: () => <CyrvantaChartSkeleton height={380} /> },
);
import { KpiCountUp } from "@/components/motion/KpiCountUp";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useUrlParam } from "@/hooks/useUrlParam";

const TIMEFRAMES = ["M15", "M30", "H1", "H4", "D1"] as const;
const CAPITAL_PRESETS = [10, 50, 250, 1000, 10000];

export default function DashboardPage() {
  const router = useRouter();
  const toast = useToast();
  const { token, activeWorkspace } = useAuth();
  const [symbol, setSymbol] = useUrlParam<string>("symbol", "EURUSD");
  const [tf, setTf] = useUrlParam<string>("tf", "M15");
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState<any>(null);
  const [bars, setBars] = useState<any[]>([]);
  const [intel, setIntel] = useState<any>(null);
  const [radar, setRadar] = useState<any>(null);
  const [calendar, setCalendar] = useState<any>(null);
  const [observatory, setObservatory] = useState<any>(null);
  const [analytics, setAnalytics] = useState<any>(null);
  const [proposals, setProposals] = useState<any[]>([]);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [editingPos, setEditingPos] = useState<string | null>(null);
  const [editSl, setEditSl] = useState("");
  const [editTp, setEditTp] = useState("");
  const [customCap, setCustomCap] = useState("10");
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const ws = activeWorkspace.id;
      const [st, br, inRes, rad, cal, obs, an, propRes, altRes] = await Promise.all([
        cyrvantaApi.tradingStatus(token, ws),
        cyrvantaApi.bars(token, ws, symbol, tf, 80),
        cyrvantaApi.intelligence(token, ws, symbol),
        cyrvantaApi.radarScan(token, ws),
        cyrvantaApi.calendar(token, ws, { horizon: "weekly" }),
        cyrvantaApi.observatory(token, ws),
        cyrvantaApi.analyticsSummary(token, ws),
        cyrvantaApi.listProposals(token, ws, true),
        cyrvantaApi.listAlerts(token, ws),
      ]);
      setStatus(st);
      setBars(br.bars ?? []);
      setIntel(inRes);
      setRadar(rad.scan);
      setCalendar(cal);
      setObservatory(obs);
      setAnalytics(an.summary);
      setProposals(propRes.proposals ?? []);
      setAlerts(altRes.alerts ?? []);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace, symbol, tf]);

  useEffect(() => {
    loadAll().catch(() => {});
  }, [loadAll]);

  const acct = status?.account;
  const riskBadge = status?.risk_status ?? "safe";
  const riskClass =
    riskBadge === "safe" ? "cy-badge-green" : riskBadge === "elevated" ? "cy-badge-amber" : "cy-badge-red";

  const envUpper = activeWorkspace?.trading_environment === "live" ? "LIVE" : "DEMO";

  return (
    <AppShell
      title="Trading Command Dashboard"
      subtitle={`${envUpper === "LIVE" ? "Live broker workspace" : "Isolated demo workspace"} · $10+ adaptive position sizing`}
    >
      {feedback && (
        <div
          className="cy-card-elevated"
          style={{ marginBottom: 14, borderColor: "rgba(0,213,235,0.45)", fontSize: 13 }}
        >
          {feedback}
        </div>
      )}

      {/* Top KPI Strip */}
      {loading && !status ? (
        <CyrvantaWorkspaceSkeleton
          label={`Synchronizing live ${symbol} telemetry, 8-strategy Radar, Calendar & Risk Engine...`}
        />
      ) : (
        <>
      <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 16 }}>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>ACCOUNT EQUITY ({envUpper})</div>
          <div style={{ fontSize: 26, fontWeight: 800, marginTop: 4 }}>
            <KpiCountUp value={acct?.equity_usd ?? 0} prefix="$" decimals={2} />
          </div>
          <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
            Balance: ${(acct?.balance_usd ?? 0).toFixed(2)}
          </div>
        </div>

        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>TODAY&apos;S P/L</span>
            <span
              className="cy-pnl-dot"
              style={{
                background:
                  (acct?.daily_realized_pnl_usd ?? 0) + (acct?.daily_unrealized_pnl_usd ?? 0) >= 0
                    ? "#4ade80"
                    : "#f87171",
              }}
            />
          </div>
          <div
            style={{
              fontSize: 26,
              fontWeight: 800,
              marginTop: 4,
              color: (acct?.daily_realized_pnl_usd ?? 0) + (acct?.daily_unrealized_pnl_usd ?? 0) >= 0 ? "#4ade80" : "#f87171",
            }}
          >
            <KpiCountUp
              value={(acct?.daily_realized_pnl_usd ?? 0) + (acct?.daily_unrealized_pnl_usd ?? 0)}
              prefix="$"
              decimals={2}
              showSign
            />
          </div>
          <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
            Open Positions: {status?.open_positions?.length ?? 0}
          </div>
        </div>

        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>RISK STATUS</span>
            <span className={`cy-badge ${riskClass}`}>{riskBadge}</span>
          </div>
          <div style={{ fontSize: 26, fontWeight: 800, marginTop: 4 }}>
            <KpiCountUp
              value={
                acct
                  ? Math.max(
                      0,
                      ((acct.high_water_mark_equity_usd - acct.equity_usd) /
                        Math.max(1, acct.high_water_mark_equity_usd)) *
                        100,
                    )
                  : 0
              }
              suffix="%"
              decimals={2}
            />
          </div>
          <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>Current Drawdown</div>
        </div>

        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>WIN RATE / HEALTH</span>
            <span className={`cy-badge ${observatory?.overall_status === "operational" ? "cy-badge-green" : "cy-badge-amber"}`}>
              {observatory?.overall_status ?? "checking"}
            </span>
          </div>
          <div style={{ fontSize: 26, fontWeight: 800, marginTop: 4 }}>
            {analytics?.total_trades > 0 ? `${analytics.win_rate_pct}%` : "—"}
          </div>
          <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
            {analytics?.total_trades ?? 0} closed demo trades
          </div>
        </div>
      </div>

      {/* Autonomy Mode + Adaptive $10+ Demo Capital Strip */}
      <div className="cy-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 12 }}>
          <div>
            <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginBottom: 6 }}>
              AUTONOMY MODE (SERVER-ENFORCED)
            </div>
            <div style={{ display: "inline-flex", gap: 6 }}>
              {(["manual", "assisted", "autonomous"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  className={`cy-btn ${status?.autonomy_mode === m ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ padding: "7px 14px", fontSize: 12.5, textTransform: "capitalize" }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.updateMode(token, activeWorkspace.id, m, [
                      "eurusd_trend_following",
                      "multi_pair_trend_following",
                    ]);
                    setFeedback(`Autonomy mode switched to ${m.toUpperCase()}.`);
                    await loadAll();
                  }}
                >
                  {m}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginBottom: 6 }}>
              ADAPTIVE DEMO CAPITAL TESTER (WORKS DOWN TO $10)
            </div>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
              {CAPITAL_PRESETS.map((amt) => (
                <button
                  key={amt}
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "6px 10px", fontSize: 12 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.updateDemoCapital(token, activeWorkspace.id, amt, true);
                    setFeedback(`Demo balance adapted to $${amt.toLocaleString()} (adaptive nano/cent/standard sizing active).`);
                    await loadAll();
                  }}
                >
                  ${amt.toLocaleString()}
                </button>
              ))}
              <input
                className="cy-input"
                type="number"
                min={10}
                style={{ width: 84, padding: "6px 8px", fontSize: 12 }}
                value={customCap}
                onChange={(e) => setCustomCap(e.target.value)}
              />
              <button
                type="button"
                className="cy-btn cy-btn-primary"
                style={{ padding: "6px 12px", fontSize: 12 }}
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  const val = Math.max(10, Number(customCap) || 10);
                  await cyrvantaApi.updateDemoCapital(token, activeWorkspace.id, val, true);
                  setFeedback(`Demo balance set to $${val.toFixed(2)}.`);
                  await loadAll();
                }}
              >
                Apply
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Main Dashboard Grid */}
      <div className="cy-grid-dashboard">
        {/* Left Column: Chart + Open Positions */}
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                {["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "EURJPY", "GBPJPY"].map((s) => (
                  <button
                    key={s}
                    type="button"
                    className={`cy-btn ${symbol === s ? "cy-btn-primary" : "cy-btn-secondary"}`}
                    style={{ padding: "5px 10px", fontSize: 12 }}
                    onClick={() => setSymbol(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <div style={{ display: "flex", gap: 4 }}>
                {TIMEFRAMES.map((t) => (
                  <button
                    key={t}
                    type="button"
                    className={`cy-btn ${tf === t ? "cy-btn-primary" : "cy-btn-secondary"}`}
                    style={{ padding: "4px 9px", fontSize: 11.5 }}
                    onClick={() => setTf(t)}
                  >
                    {t}
                  </button>
                ))}
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "4px 8px" }}
                  onClick={() => loadAll()}
                  title="Refresh live data"
                >
                  <RefreshCw size={13} />
                </button>
              </div>
            </div>
            <TradingViewChart symbol={symbol} timeframe={tf} bars={bars} height={380} />
          </div>

          {/* Open Positions */}
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0, fontSize: 15 }}>Open Demo Positions</h3>
              <Link href="/trade" className="cy-btn cy-btn-primary" style={{ padding: "6px 12px", fontSize: 12 }}>
                + New Risk-Checked Order
              </Link>
            </div>
            {(status?.open_positions?.length ?? 0) === 0 ? (
              <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>
                No open demo positions. Visit the Trade Panel or CYRVANTA Radar to inspect risk-checked opportunities.
              </p>
            ) : (
              <div className="cy-table-wrap">
                <table className="cy-table cy-tabular">
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Type</th>
                      <th>Volume</th>
                      <th>Entry</th>
                      <th>Current</th>
                      <th>P/L</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {status.open_positions.map((pos: any) => (
                      <tr key={pos.position_id}>
                        <td style={{ fontWeight: 700 }}>{pos.symbol}</td>
                        <td>
                          <span className={`cy-badge ${pos.side === "buy" ? "cy-badge-green" : "cy-badge-red"}`}>
                            {pos.side}
                          </span>
                        </td>
                        <td>{pos.volume_lots}</td>
                        <td>{pos.entry_price}</td>
                        <td>{pos.current_price}</td>
                        <td style={{ color: pos.unrealized_pnl_usd >= 0 ? "#4ade80" : "#f87171", fontWeight: 700 }}>
                          {pos.unrealized_pnl_usd >= 0 ? "+" : ""}${pos.unrealized_pnl_usd.toFixed(2)}
                        </td>
                        <td>
                          {editingPos === pos.position_id ? (
                            <div style={{ display: "flex", gap: 4, flexWrap: "wrap", alignItems: "center" }}>
                              <input
                                className="cy-input"
                                style={{ width: 82, padding: "4px 6px", fontSize: 11.5 }}
                                placeholder="SL"
                                value={editSl}
                                onChange={(e) => setEditSl(e.target.value)}
                              />
                              <input
                                className="cy-input"
                                style={{ width: 82, padding: "4px 6px", fontSize: 11.5 }}
                                placeholder="TP"
                                value={editTp}
                                onChange={(e) => setEditTp(e.target.value)}
                              />
                              <button
                                type="button"
                                className="cy-btn cy-btn-primary"
                                style={{ padding: "4px 8px", fontSize: 11 }}
                                onClick={async () => {
                                  if (!token || !activeWorkspace) return;
                                  try {
                                    await cyrvantaApi.modifyPosition(token, activeWorkspace.id, pos.position_id, {
                                      stop_loss: editSl ? Number(editSl) : undefined,
                                      take_profit: editTp ? Number(editTp) : undefined,
                                    });
                                    setEditingPos(null);
                                    setFeedback(`Updated SL/TP on ${pos.symbol}.`);
                                    await loadAll();
                                  } catch (e: any) {
                                    setFeedback(e?.message || "Invalid SL/TP modification.");
                                  }
                                }}
                              >
                                Save
                              </button>
                              <button
                                type="button"
                                className="cy-btn cy-btn-secondary"
                                style={{ padding: "4px 7px", fontSize: 11 }}
                                onClick={() => setEditingPos(null)}
                              >
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <div style={{ display: "flex", gap: 6 }}>
                              <button
                                type="button"
                                className="cy-btn cy-btn-secondary"
                                style={{ padding: "5px 9px", fontSize: 11.5 }}
                                onClick={() => {
                                  setEditingPos(pos.position_id);
                                  setEditSl(pos.stop_loss ? String(pos.stop_loss) : "");
                                  setEditTp(pos.take_profit ? String(pos.take_profit) : "");
                                }}
                              >
                                Edit SL/TP
                              </button>
                              <button
                                type="button"
                                className="cy-btn cy-btn-danger"
                                style={{ padding: "5px 10px", fontSize: 11.5 }}
                                onClick={async () => {
                                  if (!token || !activeWorkspace) return;
                                  await cyrvantaApi.closePosition(token, activeWorkspace.id, pos.position_id);
                                  setFeedback(`Closed demo position ${pos.symbol}.`);
                                  await loadAll();
                                }}
                              >
                                Close
                              </button>
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Assisted Bot Queue, Radar Summary, AI Insights, Alerts, Upcoming Events, System Status & Emergency Stop */}
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {/* Assisted Bot Proposal Queue & Quick Cycle Runner */}
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 14 }}>
                <Bot size={16} color="#00D5EB" /> Automation & Proposals ({proposals.length})
              </span>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: "4px 9px", fontSize: 11.5 }}
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  const res = await cyrvantaApi.runBotCycle(token, activeWorkspace.id);
                  setFeedback(
                    `Bot cycle (${res.cycle.autonomy_mode}): ${res.cycle.opportunities_evaluated} signals checked, ${res.cycle.proposals_staged} staged, ${res.cycle.position_adjustments} SL/TP adjustments.`,
                  );
                  await loadAll();
                }}
              >
                Run Bot Cycle
              </button>
            </div>
            {proposals.length === 0 ? (
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
                No pending Assisted trade proposals. Configure trailing stops, MT5 logins & session rules in{" "}
                <Link href="/settings" style={{ color: "#00D5EB" }}>Settings Hub →</Link>
              </div>
            ) : (
              <div style={{ display: "grid", gap: 7 }}>
                {proposals.slice(0, 3).map((p: any) => (
                  <div key={p.proposal_id} className="cy-card-elevated" style={{ padding: "8px 10px", fontSize: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 5 }}>
                      <strong>{p.symbol} · {p.side.toUpperCase()}</strong>
                      <span className="cy-badge cy-badge-cyan">Q {p.signal_quality_score}</span>
                    </div>
                    <div style={{ color: "var(--cy-text-secondary)", fontSize: 11, marginBottom: 6 }}>
                      {p.strategy_id} · SL {p.stop_loss} · TP {p.take_profit}
                    </div>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="cy-btn cy-btn-buy"
                        style={{ flex: 1, padding: "4px 8px", fontSize: 11 }}
                        onClick={async () => {
                          if (!token || !activeWorkspace) return;
                          const res = await cyrvantaApi.approveProposal(token, activeWorkspace.id, p.proposal_id);
                          if (res.risk_approval?.approved) {
                            setFeedback(`Approved & executed proposal ${p.symbol} via Risk Engine.`);
                            toast.success(`Executed ${p.symbol} proposal.`, "Proposal Executed");
                          } else {
                            const reason = (res.risk_approval?.rejection_reasons ?? []).join(" | ") || res.proposal?.resolution_note || "Blocked by Risk Engine.";
                            setFeedback(`Blocked proposal ${p.symbol}: ${reason}`);
                            toast.notApplied(reason, "Risk Engine Blocked Proposal");
                          }
                          await loadAll();
                        }}
                      >
                        <Check size={12} /> Approve
                      </button>
                      <button
                        type="button"
                        className="cy-btn cy-btn-secondary"
                        style={{ flex: 1, padding: "4px 8px", fontSize: 11 }}
                        onClick={async () => {
                          if (!token || !activeWorkspace) return;
                          await cyrvantaApi.rejectProposal(token, activeWorkspace.id, p.proposal_id);
                          setFeedback(`Rejected proposal ${p.symbol}.`);
                          await loadAll();
                        }}
                      >
                        <X size={12} /> Reject
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
            {alerts.length > 0 && (
              <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid var(--cy-border-subtle)", fontSize: 11.5, color: "#CBD5E1", display: "flex", justifyContent: "space-between" }}>
                <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                  <Bell size={12} color="#F59E0B" /> {alerts.filter((a) => !a.triggered).length} Active Price Alerts
                </span>
                <Link href="/trade" style={{ color: "#00D5EB" }}>Manage →</Link>
              </div>
            )}
          </div>

          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 14 }}>
                <Radar size={16} color="#00D5EB" /> CYRVANTA Radar
              </span>
              <Link href="/radar" style={{ fontSize: 12, color: "#00D5EB" }}>Open Scanner →</Link>
            </div>
            <div style={{ fontSize: 12.5, color: "var(--cy-text-secondary)", marginBottom: 10 }}>
              Status: <strong style={{ color: "#F8FAFC" }}>{radar?.scanner_status ?? "—"}</strong> · Scanned{" "}
              <strong>{radar?.instruments_scanned ?? 0}</strong> pairs · Strongest:{" "}
              <strong style={{ color: "#4ade80" }}>{radar?.strongest_currency ?? "—"}</strong>
            </div>
            {(radar?.opportunities ?? []).slice(0, 3).map((opp: any) => (
              <div
                key={opp.opportunity_id}
                className="cy-card-elevated"
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6, padding: "8px 10px", fontSize: 12.5 }}
              >
                <div>
                  <strong>{opp.symbol}</strong>{" "}
                  <span className={`cy-badge ${opp.direction === "bullish" ? "cy-badge-green" : "cy-badge-red"}`}>
                    {opp.direction}
                  </span>
                </div>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "4px 8px", fontSize: 11 }}
                  onClick={() => router.push(`/trade?symbol=${opp.symbol}`)}
                >
                  Q {opp.signal_quality_score}
                </button>
              </div>
            ))}
          </div>

          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 14 }}>
                <BrainCircuit size={16} color="#00D5EB" /> Market Briefing
              </span>
              <span className="cy-badge cy-badge-neutral">Advisory Only</span>
            </div>
            <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 4 }}>
              {intel?.advisory_insight?.headline ?? "Analyzing Market Structure..."}
            </div>
            <p style={{ margin: "0 0 10px", fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
              {intel?.advisory_insight?.summary ?? "Loading regime context..."}
            </p>
            <Link href="/analyst" style={{ fontSize: 12.5, color: "#00D5EB" }}>
              Open Read-Only AI Analyst →
            </Link>
          </div>

          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 700, fontSize: 14 }}>
                <CalendarDays size={16} color="#F59E0B" /> Upcoming High-Impact Events
              </span>
              <Link href="/calendar" style={{ fontSize: 12, color: "#00D5EB" }}>Calendar →</Link>
            </div>
            {(calendar?.events ?? [])
              .filter((e: any) => e.impact === "high")
              .slice(0, 3)
              .map((ev: any) => (
                <div key={ev.event_id} style={{ padding: "6px 0", borderBottom: "1px solid rgba(30,58,95,0.45)", fontSize: 12 }}>
                  <div style={{ display: "flex", justifyContent: "space-between" }}>
                    <strong>{ev.currency} · {ev.title}</strong>
                    <span className="cy-badge cy-badge-red">HIGH</span>
                  </div>
                  <div style={{ color: "var(--cy-text-secondary)", fontSize: 11 }}>
                    Consensus: {ev.consensus ?? "—"} · Prev: {ev.previous ?? "—"}
                  </div>
                </div>
              ))}
          </div>

          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13.5, fontWeight: 600 }}>
                <Activity size={15} color="#22C55E" /> System Observatory
              </span>
              <Link href="/observatory" style={{ fontSize: 12, color: "#00D5EB" }}>
                {observatory?.overall_status?.toUpperCase() ?? "CHECKING"} →
              </Link>
            </div>
            <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 6 }}>
              <ShieldCheck size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
              Broker: {status?.broker_adapter ?? "simulated_demo"} ({status?.broker_healthy ? "Connected" : "Offline"})
            </div>
          </div>

          <EmergencyStopPanel
            active={Boolean(status?.emergency_stop_active)}
            reason={status?.emergency_stop_reason}
            onEngage={async (reason, flatten) => {
              if (!token || !activeWorkspace) return;
              await cyrvantaApi.emergencyStop(token, activeWorkspace.id, reason, flatten);
              setFeedback("EMERGENCY STOP ENGAGED — All trading halted server-side.");
              await loadAll();
            }}
            onReset={async (reenable, ack) => {
              if (!token || !activeWorkspace) return;
              await cyrvantaApi.resetHalt(token, activeWorkspace.id, reenable, ack);
              setFeedback("Emergency Stop reset cleanly.");
              await loadAll();
            }}
          />
        </div>
      </div>
        </>
      )}
    </AppShell>
  );
}
