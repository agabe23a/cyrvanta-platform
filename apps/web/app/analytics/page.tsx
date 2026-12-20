"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Download, FileJson, ShieldCheck, Fingerprint, ExternalLink, Activity, ClipboardCheck } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaWorkspaceSkeleton } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function AnalyticsPage() {
  const { token, activeWorkspace } = useAuth();
  const [summary, setSummary] = useState<any>(null);
  const [journal, setJournal] = useState<any>(null);
  const [passport, setPassport] = useState<any>(null);
  const [autopsy, setAutopsy] = useState<any>(null);
  const [shadow, setShadow] = useState<any>(null);
  const [tca, setTca] = useState<any>(null);
  const [twoWeek, setTwoWeek] = useState<any>(null);
  const [auditWindow, setAuditWindow] = useState(14);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [replays, setReplays] = useState<Record<string, any>>({});

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [sum, jrn, pp, aut, shd, tcaRes, twRes] = await Promise.all([
        cyrvantaApi.analyticsSummary(token, activeWorkspace.id),
        cyrvantaApi.analyticsJournal(token, activeWorkspace.id, search),
        cyrvantaApi.strategyPassport(token, activeWorkspace.id),
        cyrvantaApi.tradeAutopsy(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.shadowPlaybook(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.postTradeTca(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.twoWeekAudit(token, activeWorkspace.id, auditWindow, "all").catch(() => null),
      ]);
      setSummary(sum.summary);
      setJournal(jrn);
      setPassport(pp.passport);
      setAutopsy(aut);
      setShadow(shd);
      setTca(tcaRes);
      setTwoWeek(twRes?.report ?? null);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace, search, auditWindow]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const weekdays = Object.entries(summary?.pnl_by_weekday_usd ?? {});
  const maxAbs = Math.max(10, ...weekdays.map(([, v]) => Math.abs(Number(v))));

  return (
    <AppShell
      title="Analytics & Trading Intelligence Journal"
      subtitle="Transparent gross vs net performance, cost drag attribution & replayable trade timelines"
    >
      {loading && !summary ? (
        <CyrvantaWorkspaceSkeleton label="Computing gross vs net analytics, 2-Week audit, cost attribution & SHA-256 Strategy Passport..." />
      ) : (
        <>
      {/* Cryptographically Verified Strategy Passport */}
      {passport && (
        <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(34,197,94,0.4)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                <Fingerprint size={16} color="#00D5EB" /> Cryptographically Verified Strategy Passport ({passport.passport_id})
              </h3>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
                {passport.tamper_check_message} · Public Verification API: <code>/api/v1/passport/verify/{passport.passport_id}</code>
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <Link
                href={`/verify/${passport.passport_id}`}
                className="cy-btn cy-btn-secondary"
                style={{ padding: "5px 10px", fontSize: 11.5 }}
              >
                <ExternalLink size={12} /> Public Verification Page
              </Link>
              <span className={`cy-badge ${passport.chain_verified ? "cy-badge-green" : "cy-badge-red"}`}>
                <ShieldCheck size={12} /> {passport.chain_verified ? "SHA-256 CHAIN VERIFIED" : "TAMPER ALERT"}
              </span>
            </div>
          </div>
          <div className="cy-card-elevated cy-tabular" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10, fontSize: 12 }}>
            <div><span style={{ color: "var(--cy-text-secondary)" }}>Chain Links:</span> <strong>{passport.chain_length}</strong></div>
            <div><span style={{ color: "var(--cy-text-secondary)" }}>Environment:</span> <strong>{passport.trading_environment.toUpperCase()}</strong></div>
            <div><span style={{ color: "var(--cy-text-secondary)" }}>Sharpe:</span> <strong>{passport.sharpe_ratio}</strong></div>
            <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              <span style={{ color: "var(--cy-text-secondary)" }}>Root Hash:</span> <code>{passport.chain_root_hash.slice(0, 24)}…</code>
            </div>
          </div>
        </div>
      )}

      {/* Post-Trade Transaction Cost Analysis (TCA) & Implementation Shortfall */}
      {tca && (
        <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.35)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                <Activity size={16} color="#00D5EB" /> Post-Trade Transaction Cost Analysis (TCA)
              </h3>
              <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                Implementation Shortfall, Arrival-Price Slippage &amp; Broker Friction Attribution ({tca.trade_count} trades)
              </div>
            </div>
            <span className={`cy-badge ${tca.execution_grade === "A" || tca.execution_grade === "B" ? "cy-badge-green" : "cy-badge-amber"}`}>
              EXECUTION GRADE: {tca.execution_grade}
            </span>
          </div>
          <div
            className="cy-tabular"
            style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 8, marginBottom: 10 }}
          >
            <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>TOTAL COST DRAG</div>
              <div style={{ fontSize: 15, fontWeight: 700 }}>${Number(tca.total_cost_drag_usd ?? 0).toFixed(2)}</div>
            </div>
            <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>AVG SHORTFALL</div>
              <div style={{ fontSize: 15, fontWeight: 700 }}>{Number(tca.avg_shortfall_bps ?? 0).toFixed(2)} bps</div>
            </div>
            <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>AVG SLIPPAGE</div>
              <div style={{ fontSize: 15, fontWeight: 700 }}>{Number(tca.avg_slippage_pips ?? 0).toFixed(2)} pips</div>
            </div>
            <div className="cy-card-elevated" style={{ padding: "8px 10px" }}>
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>SPREAD / COMM / SLIP</div>
              <div style={{ fontSize: 12.5, fontWeight: 700 }}>
                {tca.cost_share_pct?.spread ?? 0}% / {tca.cost_share_pct?.commission ?? 0}% / {tca.cost_share_pct?.slippage ?? 0}%
              </div>
            </div>
          </div>
          {(tca.recommendations ?? []).map((rec: string, i: number) => (
            <div key={i} style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
              • {rec}
            </div>
          ))}
        </div>
      )}

      {/* Trade Autopsy Behavioral Edge Forensics */}
      {autopsy && (
        <div className="cy-card" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
              <Activity size={16} color="#00D5EB" /> Trade Autopsy — Behavioral Edge Forensics
            </h3>
            <span className="cy-badge cy-badge-cyan">
              RULE DISCIPLINE SCORE: {autopsy.rule_adherence_score}%
            </span>
          </div>
          <div className="cy-grid-2" style={{ marginBottom: 10 }}>
            <div className="cy-card-elevated" style={{ fontSize: 12.5 }}>
              <div style={{ fontSize: 10.5, color: "#4ADE80", fontWeight: 700 }}>TOP EDGE DRIVER</div>
              <div style={{ marginTop: 4 }}>{autopsy.top_edge_driver}</div>
            </div>
            <div className="cy-card-elevated" style={{ fontSize: 12.5 }}>
              <div style={{ fontSize: 10.5, color: "#F59E0B", fontWeight: 700 }}>LEAKAGE WARNING</div>
              <div style={{ marginTop: 4 }}>{autopsy.top_leak_warning}</div>
            </div>
          </div>
          {(autopsy.actionable_findings ?? []).map((f: string, idx: number) => (
            <div key={idx} style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
              • {f}
            </div>
          ))}
        </div>
      )}

      {/* Shadow Playbook Counterfactual Twin & MAE/MFE Forensics */}
      {shadow && (
        <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.38)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                <Activity size={16} color="#00D5EB" /> Shadow Playbook — Counterfactual Twin &amp; MAE/MFE Forensics
              </h3>
              <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                Compares Realized P&amp;L vs. Rule-Compliant Shadow Twin ({String(shadow.environment || "demo").toUpperCase()} isolated)
              </div>
            </div>
            <span className={`cy-badge ${(shadow.emotional_delta_usd ?? 0) >= 0 ? "cy-badge-green" : "cy-badge-amber"}`}>
              EMOTIONAL DELTA: {(shadow.emotional_delta_usd ?? 0) >= 0 ? "+" : ""}${Number(shadow.emotional_delta_usd ?? 0).toFixed(2)}
            </span>
          </div>
          <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 10 }}>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>REALIZED VS SHADOW P&amp;L</div>
              <div style={{ fontSize: 17, fontWeight: 800, marginTop: 3 }}>
                ${Number(shadow.realized_pnl_usd ?? 0).toFixed(2)} /{" "}
                <span style={{ color: "#00D5EB" }}>${Number(shadow.shadow_rules_pnl_usd ?? 0).toFixed(2)}</span>
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>AVG MFE / MAE</div>
              <div style={{ fontSize: 17, fontWeight: 800, marginTop: 3 }}>
                <span style={{ color: "#4ADE80" }}>+{shadow.avg_mfe_r ?? 0}R</span> /{" "}
                <span style={{ color: "#F87171" }}>-{shadow.avg_mae_r ?? 0}R</span>
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>EXIT EFFICIENCY</div>
              <div style={{ fontSize: 17, fontWeight: 800, marginTop: 3, color: "#00D5EB" }}>
                {shadow.avg_exit_efficiency_pct ?? 0}%
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>OPEN TWINS / SKIPPED A+</div>
              <div style={{ fontSize: 17, fontWeight: 800, marginTop: 3 }}>
                {shadow.open_shadow_twins ?? 0} / {shadow.skipped_a_plus_count ?? 0}
              </div>
            </div>
          </div>
          {(shadow.insights ?? []).map((line: string, i: number) => (
            <div key={i} style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>
              • {line}
            </div>
          ))}
        </div>
      )}

      <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 16 }}>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>NET P/L (AFTER COSTS)</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4, color: (summary?.net_pnl_usd ?? 0) >= 0 ? "#4ade80" : "#f87171" }}>
            ${(summary?.net_pnl_usd ?? 0).toFixed(2)}
          </div>
        </div>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>WIN RATE</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4 }}>{summary?.win_rate_pct ?? 0}%</div>
        </div>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>PROFIT FACTOR</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4, color: "#00D5EB" }}>{summary?.profit_factor ?? 0}</div>
        </div>
        <div className="cy-card">
          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>TOTAL COST DRAG</div>
          <div style={{ fontSize: 24, fontWeight: 800, marginTop: 4, color: "#F59E0B" }}>
            ${(summary?.total_cost_drag_usd ?? 0).toFixed(2)}
          </div>
        </div>
      </div>

      {/* Weekday P/L Bar Chart */}
      <div className="cy-card" style={{ marginBottom: 16 }}>
        <h3 style={{ margin: "0 0 14px", fontSize: 15 }}>Performance by Day of Week</h3>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(7, 1fr)", gap: 10, alignItems: "end", height: 140 }}>
          {weekdays.map(([day, val]: [string, any]) => {
            const num = Number(val);
            const h = Math.max(8, (Math.abs(num) / maxAbs) * 100);
            return (
              <div key={day} style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
                <span className="cy-tabular" style={{ fontSize: 11, color: num >= 0 ? "#4ade80" : "#f87171" }}>
                  ${num.toFixed(0)}
                </span>
                <div
                  style={{
                    width: "100%",
                    maxWidth: 42,
                    height: h,
                    borderRadius: "6px 6px 2px 2px",
                    background:
                      num > 0
                        ? "linear-gradient(180deg, #00D5EB 0%, #16A34A 100%)"
                        : num < 0
                          ? "#EF4444"
                          : "#1E3A5F",
                  }}
                />
                <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>{day}</span>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2-Week Auditable Live/Paper Trading Evaluation & Decision Engine */}
      {twoWeek && (
        <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.45)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5, display: "flex", alignItems: "center", gap: 7 }}>
                <ClipboardCheck size={16} color="#00D5EB" /> {auditWindow}-Day Auditable Trading Evaluation &amp; Adjustment Console
              </h3>
              <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                Continuous live/paper attribution by Strategy, Symbol &amp; UTC Session with actionable Risk Engine adjustment decisions.
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <select
                className="cy-select"
                style={{ width: 120, padding: "5px 9px", fontSize: 12 }}
                value={auditWindow}
                onChange={(e) => setAuditWindow(Number(e.target.value))}
              >
                <option value={7}>7-Day Window</option>
                <option value={14}>14-Day (2 Weeks)</option>
                <option value={30}>30-Day Window</option>
              </select>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: "6px 11px", fontSize: 12 }}
                onClick={() => token && activeWorkspace && cyrvantaApi.downloadAuditBundle(token, activeWorkspace.id)}
              >
                <Download size={13} /> Tamper-Evident Audit Bundle
              </button>
              <span className={`cy-badge ${twoWeek.sample_sufficient ? "cy-badge-green" : "cy-badge-amber"}`}>
                {twoWeek.sample_sufficient ? "SAMPLE SUFFICIENT (15+)" : `${twoWeek.summary?.total_trades ?? 0}/15 TRADES`}
              </span>
            </div>
          </div>

          <div style={{ display: "grid", gap: 8 }}>
            {(twoWeek.recommendations ?? []).map((rec: any, i: number) => (
              <div key={i} className="cy-card-elevated" style={{ fontSize: 12.5 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
                  <span className={`cy-badge ${rec.priority === "HIGH" ? "cy-badge-red" : rec.priority === "MEDIUM" ? "cy-badge-amber" : "cy-badge-cyan"}`}>
                    {rec.priority} · {rec.category}
                  </span>
                  <strong>{rec.title}</strong>
                </div>
                <div style={{ color: "var(--cy-text-secondary)", fontSize: 12 }}>
                  Evidence: {rec.evidence}
                </div>
                <div style={{ color: "#38E8FF", fontSize: 12, marginTop: 2 }}>
                  Adjustment: {rec.suggested_action}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Searchable Trading Intelligence Journal */}
      <div className="cy-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>
            Trading Intelligence Journal ({journal?.count ?? 0} Closed Trades)
          </h3>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <input
              className="cy-input"
              style={{ width: 220, padding: "7px 10px", fontSize: 12.5 }}
              placeholder="Filter by symbol, strategy, regime..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 11px", fontSize: 12 }}
              onClick={() => token && activeWorkspace && cyrvantaApi.downloadExport(token, activeWorkspace.id, "journal_csv")}
            >
              <Download size={13} /> Export CSV
            </button>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 11px", fontSize: 12 }}
              onClick={() => token && activeWorkspace && cyrvantaApi.downloadExport(token, activeWorkspace.id, "audit_json")}
            >
              <FileJson size={13} /> Audit JSON
            </button>
          </div>
        </div>
        {(journal?.journal?.length ?? 0) === 0 ? (
          <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>
            Close a demo trade from Dashboard or Trade Panel to inspect its 5-step replay timeline and performance attribution.
          </p>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            {journal.journal.map((entry: any) => (
              <div key={entry.trade_id} className="cy-card-elevated">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <div>
                    <strong>{entry.symbol}</strong> · {entry.side.toUpperCase()} {entry.volume_lots} lots ·{" "}
                    <span style={{ color: "var(--cy-text-secondary)", fontSize: 12 }}>{entry.strategy_id}</span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <strong className="cy-tabular" style={{ color: entry.net_pnl_usd >= 0 ? "#4ade80" : "#f87171" }}>
                      {entry.net_pnl_usd >= 0 ? "+" : ""}${entry.net_pnl_usd}
                    </strong>
                    <button
                      type="button"
                      className="cy-btn cy-btn-secondary"
                      style={{ padding: "4px 10px", fontSize: 11.5 }}
                      onClick={async () => {
                        if (expanded === entry.trade_id) {
                          setExpanded(null);
                          return;
                        }
                        setExpanded(entry.trade_id);
                        if (!replays[entry.trade_id] && token && activeWorkspace) {
                          const rep = await cyrvantaApi.tradeExecutionReplay(token, activeWorkspace.id, entry.trade_id).catch(() => null);
                          if (rep) setReplays((prev) => ({ ...prev, [entry.trade_id]: rep }));
                        }
                      }}
                    >
                      {expanded === entry.trade_id ? "Hide Replay" : "Replay & OHLC Forensics"}
                    </button>
                  </div>
                </div>
                {expanded === entry.trade_id && (
                  <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px solid var(--cy-border-subtle)", display: "grid", gap: 8, fontSize: 12.5 }}>
                    {replays[entry.trade_id] && (
                      <div className="cy-card-elevated cy-tabular" style={{ padding: 10, display: "grid", gap: 8 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8, fontSize: 12 }}>
                          <span>Entry: <strong>{replays[entry.trade_id].trade.entry_price}</strong> → Exit: <strong>{replays[entry.trade_id].trade.exit_price}</strong></span>
                          <span>Total Cost Drag: <strong style={{ color: "#F59E0B" }}>${replays[entry.trade_id].execution_cost_attribution.total_cost_drag_usd}</strong> · Slippage: <strong>{replays[entry.trade_id].execution_cost_attribution.slippage_pips}p</strong></span>
                        </div>
                        {Array.isArray(replays[entry.trade_id].bars) && replays[entry.trade_id].bars.length > 2 && (() => {
                          const bars = replays[entry.trade_id].bars;
                          const lo = Math.min(...bars.map((b: any) => b.low));
                          const hi = Math.max(...bars.map((b: any) => b.high));
                          const rng = Math.max(1e-6, hi - lo);
                          const yOf = (p: number) => Math.max(4, Math.min(76, 76 - ((p - lo) / rng) * 68));
                          return (
                            <svg viewBox="0 0 360 82" style={{ width: "100%", height: 82, background: "#061124", borderRadius: 6 }}>
                              {bars.slice(-36).map((b: any, i: number) => {
                                const x = 8 + i * 9.5;
                                const bull = b.close >= b.open;
                                return (
                                  <g key={i}>
                                    <line x1={x} y1={yOf(b.high)} x2={x} y2={yOf(b.low)} stroke={bull ? "#22C55E" : "#EF4444"} strokeWidth={1} />
                                    <rect x={x - 2.5} y={Math.min(yOf(b.open), yOf(b.close))} width={5} height={Math.max(2, Math.abs(yOf(b.close) - yOf(b.open)))} fill={bull ? "#22C55E" : "#EF4444"} />
                                  </g>
                                );
                              })}
                              <line x1={0} y1={yOf(replays[entry.trade_id].trade.entry_price)} x2={360} y2={yOf(replays[entry.trade_id].trade.entry_price)} stroke="#00D5EB" strokeDasharray="3 2" strokeWidth={1} />
                              <line x1={0} y1={yOf(replays[entry.trade_id].trade.exit_price)} x2={360} y2={yOf(replays[entry.trade_id].trade.exit_price)} stroke="#F59E0B" strokeDasharray="3 2" strokeWidth={1} />
                            </svg>
                          );
                        })()}
                      </div>
                    )}
                    {(entry.replay_timeline ?? []).map((st: any) => (
                      <div key={st.step}>
                        <strong style={{ color: "#00D5EB" }}>Step {st.step} ({st.stage}):</strong> {st.detail}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
        </>
      )}
    </AppShell>
  );
}
