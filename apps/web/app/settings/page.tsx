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
  Cloud,
  BellRing,
  Cpu,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PolicyReader } from "@/components/common/PolicyReader";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useUrlParam } from "@/hooks/useUrlParam";

const SETTINGS_TABS = [
  "brokers",
  "providers",
  "bot",
  "notifications",
  "security",
  "observatory",
  "plans",
  "legal",
] as const;
type SettingsTab = (typeof SETTINGS_TABS)[number];

export default function SettingsHubPage() {
  const { token, user, activeWorkspace, refreshProfile } = useAuth();
  const [tab, setTab] = useUrlParam<SettingsTab>("tab", "brokers", SETTINGS_TABS);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Broker & Multi-Broker Automation state
  const [brokers, setBrokers] = useState<any[]>([]);
  const [brokerType, setBrokerType] = useState<string>("mt5_bridge");
  const [accountLabel, setAccountLabel] = useState("My MT5 Demo Account");
  const [mt5Login, setMt5Login] = useState("");
  const [mt5Password, setMt5Password] = useState("");
  const [serverName, setServerName] = useState("ICMarketsSC-Demo");
  const [bridgeUrl, setBridgeUrl] = useState("http://127.0.0.1:8700");
  const [bridgeApiKey, setBridgeApiKey] = useState("");
  const [lotMode, setLotMode] = useState("mini");
  const [magicNumber, setMagicNumber] = useState("202601");
  const [maxSlippage, setMaxSlippage] = useState("1.5");
  const [autoTradeEnabled, setAutoTradeEnabled] = useState(true);
  const [testResults, setTestResults] = useState<Record<string, any>>({});

  // Real Data Providers & 24/7 Worker state
  const [providerStatus, setProviderStatus] = useState<any>(null);
  const [workerInfo, setWorkerInfo] = useState<any>(null);
  const [workerBusy, setWorkerBusy] = useState(false);

  // External Alert Channels (Telegram / Discord / SMTP)
  const [channels, setChannels] = useState<any[]>([]);
  const [chanType, setChanType] = useState<"telegram" | "discord" | "email_smtp">("telegram");
  const [chanLabel, setChanLabel] = useState("Desk Alerts");
  const [chanFieldA, setChanFieldA] = useState("");
  const [chanFieldB, setChanFieldB] = useState("");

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
      const ws = activeWorkspace.id;
      const [bList, bStat, tStat, sess, obsData, subData, pData, provData, wStat, chList] =
        await Promise.all([
          cyrvantaApi.listBrokers(token, ws),
          cyrvantaApi.botStatus(token, ws),
          cyrvantaApi.tradingStatus(token, ws),
          cyrvantaApi.listSessions(token),
          cyrvantaApi.observatory(token, ws),
          cyrvantaApi.getSubscription(token, ws),
          cyrvantaApi.subscriptionPlans(),
          cyrvantaApi.providersStatus(token, ws),
          cyrvantaApi.workerStatus(token, ws),
          cyrvantaApi.listNotificationChannels(token, ws),
        ]);
      setBrokers(bList);
      setBotData(bStat);
      setTradingStatus(tStat);
      setDemoCapital(String(tStat?.account?.equity_usd ?? 10000));
      setSessions(sess);
      setObs(obsData);
      setSub(subData);
      setPlans(pData.plans ?? []);
      setProviderStatus(provData);
      setWorkerInfo(wStat);
      setChannels(chList);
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
    { id: "brokers", label: "Brokers & MT5", icon: Cable },
    { id: "providers", label: "Data APIs & Quotas", icon: Cloud },
    { id: "bot", label: "Bot & Capital", icon: Bot },
    { id: "notifications", label: "Alert Channels", icon: BellRing },
    { id: "security", label: "Account & IAM", icon: Shield },
    { id: "observatory", label: "Observatory", icon: Activity },
    { id: "plans", label: "Plans", icon: CreditCard },
    { id: "legal", label: "Legal Policies", icon: Scale },
  ];

  const pm = botData?.config?.position_management ?? {};

  return (
    <AppShell
      title="Settings Hub"
      subtitle="Brokers (MT5 / OANDA / cTrader / IBKR), Real Data API Failover, 24/7 Worker, Alerts, IAM & Legal Policies"
    >
      {/* URL-Synced Tab Strip */}
      <div
        role="tablist"
        aria-label="Settings Sections"
        style={{
          display: "flex",
          gap: 6,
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
              role="tab"
              aria-selected={active}
              onClick={() => setTab(t.id)}
              className={`cy-btn ${active ? "cy-btn-primary" : "cy-btn-secondary"}`}
              style={{
                padding: "7px 12px",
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
          <CyrvantaLoader label="Loading broker profiles, API quota health, 24/7 daemon & workspace configuration..." />
        </div>
      ) : null}

      {/* TAB 1: MULTI-BROKER & MT5 AUTOMATION LOGINS */}
      {!loading && tab === "brokers" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Connect Demo Broker / Automation Account</h3>
              <span className="cy-badge cy-badge-cyan">
                <Lock size={11} /> Fernet Encrypted
              </span>
            </div>
            <p style={{ margin: "0 0 14px", fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
              Supports <strong>MetaTrader 5 (Windows Bridge)</strong>, <strong>OANDA v20 Practice (Linux-native REST)</strong>,{" "}
              <strong>cTrader Open API Demo</strong>, <strong>IBKR Client Portal Paper</strong>, and CYRVANTA&apos;s{" "}
              <strong>Simulated Demo Broker</strong>. Credentials are write-only and locked to DEMO.
            </p>

            <div style={{ display: "grid", gap: 10 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                  Broker Execution Adapter
                </label>
                <select className="cy-select" value={brokerType} onChange={(e) => setBrokerType(e.target.value)}>
                  <option value="mt5_bridge">MetaTrader 5 (Windows MT5 Bridge — Demo Enforced)</option>
                  <option value="oanda_demo">OANDA v20 fxTrade Practice (Linux-Native REST Demo)</option>
                  <option value="ctrader_demo">cTrader Open API Demo (OAuth / REST Gateway)</option>
                  <option value="ibkr_paper">Interactive Brokers Client Portal Paper (localhost:5000)</option>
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
                    Broker Server / Region
                  </label>
                  <input
                    className="cy-input"
                    value={serverName}
                    onChange={(e) => setServerName(e.target.value)}
                    placeholder="e.g. ICMarketsSC-Demo / fxpractice"
                  />
                </div>
              </div>

              {brokerType !== "simulated_demo" && (
                <>
                  <div className="cy-grid-2" style={{ gap: 10 }}>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        {brokerType === "oanda_demo" ? "OANDA Practice Account ID" : "Account / MT5 Login ID"}
                      </label>
                      <input
                        className="cy-input"
                        value={mt5Login}
                        onChange={(e) => setMt5Login(e.target.value)}
                        placeholder={brokerType === "oanda_demo" ? "101-001-1234567-001" : "e.g. 50981234"}
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        {brokerType === "oanda_demo" ? "OANDA API Token (Write-Only)" : "Password / Secret (Write-Only)"}
                      </label>
                      <input
                        className="cy-input"
                        type="password"
                        value={mt5Password}
                        onChange={(e) => setMt5Password(e.target.value)}
                        placeholder="Fernet encrypted at rest"
                      />
                    </div>
                  </div>

                  <div className="cy-grid-2" style={{ gap: 10 }}>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        Bridge / Gateway URL
                      </label>
                      <input
                        className="cy-input"
                        value={bridgeUrl}
                        onChange={(e) => setBridgeUrl(e.target.value)}
                        placeholder="http://127.0.0.1:8700"
                      />
                    </div>
                    <div>
                      <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                        Gateway / OAuth Key (Write-Only)
                      </label>
                      <input
                        className="cy-input"
                        type="password"
                        value={bridgeApiKey}
                        onChange={(e) => setBridgeApiKey(e.target.value)}
                        placeholder="Optional bridge/OAuth token"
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
                    Magic Number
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
                Allow CYRVANTA Automation Bot to route Risk-Approved DEMO orders on this profile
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
                    notify("Encrypted Demo broker profile saved. Passwords & keys are write-only and redacted.");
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

          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Configured Broker Profiles ({brokers.length})</h3>
              <span className="cy-badge cy-badge-neutral">
                Active Runtime: {tradingStatus?.broker_adapter ?? "simulated_demo"}
              </span>
            </div>
            <p style={{ margin: "0 0 12px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Click <strong>Test Connection</strong> for honest live reachability & latency verification.
            </p>

            {brokers.length === 0 ? (
              <div className="cy-card-elevated" style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>
                Running on built-in <strong>Simulated Demo Broker</strong> (43 FX pairs). Add an MT5,
                OANDA Practice, cTrader Demo, or IBKR Paper profile on the left to test external routing.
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
                            {b.broker_type} · {b.server_name}
                            {b.login_masked ? ` · Login: ${b.login_masked}` : ""}
                          </div>
                        </div>
                        <div style={{ display: "flex", gap: 6 }}>
                          <span className="cy-badge cy-badge-cyan">{b.environment}</span>
                          {b.is_active && <span className="cy-badge cy-badge-green">ACTIVE</span>}
                        </div>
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
                          <span>{tr.message} ({tr.latency_ms}ms)</span>
                        </div>
                      )}
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className="cy-btn cy-btn-secondary"
                          style={{ padding: "5px 10px", fontSize: 12 }}
                          onClick={async () => {
                            if (!token || !activeWorkspace) return;
                            const res = await cyrvantaApi.testBroker(token, activeWorkspace.id, b.id);
                            setTestResults((prev) => ({ ...prev, [b.id]: res }));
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
                              notify(`Activated ${b.account_label}.`);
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
                            notify(`Deleted ${b.account_label}.`);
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

      {/* TAB 2: MULTI-PROVIDER REAL DATA, QUOTA PROTECTION & 24/7 BACKGROUND WORKER */}
      {!loading && tab === "providers" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="cy-grid-2">
            {/* Quotes & OHLC Failover Chain */}
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                <h3 style={{ margin: 0, fontSize: 15.5 }}>Live Quotes & OHLC Failover Chain</h3>
                <span className="cy-badge cy-badge-cyan">Auto-Failover + Cache</span>
              </div>
              <p style={{ margin: "0 0 12px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
                Order: Twelve Data → Finnhub → iTick → Alpha Vantage → Broker Fallback. TTL caching &
                circuit-breaker cooldowns protect your free/paid token quotas automatically.
              </p>
              <div style={{ display: "grid", gap: 8 }}>
                {(providerStatus?.market_data_failover_chain ?? []).map((p: any) => (
                  <div key={p.provider} className="cy-card-elevated cy-tabular" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
                    <div>
                      <strong style={{ textTransform: "uppercase" }}>{p.provider.replaceAll("_", " ")}</strong>
                      <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                        Quota: {p.minute_used}/{p.minute_limit} min · {p.day_used}/{p.day_limit} day · Cache hits: {p.cache_hits}
                      </div>
                    </div>
                    <span className={`cy-badge ${p.status === "ready" ? "cy-badge-green" : p.status === "cooldown" ? "cy-badge-amber" : "cy-badge-neutral"}`}>
                      {p.status}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* FX Converter (Keyless) + Macro + 24/7 Worker */}
            <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div className="cy-card">
                <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>FX Converters & Macro Providers</h3>
                <div style={{ display: "grid", gap: 8 }}>
                  {(providerStatus?.fx_converter_chain ?? []).map((p: any) => (
                    <div key={p.provider} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
                      <div>
                        <strong style={{ textTransform: "uppercase" }}>{p.provider.replaceAll("_", " ")}</strong>
                        <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                          {p.keyless ? "No API key needed (works out-of-the-box)" : "API key active"} · Cache hits: {p.cache_hits}
                        </div>
                      </div>
                      <span className="cy-badge cy-badge-green">{p.keyless ? "KEYLESS READY" : p.status}</span>
                    </div>
                  ))}
                  {providerStatus?.fred_macro && (
                    <div className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
                      <div>
                        <strong>FRED (Federal Reserve Macro)</strong>
                        <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                          FEDFUNDS, CPI, UNRATE, 10Y Treasury, DEXUSEU
                        </div>
                      </div>
                      <span className={`cy-badge ${providerStatus.fred_macro.configured ? "cy-badge-green" : "cy-badge-neutral"}`}>
                        {providerStatus.fred_macro.status}
                      </span>
                    </div>
                  )}
                  {providerStatus?.news_intelligence && (
                    <div className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
                      <div>
                        <strong>Finnhub FX News & Economic Calendar</strong>
                        <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                          Active source: {providerStatus.news_intelligence.provider}
                        </div>
                      </div>
                      <span className={`cy-badge ${providerStatus.news_intelligence.configured ? "cy-badge-green" : "cy-badge-amber"}`}>
                        {providerStatus.news_intelligence.configured ? "LIVE KEYED" : "DEMO FALLBACK"}
                      </span>
                    </div>
                  )}
                </div>
              </div>

              {/* 24/7 Headless Background Execution Daemon */}
              <div className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                  <h3 style={{ margin: 0, fontSize: 15, display: "flex", alignItems: "center", gap: 6 }}>
                    <Cpu size={15} color="#00D5EB" /> 24/7 Headless Background Daemon
                  </h3>
                  <span className={`cy-badge ${workerInfo?.worker?.running ? "cy-badge-green" : "cy-badge-amber"}`}>
                    {workerInfo?.worker?.running ? "RUNNING 24/7" : "STANDBY"}
                  </span>
                </div>
                <div className="cy-tabular" style={{ fontSize: 12.5, color: "var(--cy-text-secondary)", marginBottom: 10 }}>
                  Interval: <strong>{workerInfo?.worker?.interval_seconds ?? 15}s</strong> · Cycles executed:{" "}
                  <strong style={{ color: "#F8FAFC" }}>{workerInfo?.worker?.cycles_executed ?? 0}</strong> · WS Clients:{" "}
                  <strong>{workerInfo?.ws_connections_total ?? 0}</strong>
                </div>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  disabled={workerBusy}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    setWorkerBusy(true);
                    try {
                      const res = await cyrvantaApi.triggerWorkerTick(token, activeWorkspace.id);
                      notify(
                        `Daemon pass #${res.tick_result.cycles_executed} complete: ${res.tick_result.workspaces_checked} workspace(s), ${res.tick_result.alerts_triggered} alerts triggered, ${res.tick_result.position_adjustments} SL/TP adjustments.`,
                      );
                      await loadAll();
                    } finally {
                      setWorkerBusy(false);
                    }
                  }}
                >
                  <Play size={13} /> {workerBusy ? "Executing Headless Worker Pass..." : "Trigger Daemon Tick Now"}
                </button>
              </div>
            </div>
          </div>

          {/* Honest Server-Side API Key Guide */}
          <div className="cy-card">
            <h3 style={{ margin: "0 0 8px", fontSize: 15 }}>Server-Side API Key Policy (.env Only — Zero Browser Exposure)</h3>
            <p style={{ margin: "0 0 10px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Per Security Rule #1, third-party API keys are loaded strictly in backend <code>.env</code> and NEVER
              shipped to browser JavaScript. <strong>Frankfurter</strong> and <strong>ExchangeRate-API Open</strong> work
              immediately with zero key; add any of the optional keys below to <code>.env</code> and restart the backend to
              unlock live upstream market feeds:
            </p>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 8, fontSize: 12 }}>
              {(providerStatus?.env_configuration_guide?.optional_env_keys ?? []).map((item: string) => (
                <div key={item} className="cy-card-elevated">
                  <code>{item}</code>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: BOT ORCHESTRATOR, LIVE POSITION MANAGEMENT & $10+ DEMO CAPITAL */}
      {!loading && tab === "bot" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Automation Bot & Autonomy Control (DB Persisted)</h3>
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
                    notify(`Workspace autonomy mode switched to ${m.toUpperCase()}.`);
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
                      notify(`Bot Orchestrator ${e.target.checked ? "ARMED (24/7 Daemon Active)" : "PAUSED"}.`);
                      await loadAll();
                    }}
                  />
                  <span>Arm 24/7 Bot Orchestrator</span>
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
                      notify("Economic news blackout guard saved to DB.");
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
                      `Cycle ${c.cycle_id} (${c.autonomy_mode}): ${c.opportunities_evaluated} signals checked, ${c.proposals_staged} staged, ${c.position_adjustments} SL/TP adjustments.`,
                    );
                    await loadAll();
                  } finally {
                    setCycleBusy(false);
                  }
                }}
              >
                <Play size={14} /> {cycleBusy ? "Running 6-Strategy Bot Cycle..." : "Run Bot Cycle Now"}
              </button>
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="cy-card">
              <h3 style={{ margin: "0 0 8px", fontSize: 15.5 }}>Adaptive Demo Capital ($10 – $10M)</h3>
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
                    notify(`Simulated Demo Balance updated to $${val.toLocaleString()}.`);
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
                  No cycles executed yet in this session.
                </p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 7 }}>
                  {botData.recent_cycles.slice(0, 5).map((c: any) => (
                    <div key={c.cycle_id} className="cy-card-elevated" style={{ fontSize: 12 }}>
                      <strong>{c.cycle_id} · {c.autonomy_mode.toUpperCase()}</strong> — {c.proposals_staged} staged ·{" "}
                      {c.autonomous_orders_submitted} auto · {c.position_adjustments} SL adj
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: TELEGRAM / DISCORD / SMTP ALERT CHANNELS */}
      {!loading && tab === "notifications" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>Add Encrypted Alert Channel</h3>
            <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              Receive trade execution, Emergency Stop, and Price Alert notifications via Telegram, Discord, or SMTP Email.
            </p>
            <div style={{ display: "grid", gap: 10 }}>
              <select className="cy-select" value={chanType} onChange={(e) => setChanType(e.target.value as any)}>
                <option value="telegram">Telegram Bot (Bot Token + Chat ID)</option>
                <option value="discord">Discord Webhook (HTTPS Webhook URL)</option>
                <option value="email_smtp">Email via Server SMTP</option>
              </select>
              <input className="cy-input" placeholder="Channel Label" value={chanLabel} onChange={(e) => setChanLabel(e.target.value)} />
              <input
                className="cy-input"
                type={chanType === "email_smtp" ? "email" : "password"}
                placeholder={
                  chanType === "telegram"
                    ? "Telegram Bot Token (write-only)"
                    : chanType === "discord"
                      ? "https://discord.com/api/webhooks/..."
                      : "Recipient Email"
                }
                value={chanFieldA}
                onChange={(e) => setChanFieldA(e.target.value)}
              />
              {chanType === "telegram" && (
                <input
                  className="cy-input"
                  placeholder="Telegram Chat ID"
                  value={chanFieldB}
                  onChange={(e) => setChanFieldB(e.target.value)}
                />
              )}
              <button
                type="button"
                className="cy-btn cy-btn-primary"
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  const config =
                    chanType === "telegram"
                      ? { bot_token: chanFieldA, chat_id: chanFieldB }
                      : chanType === "discord"
                        ? { webhook_url: chanFieldA }
                        : { to_email: chanFieldA || user?.email };
                  await cyrvantaApi.addNotificationChannel(token, activeWorkspace.id, {
                    channel_type: chanType,
                    label: chanLabel || "Alerts",
                    config,
                  });
                  setChanFieldA("");
                  setChanFieldB("");
                  notify(`Saved encrypted ${chanType} alert channel.`);
                  await loadAll();
                }}
              >
                Save Encrypted Channel
              </button>
            </div>
          </div>

          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>Configured Alert Channels ({channels.length})</h3>
            {channels.length === 0 ? (
              <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>
                No external alert channels configured yet.
              </p>
            ) : (
              <div style={{ display: "grid", gap: 8 }}>
                {channels.map((ch) => (
                  <div key={ch.id} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <div>
                      <strong>{ch.label}</strong>
                      <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>{ch.channel_type}</div>
                    </div>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="cy-btn cy-btn-secondary"
                        style={{ padding: "5px 9px", fontSize: 11.5 }}
                        onClick={async () => {
                          if (!token || !activeWorkspace) return;
                          const res = await cyrvantaApi.testNotificationChannel(token, activeWorkspace.id, ch.id);
                          notify(
                            res.delivered
                              ? `Delivered test message to ${ch.label}.`
                              : `Delivery notice (${ch.label}): ${res.reason || "Check credentials/network."}`,
                            res.delivered ? "ok" : "err",
                          );
                        }}
                      >
                        Test
                      </button>
                      <button
                        type="button"
                        className="cy-btn cy-btn-secondary"
                        style={{ padding: "5px 8px", color: "#FCA5A5" }}
                        onClick={async () => {
                          if (!token || !activeWorkspace) return;
                          await cyrvantaApi.deleteNotificationChannel(token, activeWorkspace.id, ch.id);
                          await loadAll();
                        }}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 5: ACCOUNT & SECURITY */}
      {!loading && tab === "security" && (
        <div className="cy-grid-2">
          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>Identity & TOTP MFA</h3>
            <div style={{ fontSize: 13, display: "grid", gap: 6, marginBottom: 14 }}>
              <div><strong>Name:</strong> {user?.full_name}</div>
              <div><strong>Email:</strong> {user?.email} ({user?.email_verified ? "Verified" : "Unverified"})</div>
              <div><strong>Role:</strong> <span className="cy-badge cy-badge-cyan">{user?.role}</span></div>
              <div>
                <strong>MFA:</strong>{" "}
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
                      <input className="cy-input" placeholder="6-digit code" value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} />
                      <button
                        type="button"
                        className="cy-btn cy-btn-primary"
                        onClick={async () => {
                          if (!token) return;
                          await cyrvantaApi.mfaEnable(token, mfaCode);
                          notify("TOTP MFA enabled.");
                          setMfaSecret(null);
                          setMfaCode("");
                          await refreshProfile();
                        }}
                      >
                        Enable MFA
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div style={{ fontSize: 12.5, color: "#4ADE80" }}>TOTP MFA is actively protecting this account.</div>
            )}
          </div>

          <div className="cy-card">
            <h3 style={{ margin: "0 0 10px", fontSize: 15.5 }}>Active Sessions & Refresh Token Rotation</h3>
            <div style={{ display: "grid", gap: 8 }}>
              {sessions.map((s) => (
                <div key={s.id} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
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

      {/* TAB 6: SYSTEM OBSERVATORY */}
      {!loading && tab === "observatory" && (
        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Verified Infrastructure & Prometheus Telemetry</h3>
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
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 3 }}>{obs?.metrics?.server_error_rate_pct ?? 0}%</div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>CPU LOAD (1M)</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 3 }}>{obs?.resources?.cpu_load_1m ?? 0}</div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>PROMETHEUS METRICS</div>
              <div style={{ fontSize: 13, fontWeight: 700, marginTop: 6, color: "#00D5EB" }}>/metrics (live)</div>
            </div>
          </div>
          <div className="cy-grid-2">
            {Object.entries(obs?.subsystems ?? {}).map(([name, info]: [string, any]) => (
              <div key={name} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 13 }}>
                <strong style={{ textTransform: "capitalize" }}>{name.replaceAll("_", " ")}</strong>
                <span className={`cy-badge ${info.status === "operational" ? "cy-badge-green" : "cy-badge-amber"}`}>
                  {info.status}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 7: PLANS */}
      {!loading && tab === "plans" && (
        <div className="cy-card">
          <h3 style={{ margin: "0 0 6px", fontSize: 15.5 }}>
            Subscription Entitlements ({sub?.entitlements?.display_name ?? "Explorer"} · {sub?.status ?? "trialing"})
          </h3>
          <p style={{ margin: "0 0 14px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
            Demo No-Op billing active (HMAC-SHA256 Stripe webhook verifier ready for commercial launch).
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
                    Up to {p.max_forex_pairs} FX pairs · {p.max_active_strategies} strategies
                  </div>
                </div>
                <button
                  type="button"
                  className={`cy-btn ${sub?.entitlements?.tier_id === p.tier_id ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ padding: "6px 12px", fontSize: 12 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.changeSubscription(token, activeWorkspace.id, p.tier_id);
                    notify(`Workspace tier switched to ${p.display_name}.`);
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

      {/* TAB 8: FULL LEGAL POLICIES */}
      {tab === "legal" && <PolicyReader />}
    </AppShell>
  );
}
