"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmergencyStopPanel } from "@/components/risk/EmergencyStopPanel";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function RiskCentrePage() {
  const { token, activeWorkspace } = useAuth();
  const [risk, setRisk] = useState<any>(null);
  const [audits, setAudits] = useState<any[]>([]);
  const [maxTradePct, setMaxTradePct] = useState(1.0);
  const [maxDailyPct, setMaxDailyPct] = useState(3.0);
  const [maxDdPct, setMaxDdPct] = useState(10.0);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    const [r, a] = await Promise.all([
      cyrvantaApi.riskStatus(token, activeWorkspace.id),
      cyrvantaApi.auditDecisions(token, activeWorkspace.id),
    ]);
    setRisk(r);
    setAudits(a.records ?? []);
    if (r.limits) {
      setMaxTradePct(r.limits.max_per_trade_pct);
      setMaxDailyPct(r.limits.max_daily_loss_pct);
      setMaxDdPct(r.limits.max_drawdown_pct);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const u = risk?.utilization;
  const badge = risk?.risk_status ?? "safe";
  const badgeColor =
    badge === "safe" ? "#22C55E" : badge === "elevated" ? "#F59E0B" : "#EF4444";

  const Gauge = ({ label, cur, max, color }: { label: string; cur: number; max: number; color: string }) => (
    <div style={{ marginBottom: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13, marginBottom: 4 }}>
        <span>{label}</span>
        <strong className="cy-tabular">
          {cur}% / {max}%
        </strong>
      </div>
      <div style={{ height: 9, background: "#08182e", borderRadius: 999, overflow: "hidden" }}>
        <div
          style={{
            width: `${Math.min(100, (cur / Math.max(0.1, max)) * 100)}%`,
            height: "100%",
            background: color,
          }}
        />
      </div>
    </div>
  );

  return (
    <AppShell title="Risk Centre" subtitle="Independent server-side 17-rule capital protection & Emergency Stop">
      {msg && <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "#00D5EB", fontSize: 13 }}>{msg}</div>}

      <div className="cy-grid-2" style={{ marginBottom: 16 }}>
        <div className="cy-card">
          <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 18 }}>
            <ShieldCheck size={38} color={badgeColor} />
            <div>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>SERVER-SIDE RISK STATUS</div>
              <div style={{ fontSize: 28, fontWeight: 900, color: badgeColor, textTransform: "uppercase" }}>
                {badge}
              </div>
            </div>
          </div>

          {u && (
            <>
              <Gauge label="Current Drawdown" cur={u.drawdown_pct} max={u.max_drawdown_pct} color="#00D5EB" />
              <Gauge label="Daily Loss Limit" cur={u.daily_loss_pct} max={u.max_daily_loss_pct} color="#F59E0B" />
              <Gauge label="Total Portfolio Exposure" cur={u.exposure_pct} max={u.max_exposure_pct} color="#1E6BF1" />
            </>
          )}

          <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ flex: 1 }}
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                await cyrvantaApi.disableNewTrades(token, activeWorkspace.id, !risk?.new_trades_disabled);
                setMsg(`New trades ${!risk?.new_trades_disabled ? "DISABLED" : "RE-ENABLED"}.`);
                await load();
              }}
            >
              {risk?.new_trades_disabled ? "Re-Enable New Trades" : "Disable New Trades"}
            </button>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="cy-card">
            <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Adjust Bounded Risk Limits</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 10 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Per-Trade %</label>
                <input className="cy-input" type="number" step={0.25} min={0.25} max={5} value={maxTradePct} onChange={(e) => setMaxTradePct(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Daily Loss %</label>
                <input className="cy-input" type="number" step={0.5} min={0.5} max={15} value={maxDailyPct} onChange={(e) => setMaxDailyPct(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Max DD %</label>
                <input className="cy-input" type="number" step={1} min={2} max={30} value={maxDdPct} onChange={(e) => setMaxDdPct(Number(e.target.value))} />
              </div>
            </div>
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              style={{ width: "100%", marginTop: 12 }}
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                await cyrvantaApi.updateRiskLimits(token, activeWorkspace.id, {
                  max_per_trade_pct: maxTradePct,
                  max_daily_loss_pct: maxDailyPct,
                  max_drawdown_pct: maxDdPct,
                });
                setMsg("Server-side risk limits updated and audited.");
                await load();
              }}
            >
              Save Audited Risk Limits
            </button>
          </div>

          <EmergencyStopPanel
            active={Boolean(risk?.emergency_stop_active)}
            reason={risk?.emergency_stop_reason}
            onEngage={async (reason, flatten) => {
              if (!token || !activeWorkspace) return;
              await cyrvantaApi.emergencyStop(token, activeWorkspace.id, reason, flatten);
              setMsg("Emergency Stop engaged.");
              await load();
            }}
            onReset={async (reenable, ack) => {
              if (!token || !activeWorkspace) return;
              await cyrvantaApi.resetHalt(token, activeWorkspace.id, reenable, ack);
              setMsg("Emergency Stop reset.");
              await load();
            }}
          />
        </div>
      </div>

      {/* 7-Point Trade Decision Audit Trail */}
      <div className="cy-card">
        <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Recent 7-Point Risk & Decision Audit Records ({audits.length})</h3>
        {audits.length === 0 ? (
          <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>No trade decisions logged yet in this session.</p>
        ) : (
          <div style={{ display: "grid", gap: 8 }}>
            {audits.slice(0, 10).map((rec: any) => (
              <div key={rec.audit_id} className="cy-card-elevated" style={{ fontSize: 12.5 }}>
                <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
                  <strong>{rec.client_order_id} · {rec.strategy_id}</strong>
                  <span className={`cy-badge ${rec.accepted ? "cy-badge-green" : "cy-badge-red"}`}>
                    {rec.accepted ? "RISK APPROVED" : "RISK REJECTED"}
                  </span>
                </div>
                <div style={{ color: "var(--cy-text-secondary)", marginTop: 4 }}>
                  {(rec.decision_reasons ?? []).slice(0, 2).join(" | ")}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
