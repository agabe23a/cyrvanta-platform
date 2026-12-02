"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Cable,
  Bot,
  Shield,
  Activity,
  CreditCard,
  Scale,
  CheckCircle2,
  XCircle,
  Play,
  Trash2,
  RefreshCw,
  Lock,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PolicyReader } from "@/components/common/PolicyReader";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

type SettingsTab = "brokers" | "bot" | "security" | "observatory" | "plans" | "legal";

export default function SettingsHubPage() {
  const { token, user, activeWorkspace, refreshProfile } = useAuth();
  const [tab, setTab] = useState<SettingsTab>("brokers");
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Broker & MT5 Automation state
  const [brokers, setBrokers] = useState<any[]>([]);
  const [brokerType, setBrokerType] = useState<"mt5_bridge" | "simulated_demo">("mt5_bridge");
  const [accountLabel, setAccountLabel] = useState("My MT5 Demo Account");
  const [mt5Login, setMt5Login] = useState("");
  const [mt5Password, setMt5Password] = useState("");
  const [serverName, setServerName] = useState("ICMarketsSC-Demo");
  const [bridgeUrl, setBridgeUrl] = useState("http://127.0.0.1:8010");
  const [bridgeApiKey, setBridgeApiKey] = useState("");
  const [lotMode, setLotMode] = useState("mini");
  const [magicNumber, setMagicNumber] = useState("202601");
  const [maxSlippage, setMaxSlippage] = useState("1.5");
  const [autoTradeEnabled, setAutoTradeEnabled] = useState(true);
  const [testResults, setTestResults] = useState<Record<string, any>>({});

  // Bot & Position Management state
  const [botData, setBotData] = useState<any>(null);
  const [tradingStatus, setTradingStatus] = useState<any>(null);
  const [demoCapital, setDemoCapital] = useState("10000");
  const [cycleBusy, setCycleBusy] = useState(false);

  // IAM, Observatory & Plans state
  const [sessions, setSessions] = useState<any[]>([]);
  const [mfaSecret, setMfaSecret] = useState<any>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [obs, setObs] = useState<any>(null);
  const [sub, setSub] = useState<any>(null);
  const [plans, setPlans] = useState<any[]>([]);

  const loadAll = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [bList, bStat, tStat, sess, obsData, subData, pData] = await Promise.all([
        cyrvantaApi.listBrokers(token, activeWorkspace.id),
        cyrvantaApi.botStatus(token, activeWorkspace.id),
        cyrvantaApi.tradingStatus(token, activeWorkspace.id),
        cyrvantaApi.listSessions(token),
        cyrvantaApi.observatory(token, activeWorkspace.id),
        cyrvantaApi.getSubscription(token, activeWorkspace.id),
        cyrvantaApi.subscriptionPlans(),
      ]);
      setBrokers(bList);
      setBotData(bStat);
      setTradingStatus(tStat);
      setDemoCapital(String(tStat?.account?.equity_usd ?? 10000));
      setSessions(sess);
      setObs(obsData);
      setSub(subData);
      setPlans(pData.plans ?? []);
    } catch (e: any) {
      setBanner({ kind: "err", text: e?.message || "Failed to load settings." });
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const notify = (text: string, kind: "ok" | "err" = "ok") => setBanner({ kind, text });

  const tabs: { id: SettingsTab; label: string; icon: React.ComponentType<{ size?: number }> }[] = [
    { id: "brokers", label: "Broker & MT5 Logins", icon: Cable },
    { id: "bot", label: "Bot & Execution Rules", icon: Bot },
    { id: "security", label: "Account & Security", icon: Shield },
    { id: "observatory", label: "System Observatory", icon: Activity },
    { id: "plans", label: "Plans", icon: CreditCard },
    { id: "legal", label: "Legal Policies", icon: Scale },
  ];

  const pm = botData?.config?.position_management ?? {};

  return (
    <AppShell
      title="Settings Hub"
      subtitle="Unified Broker / MT5 Demo Logins, Bot & Trailing-Stop Rules, Security IAM, Observatory & Full Legal Policies"
    >
      {/* Clean Horizontal Tab Strip */}
      <div
        style={{
          display: "flex",
          gap: 8,
          flexWrap: "wrap",
          marginBottom: 16,
          padding: 6,
          borderRadius: 12,
          background: "rgba(13, 30, 54, 0.85)",
          border: "1px solid var(--cy-border-subtle)",
        }}
      >
        {tabs.map((t) => {
          const Icon = t.icon;
          const active = tab === t.id;
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`cy-btn ${active ? "cy-btn-primary" : "cy-btn-secondary"}`}
              style={{
                padding: "8px 13px",
                fontSize: 12.5,
                border: active ? "none" : "1px solid transparent",
                background: active ? undefined : "transparent",
              }}
            >
              <Icon size={14} /> {t.label}
            </button>
          );
        })}
      </div>

      {banner && (
        <div
          className="cy-card-elevated"
          style={{
            marginBottom: 14,
            borderColor: banner.kind === "ok" ? "#00D5EB" : "#EF4444",
            color: banner.kind === "ok" ? "#E0F2FE" : "#FCA5A5",
            fontSize: 13,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <span>{banner.text}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            style={{ background: "none", border: "none", color: "inherit", cursor: "pointer", fontSize: 12 }}
          >
            Dismiss
          </button>
        </div>
      )}

      {loading && tab !== "legal" ? (
        <div className="cy-card">
          <CyrvantaLoader label="Loading workspace configuration..." />
        </div>
      ) : null}

      {/* TAB 1: BROKER & MT5 AUTOMATION LOGINS */}
      {!loading && tab === "brokers" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Connect Broker / MT5 Demo Account</h3>
              <span className="cy-badge cy-badge-cyan">
                <Lock size={11} /> Fernet Encrypted
              </span>
            </div>
            <p style={{ margin: "0 0 14px", fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
              Select your execution adapter and save your <strong>Demo</strong> MetaTrader 5 automation
              credentials. Passwords and Bridge API keys are write-only, encrypted server-side, and
              strictly locked to <strong>DEMO</strong> accounts while live execution is disabled.
            </p>

            <div style={{ display: "grid", gap: 10 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                  Broker Execution Adapter
                </label>
                <select
                  className="cy-select"
                  value={brokerType}
                  onChange={(e) => setBrokerType(e.target.value as "mt5_bridge" | "simulated_demo")}
                >
                  <option value="mt5_bridge">MetaTrader 5 (Windows MT5 Bridge — Demo Enforced)</option>
                  <option value="simulated_demo">CYRVANTA Internal Simulated Demo Broker (43 FX Pairs)</option>
                </select>
              </div>

              <div className="cy-grid-2" style={{ gap: 10 }}>
                <div>
                  <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                    Account Label
                  </label>
                  <input
                    className="cy-input"
                    value={accountLabel}
                    onChange={(e) => setAccountLabel(e.target.value)}
                    placeholder="e.g. ICMarkets MT5 Demo"
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                    Broker Server Name
                  </label>
                  <input
                    className="cy-input"
                    value={serverName}
                    onChange={(e) => setServerName(e.target.value)}
                    placeholder="e.g. ICMarketsSC-Demo"
                  />
                </div>
              </div>

              {brokerType === "mt5_bridge" && (
                <>
                  <div className="cy-grid-2" style={{ gap: 10 }}>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        MT5 Demo Login ID
                      </label>
                      <input
                        className="cy-input"
                        value={mt5Login}
                        onChange={(e) => setMt5Login(e.target.value)}
                        placeholder="e.g. 50981234"
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        MT5 Password (Write-Only)
                      </label>
                      <input
                        className="cy-input"
                        type="password"
                        value={mt5Password}
                        onChange={(e) => setMt5Password(e.target.value)}
                        placeholder="Encrypted at rest"
                      />
                    </div>
                  </div>

                  <div className="cy-grid-2" style={{ gap: 10 }}>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        Windows MT5 Bridge URL
                      </label>
                      <input
                        className="cy-input"
                        value={bridgeUrl}
                        onChange={(e) => setBridgeUrl(e.target.value)}
                        placeholder="http://127.0.0.1:8010"
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        Bridge API Key (Write-Only)
                      </label>
                      <input
                        className="cy-input"
                        type="password"
                        value={bridgeApiKey}
                        onChange={(e) => setBridgeApiKey(e.target.value)}
                        placeholder="Matches CYRVANTA_MT5_BRIDGE_API_KEY"
                      />
                    </div>
                  </div>
                </>
              )}

              <div className="cy-grid-3" style={{ gap: 10 }}>
                <div>
                  <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                    Account Lot Mode
                  </label>
                  <select className="cy-select" value={lotMode} onChange={(e) => setLotMode(e.target.value)}>
                    <option value="standard">Standard (0.01+)</option>
                    <option value="mini">Mini (0.01+)</option>
                    <option value="cent">Cent / Micro ($10+)</option>
                    <option value="nano">Nano / 1-Unit ($10+)</option>
                  </select>
                </div>
                <div>
                  <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                    MT5 Magic Number
                  </label>
                  <input
                    className="cy-input cy-tabular"
                    type="number"
                    value={magicNumber}
                    onChange={(e) => setMagicNumber(e.target.value)}
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                    Max Slippage (Pips)
                  </label>
                  <input
                    className="cy-input cy-tabular"
                    type="number"
                    step="0.1"
                    value={maxSlippage}
                    onChange={(e) => setMaxSlippage(e.target.value)}
                  />
                </div>
              </div>

              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={autoTradeEnabled}
                  onChange={(e) => setAutoTradeEnabled(e.target.checked)}
                />
                Allow CYRVANTA Automation Bot to route Risk-Approved DEMO orders on this connection
              </label>

              <button
                type="button"
                className="cy-btn cy-btn-primary"
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  try {
                    await cyrvantaApi.addBroker(token, activeWorkspace.id, {
                      broker_type: brokerType,
                      account_label: accountLabel.trim() || "Demo Broker",
                      server_name: serverName.trim() || "demo-server",
                      environment: "demo",
                      credentials: {
                        mt5_login: mt5Login.trim(),
                        mt5_password: mt5Password,
                        bridge_url: bridgeUrl.trim(),
                        bridge_api_key: bridgeApiKey,
                        account_lot_mode: lotMode,
                        magic_number: Number(magicNumber) || 202601,
                        max_slippage_pips: Number(maxSlippage) || 1.5,
                        auto_trade_enabled: autoTradeEnabled,
                      },
                    });
                    setMt5Password("");
                    setBridgeApiKey("");
                    notify("Encrypted Demo broker profile saved. Passwords & API keys are write-only and redacted.");
                    await loadAll();
                  } catch (e: any) {
                    notify(e?.message || "Failed to save broker connection.", "err");
                  }
                }}
              >
                Save Encrypted Demo Broker Profile
              </button>
            </div>
          </div>

          {/* Saved Connections + Honest Reachability Tests */}
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Configured Broker Profiles ({brokers.length})</h3>
              <span className="cy-badge cy-badge-neutral">
                Runtime: {tradingStatus?.broker_adapter ?? "simulated_demo"}
              </span>
            </div>
            <p style={{ margin: "0 0 12px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Click <strong>Test</strong> to verify live reachability and latency. Unreachable MT5
              Windows Bridges are reported honestly (never faked as connected).
            </p>

            {brokers.length === 0 ? (
              <div className="cy-card-elevated" style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>
                No saved broker profiles yet. The workspace currently runs on the built-in{" "}
                <strong>Simulated Demo Broker</strong> (43 FX pairs). Save an MT5 Demo profile on the
                left to configure Windows MT5 Bridge automation.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                {brokers.map((b) => {
                  const tr = testResults[b.id];
                  return (
                    <div
                      key={b.id}
                      className="cy-card-elevated"
                      style={{
                        borderColor: b.is_active ? "rgba(0,213,235,0.45)" : undefined,
                        display: "flex",
                        flexDirection: "column",
                        gap: 8,
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <div>
                          <strong style={{ fontSize: 13.5 }}>{b.account_label}</strong>
                          <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                            {b.broker_type} · Server: {b.server_name}
                            {b.login_masked ? ` · Login: ${b.login_masked}` : ""}
                          </div>
                        </div>
                        <div style={{ display: "flex", gap: 6 }}>
                          <span className="cy-badge cy-badge-cyan">{b.environment}</span>
                          {b.is_active && <span className="cy-badge cy-badge-green">ACTIVE</span>}
                        </div>
                      </div>

                      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", fontSize: 11.5, color: "#94A3B8" }}>
                        <span>Lot Mode: <strong>{b.account_lot_mode}</strong></span>
                        <span>Magic: <strong>{b.magic_number}</strong></span>
                        <span>Max Slippage: <strong>{b.max_slippage_pips}p</strong></span>
                        {b.bridge_url && <span>Bridge: <code>{b.bridge_url}</code></span>}
                      </div>

                      {tr && (
                        <div
                          style={{
                            fontSize: 12,
                            padding: "7px 9px",
                            borderRadius: 8,
                            background: tr.reachable ? "rgba(22,163,74,0.14)" : "rgba(239,68,68,0.14)",
                            border: `1px solid ${tr.reachable ? "rgba(34,197,94,0.35)" : "rgba(239,68,68,0.4)"}`,
                            color: tr.reachable ? "#86EFAC" : "#FCA5A5",
                            display: "flex",
                            alignItems: "center",
                            gap: 7,
                          }}
                        >
                          {tr.reachable ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
                          <span>
                            {tr.message} ({tr.latency_ms}ms)
                          </span>
                        </div>
                      )}

                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className="cy-btn cy-btn-secondary"
                          style={{ padding: "5px 10px", fontSize: 12 }}
                          onClick={async () => {
                            if (!token || !activeWorkspace) return;
                            try {
                              const res = await cyrvantaApi.testBroker(token, activeWorkspace.id, b.id);
                              setTestResults((prev) => ({ ...prev, [b.id]: res }));
                            } catch (e: any) {
                              notify(e?.message || "Connection test failed.", "err");
                            }
                          }}
                        >
                          <RefreshCw size={12} /> Test Connection
                        </button>
                        {!b.is_active && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-primary"
                            style={{ padding: "5px 10px", fontSize: 12 }}
                            onClick={async () => {
                              if (!token || !activeWorkspace) return;
                              await cyrvantaApi.activateBroker(token, activeWorkspace.id, b.id);
                              notify(`Activated ${b.account_label} for workspace automation metadata.`);
                              await loadAll();
                            }}
                          >
                            Set Active
                          </button>
                        )}
                        <button
                          type="button"
                          className="cy-btn cy-btn-secondary"
                          style={{ padding: "5px 10px", fontSize: 12, color: "#FCA5A5" }}
                          onClick={async () => {
                            if (!token || !activeWorkspace) return;
                            await cyrvantaApi.deleteBroker(token, activeWorkspace.id, b.id);
                            notify(`Deleted ${b.account_label} and purged encrypted credentials.`);
                            await loadAll();
                          }}
                        >
                          <Trash2 size={12} /> Delete
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: BOT ORCHESTRATOR, LIVE POSITION MANAGEMENT & $10+ DEMO CAPITAL */}
      {!loading && tab === "bot" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Automation Bot & Autonomy Control</h3>
              <span className="cy-badge cy-badge-cyan">
                Mode: {(botData?.autonomy_mode ?? "assisted").toUpperCase()}
              </span>
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 8, marginBottom: 14 }}>
              {(["manual", "assisted", "autonomous"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  className={`cy-btn ${botData?.autonomy_mode === m ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ fontSize: 12, padding: "8px 6px", textTransform: "uppercase" }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    const authStrats =
                      m === "autonomous"
                        ? [
                            "eurusd_trend_following",
                            "multi_pair_trend_following",
                            "mean_reversion",
                            "breakout_strategy",
                            "macd_momentum",
                            "ema_scalping",
                            "smc_structure_pullback",
                          ]
                        : [];
                    await cyrvantaApi.updateMode(token, activeWorkspace.id, m, authStrats);
                    notify(`Workspace autonomy mode switched to ${m.toUpperCase()} (Demo Risk Engine enforced).`);
                    await loadAll();
                  }}
                >
                  {m}
                </button>
              ))}
            </div>

            <div style={{ display: "grid", gap: 10, fontSize: 12.5 }}>
              <div className="cy-grid-2" style={{ gap: 10 }}>
                <label className="cy-card-elevated" style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={Boolean(botData?.config?.enabled)}
                    onChange={async (e) => {
                      if (!token || !activeWorkspace) return;
                      await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, { enabled: e.target.checked });
                      notify(`Bot Orchestrator ${e.target.checked ? "ENABLED" : "PAUSED"}.`);
                      await loadAll();
                    }}
                  />
                  <span>Bot Orchestrator Armed</span>
                </label>
                <label className="cy-card-elevated" style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={Boolean(botData?.config?.respect_economic_blackout)}
                    onChange={async (e) => {
                      if (!token || !activeWorkspace) return;
                      await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                        respect_economic_blackout: e.target.checked,
                      });
                      notify("Economic news blackout guard updated.");
                      await loadAll();
                    }}
                  />
                  <span>High-Impact News Blackout</span>
                </label>
              </div>

              <div className="cy-card-elevated" style={{ display: "grid", gap: 9 }}>
                <strong style={{ fontSize: 13 }}>Live Position Management (Break-Even, Trailing Stop & Partial TP)</strong>
                <div className="cy-grid-3" style={{ gap: 8 }}>
                  <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={Boolean(pm.break_even_enabled)}
                      onChange={async (e) => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                          position_management: { break_even_enabled: e.target.checked },
                        });
                        await loadAll();
                      }}
                    />
                    Break-Even ({pm.break_even_trigger_r ?? 1}R)
                  </label>
                  <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={Boolean(pm.trailing_stop_enabled)}
                      onChange={async (e) => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                          position_management: { trailing_stop_enabled: e.target.checked },
                        });
                        await loadAll();
                      }}
                    />
                    Trailing ({pm.trailing_distance_pips ?? 18}p)
                  </label>
                  <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={Boolean(pm.partial_tp_enabled)}
                      onChange={async (e) => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                          position_management: { partial_tp_enabled: e.target.checked },
                        });
                        await loadAll();
                      }}
                    />
                    Partial TP ({Math.round((pm.partial_tp_close_fraction ?? 0.5) * 100)}%)
                  </label>
                </div>
              </div>

              <button
                type="button"
                className="cy-btn cy-btn-primary"
                disabled={cycleBusy}
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  setCycleBusy(true);
                  try {
                    const res = await cyrvantaApi.runBotCycle(token, activeWorkspace.id);
                    const c = res.cycle;
                    notify(
                      `Cycle ${c.cycle_id} completed (${c.autonomy_mode}): ${c.opportunities_evaluated} signals evaluated, ${c.proposals_staged} proposals staged, ${c.position_adjustments} SL/TP adjustments.`,
                    );
                    await loadAll();
                  } catch (e: any) {
                    notify(e?.message || "Bot cycle failed.", "err");
                  } finally {
                    setCycleBusy(false);
                  }
                }}
              >
                <Play size={14} /> {cycleBusy ? "Running Deterministic Cycle..." : "Run Bot Cycle Now"}
              </button>
            </div>
          </div>

          {/* $10+ Adaptive Demo Capital & Recent Cycles */}
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="cy-card">
              <h3 style={{ margin: "0 0 8px", fontSize: 15.5 }}>Adaptive Demo Account Capital ($10 – $10M)</h3>
              <p style={{ margin: "0 0 10px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
                Test realistic risk sizing on any account size down to <strong>$10.00</strong> via
                automatic cent/nano unit scaling.
              </p>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
                {[10, 50, 250, 1000, 10000].map((amt) => (
                  <button
                    key={amt}
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "5px 10px", fontSize: 12 }}
                    onClick={() => setDemoCapital(String(amt))}
                  >
                    ${amt.toLocaleString()}
                  </button>
                ))}
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <input
                  className="cy-input cy-tabular"
                  type="number"
                  min={10}
                  value={demoCapital}
                  onChange={(e) => setDemoCapital(e.target.value)}
                />
                <button
                  type="button"
                  className="cy-btn cy-btn-primary"
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    const val = Math.max(10, Number(demoCapital) || 10);
                    await cyrvantaApi.updateDemoCapital(token, activeWorkspace.id, val, true);
                    notify(`Simulated Demo Balance updated to $${val.toLocaleString()} with adaptive micro-sizing enabled.`);
                    await loadAll();
                  }}
                >
                  Apply Balance
                </button>
              </div>
            </div>

            <div className="cy-card">
              <h3 style={{ margin: "0 0 10px", fontSize: 14.5 }}>Recent Bot Orchestrator Cycles</h3>
              {(botData?.recent_cycles?.length ?? 0) === 0 ? (
                <p style={{ margin: 0, fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
                  No bot cycles executed in this session yet. Click &ldquo;Run Bot Cycle Now&rdquo; to evaluate Radar & manage positions.
                </p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
                  {botData.recent_cycles.slice(0, 5).map((c: any) => (
                    <div key={c.cycle_id} className="cy-card-elevated" style={{ fontSize: 12 }}>
                      <div style={{ display: "flex", justifyContent: "space-between" }}>
                        <strong>{c.cycle_id} · {c.autonomy_mode.toUpperCase()}</strong>
                        <span style={{ color: "#94A3B8" }}>
                          {c.proposals_staged} staged · {c.autonomous_orders_submitted} auto · {c.position_adjustments} SL adj
                        </span>
                      </div>
                      {c.skipped_reason && (
                        <div style={{ color: "#FBBF24", marginTop: 3 }}>Skipped: {c.skipped_reason}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: ACCOUNT & SECURITY (IAM, MFA, SESSIONS) */}
      {!loading && tab === "security" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>Identity & TOTP MFA Protection</h3>
            <div style={{ fontSize: 13, display: "grid", gap: 6, marginBottom: 14 }}>
              <div><strong>Name:</strong> {user?.full_name}</div>
              <div><strong>Email:</strong> {user?.email} ({user?.email_verified ? "Verified" : "Unverified"})</div>
              <div><strong>Role:</strong> <span className="cy-badge cy-badge-cyan">{user?.role}</span></div>
              <div>
                <strong>MFA Status:</strong>{" "}
                <span className={`cy-badge ${user?.mfa_enabled ? "cy-badge-green" : "cy-badge-amber"}`}>
                  {user?.mfa_enabled ? "ENABLED" : "NOT ENABLED"}
                </span>
              </div>
            </div>
            {!user?.mfa_enabled ? (
              <div style={{ display: "grid", gap: 8 }}>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  onClick={async () => {
                    if (!token) return;
                    setMfaSecret(await cyrvantaApi.mfaSetup(token));
                  }}
                >
                  Generate TOTP Authenticator Secret
                </button>
                {mfaSecret && (
                  <div className="cy-card-elevated" style={{ fontSize: 12 }}>
                    <div>Secret: <code>{mfaSecret.manual_secret}</code></div>
                    <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                      <input
                        className="cy-input"
                        placeholder="6-digit authenticator code"
                        value={mfaCode}
                        onChange={(e) => setMfaCode(e.target.value)}
                      />
                      <button
                        type="button"
                        className="cy-btn cy-btn-primary"
                        onClick={async () => {
                          if (!token) return;
                          try {
                            await cyrvantaApi.mfaEnable(token, mfaCode);
                            notify("TOTP Multi-Factor Authentication enabled.");
                            setMfaSecret(null);
                            setMfaCode("");
                            await refreshProfile();
                          } catch (e: any) {
                            notify(e?.message || "Invalid TOTP code.", "err");
                          }
                        }}
                      >
                        Enable MFA
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div style={{ fontSize: 12.5, color: "#4ADE80" }}>
                TOTP Multi-Factor Authentication is actively protecting your sign-ins.
              </div>
            )}
          </div>

          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>Active Sessions & Revocation</h3>
            <div style={{ display: "grid", gap: 8 }}>
              {sessions.map((s) => (
                <div
                  key={s.id}
                  className="cy-card-elevated"
                  style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}
                >
                  <div>
                    <strong>{s.device_label}</strong>
                    <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                      {s.ip_address ?? "local"} · {s.revoked ? "Revoked" : "Active"}
                    </div>
                  </div>
                  {!s.revoked && (
                    <button
                      type="button"
                      className="cy-btn cy-btn-secondary"
                      style={{ padding: "4px 10px", fontSize: 11.5 }}
                      onClick={async () => {
                        if (!token) return;
                        await cyrvantaApi.revokeSession(token, s.id);
                        notify(`Session ${s.id.slice(0, 8)} revoked.`);
                        await loadAll();
                      }}
                    >
                      Revoke
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: EMBEDDED SYSTEM OBSERVATORY */}
      {!loading && tab === "observatory" && (
        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Verified Infrastructure Telemetry</h3>
              <span className={`cy-badge ${obs?.overall_status === "operational" ? "cy-badge-green" : "cy-badge-amber"}`}>
                {obs?.overall_status ?? "checking"}
              </span>
            </div>
            <button type="button" className="cy-btn cy-btn-secondary" onClick={loadAll}>
              <RefreshCw size={13} /> Re-Verify
            </button>
          </div>
          <div className="cy-grid-4 cy-tabular" style={{ marginBottom: 14 }}>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>API AVG / P95</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 3 }}>
                {obs?.metrics?.api_latency_avg_ms ?? 0}ms / {obs?.metrics?.api_latency_p95_ms ?? 0}ms
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>5XX ERROR RATE</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 3 }}>
                {obs?.metrics?.server_error_rate_pct ?? 0}%
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>CPU LOAD (1M)</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 3 }}>
                {obs?.resources?.cpu_load_1m ?? 0}
              </div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>MEMORY USED</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 3 }}>
                {obs?.resources?.memory_used_pct != null ? `${obs.resources.memory_used_pct}%` : "N/A"}
              </div>
            </div>
          </div>
          <div className="cy-grid-2">
            {Object.entries(obs?.subsystems ?? {}).map(([name, info]: [string, any]) => (
              <div
                key={name}
                className="cy-card-elevated"
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 13 }}
              >
                <strong style={{ textTransform: "capitalize" }}>{name.replaceAll("_", " ")}</strong>
                <span className={`cy-badge ${info.status === "operational" ? "cy-badge-green" : "cy-badge-amber"}`}>
                  {info.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 5: SUBSCRIPTION PLANS */}
      {!loading && tab === "plans" && (
        <div className="cy-card">
          <h3 style={{ margin: "0 0 6px", fontSize: 15.5 }}>
            Subscription Entitlements ({sub?.entitlements?.display_name ?? "Explorer"} · {sub?.status ?? "trialing"})
          </h3>
          <p style={{ margin: "0 0 14px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
            Demo No-Op billing adapter active — no payment gateway charges or live card processing enabled yet.
          </p>
          <div className="cy-grid-2">
            {plans.map((p) => (
              <div
                key={p.tier_id}
                className="cy-card-elevated"
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                  borderColor: sub?.entitlements?.tier_id === p.tier_id ? "#00D5EB" : undefined,
                }}
              >
                <div>
                  <strong style={{ fontSize: 14 }}>{p.display_name}</strong>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                    Up to {p.max_forex_pairs} FX pairs · {p.max_active_strategies} active strategies
                  </div>
                </div>
                <button
                  type="button"
                  className={`cy-btn ${sub?.entitlements?.tier_id === p.tier_id ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ padding: "6px 12px", fontSize: 12 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.changeSubscription(token, activeWorkspace.id, p.tier_id);
                    notify(`Workspace tier switched to ${p.display_name} (Demo No-Op).`);
                    await loadAll();
                  }}
                >
                  {sub?.entitlements?.tier_id === p.tier_id ? "Active" : "Select"}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 6: FULL READABLE LEGAL POLICIES */}
      {tab === "legal" && <PolicyReader />}
    </AppShell>
  );
}
