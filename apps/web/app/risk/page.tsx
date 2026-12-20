"use client";

import React, { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { ShieldCheck, Trash2, SlidersHorizontal } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaSkeleton, CyrvantaWorkspaceSkeleton } from "@/components/motion/CyrvantaLoader";
import { useToast } from "@/components/common/ToastProvider";

const EmergencyStopPanel = dynamic(
  () => import("@/components/risk/EmergencyStopPanel").then((m) => m.EmergencyStopPanel),
  { ssr: false, loading: () => <CyrvantaSkeleton height={110} /> },
);
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function RiskCentrePage() {
  const { token, activeWorkspace } = useAuth();
  const toast = useToast();
  const [risk, setRisk] = useState<any>(null);
  const [audits, setAudits] = useState<any[]>([]);
  const [guardrails, setGuardrails] = useState<any[]>([]);
  const [propData, setPropData] = useState<any>(null);
  const [propTracker, setPropTracker] = useState<any>(null);
  const [shockScenarios, setShockScenarios] = useState<any[]>([]);
  const [shockScenarioId, setShockScenarioId] = useState("usd_surge");
  const [shockResult, setShockResult] = useState<any>(null);
  const [corrShield, setCorrShield] = useState<any>(null);
  const [corrSymbol, setCorrSymbol] = useState("EURUSD");
  const [corrSide, setCorrSide] = useState<"buy" | "sell">("buy");
  const [ruleText, setRuleText] = useState("Never trade JPY pairs on Friday after 14:00 UTC");
  const [loading, setLoading] = useState(true);
  const [maxTradePct, setMaxTradePct] = useState(1.0);
  const [maxDailyPct, setMaxDailyPct] = useState(3.0);
  const [maxDdPct, setMaxDdPct] = useState(10.0);
  const [maxOpenRiskPct, setMaxOpenRiskPct] = useState(5.0);
  const [throttleTriggerPct, setThrottleTriggerPct] = useState(2.0);
  const [throttleMinScalePct, setThrottleMinScalePct] = useState(40.0);
  const [maxConsecLosses, setMaxConsecLosses] = useState(3);
  const [lossPauseMinutes, setLossPauseMinutes] = useState(60);
  const [accountCurrency, setAccountCurrency] = useState("USD");
  const [maxSpreadSlRatio, setMaxSpreadSlRatio] = useState(0.45);
  const [rolloverGuard, setRolloverGuard] = useState(false);
  const [marginCheck, setMarginCheck] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [r, a, g, ps, cs, pt, sc, sr] = await Promise.all([
        cyrvantaApi.riskStatus(token, activeWorkspace.id),
        cyrvantaApi.auditDecisions(token, activeWorkspace.id),
        cyrvantaApi.listGuardrails(token, activeWorkspace.id),
        cyrvantaApi.propFirmShield(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.correlationShield(token, activeWorkspace.id, { proposed_symbol: "EURUSD", proposed_side: "buy" }).catch(() => null),
        cyrvantaApi.propFirmTracker(token, activeWorkspace.id).catch(() => null),
        cyrvantaApi.macroShockScenarios(token, activeWorkspace.id).catch(() => ({ scenarios: [] })),
        cyrvantaApi.simulateMacroShock(token, activeWorkspace.id, { scenario_id: shockScenarioId }).catch(() => null),
      ]);
      setRisk(r);
      setAudits(a.records ?? []);
      setGuardrails(g.rules ?? []);
      setPropData(ps);
      setCorrShield(cs);
      setPropTracker(pt);
      setShockScenarios(sc?.scenarios ?? []);
      setShockResult(sr);
      if (r.limits) {
        setMaxTradePct(r.limits.max_per_trade_pct);
        setMaxDailyPct(r.limits.max_daily_loss_pct);
        setMaxDdPct(r.limits.max_drawdown_pct);
        if (typeof r.limits.max_total_open_risk_pct === "number") {
          setMaxOpenRiskPct(r.limits.max_total_open_risk_pct);
        }
        if (typeof r.limits.drawdown_throttle_trigger_pct === "number") {
          setThrottleTriggerPct(r.limits.drawdown_throttle_trigger_pct);
        }
        if (typeof r.limits.drawdown_throttle_min_scale_pct === "number") {
          setThrottleMinScalePct(r.limits.drawdown_throttle_min_scale_pct);
        }
        if (typeof r.limits.max_consecutive_losses === "number") {
          setMaxConsecLosses(r.limits.max_consecutive_losses);
        }
        if (typeof r.limits.loss_streak_pause_minutes === "number") {
          setLossPauseMinutes(r.limits.loss_streak_pause_minutes);
        }
        if (typeof r.limits.account_currency === "string") {
          setAccountCurrency(r.limits.account_currency);
        }
        if (typeof r.limits.max_spread_to_sl_ratio === "number") {
          setMaxSpreadSlRatio(Number(r.limits.max_spread_to_sl_ratio.toFixed(2)));
        }
        if (typeof r.limits.rollover_guard_enabled === "boolean") {
          setRolloverGuard(r.limits.rollover_guard_enabled);
        }
        if (typeof r.limits.enforce_margin_sufficiency === "boolean") {
          setMarginCheck(r.limits.enforce_margin_sufficiency);
        }
      }
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace, shockScenarioId]);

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
    <AppShell title="Risk Centre" subtitle="Independent server-side 20-rule capital protection & Emergency Stop">
      {msg && <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "#00D5EB", fontSize: 13 }}>{msg}</div>}

      {loading && !risk ? (
        <CyrvantaWorkspaceSkeleton label="Evaluating 20 server-side risk rules, prop-firm shield & correlation matrix..." />
      ) : (
        <>
      {/* Automatic Drawdown Throttle (100% -> 40%) & Enhanced Guardrails Telemetry */}
      {risk?.guardrails_telemetry && (
        <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.35)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>
                Automatic Drawdown Throttle (100% → 40%) &amp; Enhanced Guardrails
              </h3>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                {risk.guardrails_telemetry.drawdown_throttle?.explanation}
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <span
                className={`cy-badge ${
                  risk.guardrails_telemetry.drawdown_throttle?.status === "FULL_RISK"
                    ? "cy-badge-green"
                    : risk.guardrails_telemetry.drawdown_throttle?.status === "FLOOR_40PCT"
                      ? "cy-badge-red"
                      : "cy-badge-amber"
                }`}
              >
                SCALE: {risk.guardrails_telemetry.drawdown_throttle?.active_scale_pct ?? 100}%
              </span>
              {risk.guardrails_telemetry.loss_streak_pause_active && (
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "5px 10px", fontSize: 11.5 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.resetLossStreak(token, activeWorkspace.id);
                    setMsg("Loss-streak pause cleared for current environment.");
                    await load();
                  }}
                >
                  Clear Loss-Streak Pause
                </button>
              )}
            </div>
          </div>
          <div className="cy-grid-4 cy-tabular">
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>EFFECTIVE RISK / TRADE</div>
              <div style={{ fontSize: 20, fontWeight: 800, color: "#00D5EB", marginTop: 3 }}>
                {risk.guardrails_telemetry.drawdown_throttle?.effective_risk_pct}%
              </div>
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                Base cap: {risk.guardrails_telemetry.drawdown_throttle?.configured_max_risk_pct}% (never exceeded)
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>TOTAL OPEN SL RISK CAP</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 3 }}>
                {risk.guardrails_telemetry.max_total_open_risk_pct}%
              </div>
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                Account CCY: {risk.guardrails_telemetry.account_currency}
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>PER-CURRENCY CAP</div>
              <div style={{ fontSize: 20, fontWeight: 800, marginTop: 3 }}>
                {risk.guardrails_telemetry.max_currency_concentration_pct}%
              </div>
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                Base &amp; quote legs enforced
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>LOSS-STREAK PAUSE</div>
              <div
                style={{
                  fontSize: 20,
                  fontWeight: 800,
                  marginTop: 3,
                  color: risk.guardrails_telemetry.loss_streak_pause_active ? "#F87171" : "#4ADE80",
                }}
              >
                {risk.guardrails_telemetry.consecutive_losses} / {risk.guardrails_telemetry.max_consecutive_losses}
              </div>
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                {risk.guardrails_telemetry.loss_streak_pause_active ? "PAUSED (Demo/Live isolated)" : "Active & Ready"}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* One-Click Prop-Firm Compliance Shield */}
      {propData?.profiles && (
        <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.35)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>One-Click Institutional &amp; Prop-Firm Compliance Shield</h3>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                Instantly locks daily drawdown safety buffers, news blackout windows, weekend guard &amp; strict A+ Radar mode server-side.
              </div>
            </div>
            <span className="cy-badge cy-badge-cyan">ACTIVE: {String(propData.active_profile_id || "standard_desk").replace(/_/g, " ").toUpperCase()}</span>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: 10 }}>
            {propData.profiles.map((p: any) => {
              const active = propData.active_profile_id === p.profile_id;
              return (
                <div
                  key={p.profile_id}
                  className="cy-card-elevated"
                  style={{
                    borderColor: active ? "#00D5EB" : undefined,
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                    gap: 8,
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 13 }}>{p.name}</div>
                    <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 4, lineHeight: 1.45 }}>
                      {p.description}
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`cy-btn ${active ? "cy-btn-primary" : "cy-btn-secondary"}`}
                    style={{ width: "100%", padding: "6px 10px", fontSize: 11.5 }}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      await cyrvantaApi.applyPropFirmShield(token, activeWorkspace.id, p.profile_id);
                      setMsg(`Activated ${p.name} — Risk Engine & Radar strictness updated server-side.`);
                      await load();
                    }}
                  >
                    {active ? "Active Shield" : "Activate Shield"}
                  </button>
                </div>
              );
            })}
          </div>
          {propTracker && (
            <div className="cy-card-elevated cy-tabular" style={{ marginTop: 12, padding: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 8 }}>
                <strong style={{ fontSize: 13 }}>Prop-Firm Live Rulebook &amp; Consistency Sentinel</strong>
                <span className={`cy-badge ${propTracker.verdict === "COMPLIANT" ? "cy-badge-green" : propTracker.verdict === "CAUTION" ? "cy-badge-amber" : "cy-badge-red"}`}>
                  {propTracker.verdict}
                </span>
              </div>
              <div className="cy-grid-4" style={{ gap: 10, fontSize: 12 }}>
                <div>
                  <div style={{ color: "var(--cy-text-secondary)" }}>Daily Buffer Left</div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: "#4ADE80" }}>
                    ${propTracker.daily_loss?.remaining_buffer_usd ?? 0}
                  </div>
                </div>
                <div>
                  <div style={{ color: "var(--cy-text-secondary)" }}>Max DD Buffer Left</div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: "#00D5EB" }}>
                    ${propTracker.max_drawdown?.remaining_buffer_usd ?? 0}
                  </div>
                </div>
                <div>
                  <div style={{ color: "var(--cy-text-secondary)" }}>Best Day Profit Share</div>
                  <div style={{ fontWeight: 700, fontSize: 14, color: propTracker.consistency?.compliant ? "#4ADE80" : "#F59E0B" }}>
                    {propTracker.consistency?.best_day_share_pct ?? 0}% (cap 30%)
                  </div>
                </div>
                <div>
                  <div style={{ color: "var(--cy-text-secondary)" }}>Active Trading Days</div>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>
                    {propTracker.consistency?.active_trading_days ?? 0} days
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Portfolio Macro-Factor Shock Sandbox */}
      {shockResult && (
        <div className="cy-card" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Portfolio Macro-Factor Shock Sandbox</h3>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                Projects open-book MTM impact, spread drought drag, margin level &amp; DD breach survival under macro shocks.
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <select
                className="cy-select"
                value={shockScenarioId}
                onChange={async (e) => {
                  const id = e.target.value;
                  setShockScenarioId(id);
                  if (token && activeWorkspace) {
                    setShockResult(await cyrvantaApi.simulateMacroShock(token, activeWorkspace.id, { scenario_id: id }));
                  }
                }}
                style={{ width: 260, padding: "6px 10px", fontSize: 12 }}
              >
                {shockScenarios.map((sc: any) => (
                  <option key={sc.scenario_id} value={sc.scenario_id}>{sc.name}</option>
                ))}
              </select>
              <span className={`cy-badge ${shockResult.verdict === "RESILIENT" ? "cy-badge-green" : shockResult.verdict === "STRESSED" ? "cy-badge-amber" : "cy-badge-red"}`}>
                {shockResult.verdict}
              </span>
            </div>
          </div>
          <div className="cy-grid-4 cy-tabular" style={{ gap: 10 }}>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>PROJECTED SHOCK P&amp;L</div>
              <div style={{ fontSize: 18, fontWeight: 800, marginTop: 3, color: shockResult.projected_shock_pnl_usd >= 0 ? "#4ADE80" : "#F87171" }}>
                {shockResult.projected_shock_pnl_usd >= 0 ? "+" : ""}${shockResult.projected_shock_pnl_usd}
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>POST-SHOCK EQUITY</div>
              <div style={{ fontSize: 18, fontWeight: 800, marginTop: 3 }}>${shockResult.projected_equity_usd}</div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>PROJECTED DRAWDOWN</div>
              <div style={{ fontSize: 18, fontWeight: 800, marginTop: 3, color: shockResult.breaches_drawdown_limit ? "#EF4444" : "#00D5EB" }}>
                {shockResult.projected_drawdown_pct}%
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>0.05 EURUSD / 0.02 GOLD SENSITIVITY</div>
              <div style={{ fontSize: 13.5, fontWeight: 700, marginTop: 6 }}>
                ${shockResult.reference_sensitivity?.eurusd_long_0_05_lot_usd ?? 0} / ${shockResult.reference_sensitivity?.xauusd_long_0_02_lot_usd ?? 0}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Cross-Asset Correlation & Hidden Exposure Shield */}
      {corrShield && (
        <div className="cy-card" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Cross-Asset Currency Correlation &amp; Hidden Exposure Shield</h3>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                {corrShield.summary}
              </div>
            </div>
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              <input
                className="cy-input"
                value={corrSymbol}
                onChange={(e) => setCorrSymbol(e.target.value.toUpperCase())}
                style={{ width: 96, padding: "6px 8px", fontSize: 12 }}
                aria-label="Simulate proposed symbol"
              />
              <select
                className="cy-select"
                value={corrSide}
                onChange={(e) => setCorrSide(e.target.value as "buy" | "sell")}
                style={{ width: 82, padding: "6px 8px", fontSize: 12 }}
              >
                <option value="buy">BUY</option>
                <option value="sell">SELL</option>
              </select>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: "6px 10px", fontSize: 12 }}
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  const res = await cyrvantaApi.correlationShield(token, activeWorkspace.id, {
                    proposed_symbol: corrSymbol,
                    proposed_side: corrSide,
                  });
                  setCorrShield(res);
                }}
              >
                Test Exposure
              </button>
              <span
                className={`cy-badge ${
                  corrShield.shield_status === "CLEAR"
                    ? "cy-badge-green"
                    : corrShield.shield_status === "ELEVATED_CORRELATION"
                      ? "cy-badge-amber"
                      : "cy-badge-red"
                }`}
              >
                LOT SCALE: {Math.round(Number(corrShield.recommended_lot_scaling_factor ?? 1) * 100)}%
              </span>
            </div>
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 8 }}>
            {(corrShield.factor_exposures ?? []).map((f: any) => (
              <div
                key={f.factor}
                className="cy-card-elevated"
                style={{ padding: 9, borderColor: f.concentration_alert ? "rgba(239,68,68,0.5)" : undefined }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                  <strong>{f.factor}</strong>
                  <span style={{ color: f.net_direction === "LONG" ? "#4ADE80" : "#F87171", fontWeight: 700 }}>
                    {f.net_direction}
                  </span>
                </div>
                <div style={{ fontSize: 17, fontWeight: 800, marginTop: 3 }}>
                  {f.exposure_pct_of_equity}%
                </div>
                <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                  {(f.contributing_symbols ?? []).join(", ")}
                </div>
              </div>
            ))}
          </div>
          {(corrShield.pair_warnings ?? []).length > 0 && (
            <div style={{ marginTop: 10, display: "grid", gap: 6 }}>
              {corrShield.pair_warnings.map((w: any, idx: number) => (
                <div key={idx} style={{ fontSize: 12, color: w.effective_alignment === "SAME_RISK_STACKED" ? "#FCA5A5" : "#86EFAC" }}>
                  • {w.note}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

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
            <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Adjust Bounded Risk Limits & Guardrails</h3>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 10, alignItems: "end" }}>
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
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Total Open SL %</label>
                <input className="cy-input" type="number" step={0.5} min={1} max={25} value={maxOpenRiskPct} onChange={(e) => setMaxOpenRiskPct(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Throttle DD Trigger %</label>
                <input className="cy-input" type="number" step={0.5} min={0.5} max={15} value={throttleTriggerPct} onChange={(e) => setThrottleTriggerPct(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Throttle Floor %</label>
                <input className="cy-input" type="number" step={5} min={10} max={100} value={throttleMinScalePct} onChange={(e) => setThrottleMinScalePct(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Loss-Streak Limit</label>
                <input className="cy-input" type="number" step={1} min={1} max={10} value={maxConsecLosses} onChange={(e) => setMaxConsecLosses(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Cooldown (min)</label>
                <input className="cy-input" type="number" step={15} min={0} max={1440} value={lossPauseMinutes} onChange={(e) => setLossPauseMinutes(Number(e.target.value))} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Account CCY</label>
                <select className="cy-select" value={accountCurrency} onChange={(e) => setAccountCurrency(e.target.value)}>
                  {["USD", "EUR", "GBP", "AUD", "CAD", "CHF", "JPY"].map((ccy) => (
                    <option key={ccy} value={ccy}>{ccy}</option>
                  ))}
                </select>
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Max Spread/SL Ratio</label>
                <input className="cy-input" type="number" step={0.05} min={0.1} max={1.0} value={maxSpreadSlRatio} onChange={(e) => setMaxSpreadSlRatio(Number(e.target.value))} />
              </div>
            </div>
            <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginTop: 10, fontSize: 12 }}>
              <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                <input type="checkbox" checked={marginCheck} onChange={(e) => setMarginCheck(e.target.checked)} />
                Enforce Broker Margin Sufficiency (92% Cap)
              </label>
              <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                <input type="checkbox" checked={rolloverGuard} onChange={(e) => setRolloverGuard(e.target.checked)} />
                Block 21:50–22:15 UTC Rollover Window
              </label>
            </div>
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              style={{ width: "100%", marginTop: 12 }}
              onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  if (maxTradePct <= 0 || maxTradePct > 5 || maxDailyPct <= 0 || maxDailyPct > 15 || maxDdPct < 2 || maxDdPct > 30) {
                    toast.notApplied("Limits not applied: Per-Trade max 5%, Daily Loss max 15%, Max DD 2%–30%.");
                    return;
                  }
                  await cyrvantaApi.updateRiskLimits(token, activeWorkspace.id, {
                    max_per_trade_pct: maxTradePct,
                    max_daily_loss_pct: maxDailyPct,
                    max_drawdown_pct: maxDdPct,
                    max_total_open_risk_pct: maxOpenRiskPct,
                    drawdown_throttle_trigger_pct: throttleTriggerPct,
                    drawdown_throttle_min_scale_pct: throttleMinScalePct,
                    max_consecutive_losses: maxConsecLosses,
                    loss_streak_pause_minutes: lossPauseMinutes,
                    account_currency: accountCurrency,
                    max_spread_to_sl_ratio: maxSpreadSlRatio,
                    rollover_guard_enabled: rolloverGuard,
                    enforce_margin_sufficiency: marginCheck,
                  });
                  setMsg("Server-side risk limits & guardrails updated and audited.");
                  toast.success("Server-side risk limits & guardrails updated.", "Risk Limits Applied");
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

      {/* Natural-Language Custom Risk Guardrails Compiler */}
      <div className="cy-card" style={{ marginBottom: 16, borderColor: "rgba(0,213,235,0.35)" }}>
        <h3 style={{ margin: "0 0 6px", fontSize: 15, display: "flex", alignItems: "center", gap: 7 }}>
          <SlidersHorizontal size={15} color="#00D5EB" /> Custom Pre-Trade Guardrails (Server-Enforced)
        </h3>
        <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
          Compile natural-language rules into deterministic server-side pre-trade blocks (can ONLY tighten safety, never weaken limits).
        </p>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
          {[
            "Never trade JPY pairs on Friday after 14:00 UTC",
            "Max spread 1.8 pips on EURUSD",
            "Block trades when RSI above 75",
            "Avoid TRY pairs",
          ].map((ex) => (
            <button
              key={ex}
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "4px 9px", fontSize: 11.5 }}
              onClick={() => setRuleText(ex)}
            >
              {ex}
            </button>
          ))}
        </div>
        <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
          <input
            className="cy-input"
            value={ruleText}
            onChange={(e) => setRuleText(e.target.value)}
            placeholder="e.g. Never trade JPY pairs on Friday after 14:00 UTC"
          />
          <button
            type="button"
            className="cy-btn cy-btn-primary"
            style={{ whiteSpace: "nowrap" }}
            onClick={async () => {
              if (!token || !activeWorkspace || !ruleText.trim()) return;
              try {
                await cyrvantaApi.createGuardrail(token, activeWorkspace.id, ruleText);
                setMsg(`Compiled and persisted custom guardrail: "${ruleText}"`);
                setRuleText("");
                await load();
              } catch (e: any) {
                setMsg(e?.message || "Could not compile rule.");
              }
            }}
          >
            Compile & Arm Rule
          </button>
        </div>
        {guardrails.length === 0 ? (
          <p style={{ margin: 0, fontSize: 12.5, color: "var(--cy-text-secondary)" }}>No custom guardrails armed yet.</p>
        ) : (
          <div style={{ display: "grid", gap: 7 }}>
            {guardrails.map((g: any) => (
              <div key={g.rule_id} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, fontSize: 12.5 }}>
                <div>
                  <strong>{g.raw_text}</strong>
                  <div style={{ fontSize: 11, color: "#00D5EB" }}>
                    Compiled: <code>{g.rule_type}</code>
                    {g.target_currency_or_symbol ? ` · Target: ${g.target_currency_or_symbol}` : ""}
                    {g.threshold_value != null ? ` · Threshold: ${g.threshold_value}` : ""}
                  </div>
                </div>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "5px 8px", color: "#FCA5A5" }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.deleteGuardrail(token, activeWorkspace.id, g.rule_id);
                    await load();
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))}
          </div>
        )}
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
        </>
      )}
    </AppShell>
  );
}
