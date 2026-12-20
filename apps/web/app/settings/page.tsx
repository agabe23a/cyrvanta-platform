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
  Rocket,
  Download,
  Webhook,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { PolicyReader } from "@/components/common/PolicyReader";
import { CyrvantaWorkspaceSkeleton } from "@/components/motion/CyrvantaLoader";
import { useToast } from "@/components/common/ToastProvider";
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
  "readiness",
  "plans",
  "legal",
] as const;
type SettingsTab = (typeof SETTINGS_TABS)[number];

const LIVE_UNSUPPORTED_PRESETS = new Set(["simulated_demo", "ctrader_demo", "ibkr_paper"]);

function resolveBrokerAdapterId(presetType: string, env: "demo" | "live"): string {
  if (env === "demo") return presetType;
  if (presetType === "mt5_bridge") return "mt5_live";
  return presetType.endsWith("_demo") ? `${presetType.slice(0, -5)}_live` : presetType;
}

export default function SettingsHubPage() {
  const { token, user, activeWorkspace, refreshProfile } = useAuth();
  const toast = useToast();
  const [tab, setTab] = useUrlParam<SettingsTab>("tab", "brokers", SETTINGS_TABS);
  const [loading, setLoading] = useState(true);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Broker & Multi-Broker Automation state
  const [brokers, setBrokers] = useState<any[]>([]);
  const [brokerDirectory, setBrokerDirectory] = useState<any[]>([]);
  const [brokerXRay, setBrokerXRay] = useState<any>(null);
  const [xraySymbol, setXraySymbol] = useState("EURUSD");
  const [tvWebhook, setTvWebhook] = useState<any>(null);
  const [readinessGate, setReadinessGate] = useState<any>(null);
  const [brokerEnv, setBrokerEnv] = useState<"demo" | "live">("demo");
  const [liveEnvConfirm, setLiveEnvConfirm] = useState(false);
  const [envBusy, setEnvBusy] = useState(false);
  const [brokerType, setBrokerType] = useState<string>("ic_markets_demo");
  const [accountLabel, setAccountLabel] = useState("IC Markets Raw Demo");
  const [mt5Login, setMt5Login] = useState("");
  const [mt5Password, setMt5Password] = useState("");
  const [serverName, setServerName] = useState("ICMarketsSC-Demo");
  const [bridgeUrl, setBridgeUrl] = useState("http://127.0.0.1:8700");
  const [bridgeApiKey, setBridgeApiKey] = useState("");
  const [lotMode, setLotMode] = useState("mini");
  const [magicNumber, setMagicNumber] = useState("202601");
  const [maxSlippage, setMaxSlippage] = useState("1.5");
  const [autoTradeEnabled, setAutoTradeEnabled] = useState(true);
  const [showAdvancedBroker, setShowAdvancedBroker] = useState(false);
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

  // Bot, Scaling & Position Management state
  const [botData, setBotData] = useState<any>(null);
  const [tradingStatus, setTradingStatus] = useState<any>(null);
  const [demoCapital, setDemoCapital] = useState("10000");
  const [cycleBusy, setCycleBusy] = useState(false);
  const [cfgLotMode, setCfgLotMode] = useState("standard");
  const [cfgAdaptiveMicro, setCfgAdaptiveMicro] = useState(true);
  const [cfgRiskPct, setCfgRiskPct] = useState(1.0);
  const [cfgDailyPct, setCfgDailyPct] = useState(3.0);
  const [cfgMaxDdPct, setCfgMaxDdPct] = useState(10.0);
  const [savingLimits, setSavingLimits] = useState(false);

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
      const [
        bList,
        bStat,
        tStat,
        rStat,
        sess,
        obsData,
        subData,
        pData,
        provData,
        wStat,
        chList,
        dirData,
        xrayData,
        tvData,
        readyData,
      ] = await Promise.all([
        cyrvantaApi.listBrokers(token, ws),
        cyrvantaApi.botStatus(token, ws),
        cyrvantaApi.tradingStatus(token, ws),
        cyrvantaApi.riskStatus(token, ws).catch(() => null),
        cyrvantaApi.listSessions(token),
        cyrvantaApi.observatory(token, ws),
        cyrvantaApi.getSubscription(token, ws),
        cyrvantaApi.subscriptionPlans(),
        cyrvantaApi.providersStatus(token, ws),
        cyrvantaApi.workerStatus(token, ws),
        cyrvantaApi.listNotificationChannels(token, ws),
        cyrvantaApi.brokersDirectory().catch(() => ({ brokers: [] })),
        cyrvantaApi.brokerXRay(token, ws, "EURUSD").catch(() => null),
        cyrvantaApi.tradingViewWebhookConfig(token, ws).catch(() => null),
        cyrvantaApi.systemReadiness().catch(() => null),
      ]);
      setBrokers(bList);
      setBotData(bStat);
      setTradingStatus(tStat);
      setDemoCapital(String(tStat?.account?.equity_usd ?? 10000));
      if (rStat?.limits) {
        setCfgLotMode(rStat.limits.account_lot_mode ?? "standard");
        setCfgAdaptiveMicro(Boolean(rStat.limits.adaptive_micro_sizing ?? true));
        setCfgRiskPct(Number(rStat.limits.max_per_trade_pct ?? 1.0));
        setCfgDailyPct(Number(rStat.limits.max_daily_loss_pct ?? 3.0));
        setCfgMaxDdPct(Number(rStat.limits.max_drawdown_pct ?? 10.0));
      }
      setSessions(sess);
      setObs(obsData);
      setSub(subData);
      setPlans(pData.plans ?? []);
      setProviderStatus(provData);
      setWorkerInfo(wStat);
      setChannels(chList);
      setBrokerDirectory(dirData?.brokers ?? []);
      setBrokerXRay(xrayData);
      setTvWebhook(tvData);
      setReadinessGate(readyData);
    } catch (e: any) {
      const m = e?.message || "Failed to load settings.";
      setBanner({ kind: "err", text: m });
      toast.error(m, "Settings Load Error");
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace?.id]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const notify = (text: string, kind: "ok" | "err" = "ok") => {
    setBanner({ kind, text });
    if (kind === "ok") {
      toast.success(text);
    } else {
      toast.notApplied(text);
    }
  };

  const tabs: { id: SettingsTab; label: string; icon: React.ComponentType<{ size?: number }> }[] = [
    { id: "brokers", label: "Brokers & X-Ray", icon: Cable },
    { id: "providers", label: "Data APIs & Quotas", icon: Cloud },
    { id: "bot", label: "Bot & Webhooks", icon: Bot },
    { id: "notifications", label: "Alert Channels", icon: BellRing },
    { id: "security", label: "Account & IAM", icon: Shield },
    { id: "observatory", label: "Observatory", icon: Activity },
    { id: "readiness", label: "Launch Gate", icon: Rocket },
    { id: "plans", label: "Plans", icon: CreditCard },
    { id: "legal", label: "Legal Policies", icon: Scale },
  ];

  const pm = botData?.config?.position_management ?? {};

  return (
    <AppShell
      title="Settings Hub"
      subtitle="Top Global Brokers (IC Markets, Pepperstone, FP Markets, Tickmill, XM, HFM), Broker X-Ray, Data Failover, Webhooks & Launch Gate"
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
        <CyrvantaWorkspaceSkeleton label="Loading broker profiles, API quota health, 24/7 daemon & workspace configuration..." />
      ) : null}

      {/* TAB 1: TOP GLOBAL BROKERS, ONE-CLICK SYMBOL IMPORT & BROKER X-RAY */}
      {!loading && tab === "brokers" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          {/* Quick-Select Top Global Brokers Strip */}
          {brokerDirectory.length > 0 && (
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15 }}>Top Global Institutional &amp; Retail Brokers</h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                    Click any broker preset to auto-populate its server, protocol &amp; execution specifications.
                  </div>
                </div>
                <span className="cy-badge cy-badge-cyan">{brokerDirectory.length} SUPPORTED VENUES</span>
              </div>
              <div style={{ display: "flex", gap: 7, flexWrap: "wrap" }}>
                {brokerDirectory.map((b: any) => (
                  <button
                    key={b.broker_type}
                    type="button"
                    disabled={brokerEnv === "live" && LIVE_UNSUPPORTED_PRESETS.has(b.broker_type)}
                    className={`cy-btn ${brokerType === b.broker_type ? "cy-btn-primary" : "cy-btn-secondary"}`}
                    style={{ padding: "6px 11px", fontSize: 12 }}
                    onClick={() => {
                      setBrokerType(b.broker_type);
                      setAccountLabel(
                        brokerEnv === "live"
                          ? b.display_name.replace(/\s*\(?Demo\)?/gi, " Live")
                          : b.display_name,
                      );
                      setServerName(
                        brokerEnv === "live"
                          ? b.live_servers?.[0] || "live-server"
                          : b.demo_servers?.[0] || "demo-server",
                      );
                      if (b.default_endpoint_hint && b.default_endpoint_hint !== "in-process") {
                        setBridgeUrl(b.default_endpoint_hint);
                      }
                    }}
                  >
                    {b.short_name} · {b.typical_eurusd_spread_pips}p{b.execution_supported === false ? " · Probe" : ""}
                  </button>
                ))}
              </div>
            </div>
          )}

        <div className="cy-grid-2">
          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>
                Connect {brokerEnv === "live" ? "Live" : "Demo"} Broker Account
              </h3>
              <span className={`cy-badge ${brokerEnv === "live" ? "cy-badge-red" : "cy-badge-cyan"}`}>
                <Lock size={11} /> Fernet Encrypted
              </span>
            </div>
            <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
              Supports <strong>IC Markets</strong>, <strong>Pepperstone</strong>, <strong>FP Markets</strong>,{" "}
              <strong>Tickmill</strong>, <strong>XM</strong>, <strong>HFM</strong>, <strong>OANDA v20</strong>,{" "}
              <strong>Cloud MT5</strong> &amp; <strong>Windows MT5 Bridge</strong>. Passwords and tokens are write-only.
            </p>

            <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
              <button
                type="button"
                className={`cy-btn ${brokerEnv === "demo" ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ flex: 1, fontSize: 12, padding: "7px 10px" }}
                onClick={() => setBrokerEnv("demo")}
              >
                Demo / Practice Account
              </button>
              <button
                type="button"
                className={`cy-btn ${brokerEnv === "live" ? "cy-btn-danger" : "cy-btn-secondary"}`}
                style={{ flex: 1, fontSize: 12, padding: "7px 10px" }}
                onClick={() => {
                  setBrokerEnv("live");
                  if (LIVE_UNSUPPORTED_PRESETS.has(brokerType)) {
                    setBrokerType("ic_markets_demo");
                    setAccountLabel("IC Markets Live");
                    setServerName("ICMarketsSC-MT5-2");
                  }
                }}
              >
                Live Real Account {tradingStatus?.allow_live_trading ? "" : "(Requires .env Opt-In)"}
              </button>
            </div>

            <div style={{ display: "grid", gap: 10 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                  Broker Execution Venue · Adapter:{" "}
                  <code>{resolveBrokerAdapterId(brokerType, brokerEnv)}</code>
                </label>
                <select className="cy-select" value={brokerType} onChange={(e) => setBrokerType(e.target.value)}>
                  <option value="ic_markets_demo">IC Markets — Raw Spread (MT5 Bridge)</option>
                  <option value="pepperstone_demo">Pepperstone — Razor (MT5 Bridge)</option>
                  <option value="fp_markets_demo">FP Markets — Raw ECN (MT5 Bridge)</option>
                  <option value="tickmill_demo">Tickmill — Raw MT5</option>
                  <option value="xm_mt5_demo">XM Global — Ultra Low / Micro MT5</option>
                  <option value="hfm_mt5_demo">HFM (HotForex) — Zero / Pro / Cent MT5</option>
                  <option value="oanda_demo">OANDA v20 fxTrade REST API</option>
                  <option value="ctrader_demo" disabled={brokerEnv === "live"}>cTrader Open API Demo (Probe Only)</option>
                  <option value="ibkr_paper" disabled={brokerEnv === "live"}>Interactive Brokers Client Portal Paper (Probe Only)</option>
                  <option value="mt5_bridge">Custom MetaTrader 5 Bridge (Windows MT5)</option>
                  <option value="cloud_mt5_demo">Cloud MT5 Gateway (MetaAPI)</option>
                  <option value="simulated_demo" disabled={brokerEnv === "live"}>CYRVANTA Paper Broker Engine (112 Global Instruments)</option>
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
                    placeholder={
                      brokerEnv === "live"
                        ? "e.g. ICMarketsSC-MT5-2 / fxtrade"
                        : "e.g. ICMarketsSC-Demo / fxpractice"
                    }
                  />
                </div>
              </div>

              {brokerType !== "simulated_demo" && (
                <div className="cy-grid-2" style={{ gap: 10 }}>
                  <div>
                    <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                      {brokerType === "oanda_demo"
                        ? `OANDA ${brokerEnv === "live" ? "Live" : "Practice"} Account ID`
                        : brokerType === "cloud_mt5_demo"
                          ? "Cloud MT5 Account ID"
                          : "Account / MT5 Login ID"}
                    </label>
                    <input
                      className="cy-input"
                      value={mt5Login}
                      onChange={(e) => setMt5Login(e.target.value)}
                      placeholder={
                        brokerType === "oanda_demo"
                          ? "101-001-1234567-001"
                          : brokerType === "cloud_mt5_demo"
                            ? "metaapi-acct-id"
                            : "e.g. 50981234"
                      }
                    />
                  </div>
                  <div>
                    <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                      {brokerType === "oanda_demo"
                        ? "OANDA API Token (Write-Only)"
                        : brokerType === "cloud_mt5_demo"
                          ? "Cloud MT5 Auth Token (Write-Only)"
                          : "Password / Secret (Write-Only)"}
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
              )}

              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 2 }}>
                <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                  Only <strong>Broker, Login, Password &amp; Server</strong> are required. Smart defaults handle the rest.
                </span>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "4px 10px", fontSize: 11 }}
                  onClick={() => setShowAdvancedBroker((v) => !v)}
                >
                  {showAdvancedBroker ? "Hide Advanced Options" : "Advanced Options (Optional)"}
                </button>
              </div>

              {showAdvancedBroker && (
                <div style={{ display: "grid", gap: 10, padding: 10, borderRadius: 10, background: "rgba(7,20,38,0.65)", border: "1px solid var(--cy-border-subtle)" }}>
                  {brokerType !== "simulated_demo" && (
                    <div className="cy-grid-2" style={{ gap: 10 }}>
                      <div>
                        <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                          Bridge / Gateway URL (Auto-Configured)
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
                          Gateway / OAuth Key (Optional)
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
                </div>
              )}

              <div className="cy-card-elevated" style={{ fontSize: 12, lineHeight: 1.55, color: "var(--cy-text-secondary)" }}>
                <strong style={{ color: "#00D5EB" }}>Windows MetaTrader 5 (Demo OR Real Account):</strong>{" "}
                Run <code>scripts\mt5_windows_connector.bat</code> (or add <code>--live</code> for Real MT5 accounts),
                keep MT5 open with <strong>Algo Trading</strong> enabled, and save your required Account ID, Password &amp; Server above.
                On Ubuntu Linux use <code>./scripts/ubuntu_mt5_docker.sh</code>.
              </div>

              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={autoTradeEnabled}
                  onChange={(e) => setAutoTradeEnabled(e.target.checked)}
                />
                Allow Automation Bot to route Risk-Approved {brokerEnv.toUpperCase()} orders on this profile
              </label>

              <button
                type="button"
                className={`cy-btn ${brokerEnv === "live" ? "cy-btn-danger" : "cy-btn-primary"}`}
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  if (brokerType !== "simulated_demo" && (!mt5Login.trim() || !mt5Password.trim() || !serverName.trim())) {
                    notify(
                      `Account ID / Login, Password / API Token, and Broker Server are strictly required for ${brokerEnv.toUpperCase()} accounts.`,
                      "err",
                    );
                    return;
                  }
                  try {
                    const resolvedType = resolveBrokerAdapterId(brokerType, brokerEnv);
                    await cyrvantaApi.addBroker(token, activeWorkspace.id, {
                      broker_type: resolvedType,
                      account_label: accountLabel.trim() || (brokerEnv === "live" ? "Live Broker" : "Demo Broker"),
                      server_name: serverName.trim() || (brokerEnv === "live" ? "live-server" : "demo-server"),
                      environment: brokerEnv,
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
                    notify(`Encrypted ${brokerEnv.toUpperCase()} broker profile saved (${resolvedType}). Keys are write-only.`);
                    await loadAll();
                  } catch (e: any) {
                    notify(e?.message || "Failed to save broker connection.", "err");
                  }
                }}
              >
                Save Encrypted {brokerEnv === "live" ? "LIVE" : "Demo"} Broker Profile
              </button>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ fontSize: 12 }}
                onClick={async () => {
                  try {
                    const res = await cyrvantaApi.mt5ConnectorScript("windows_bat");
                    const blob = new Blob([res.content], { type: "text/plain;charset=utf-8" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = res.filename;
                    a.click();
                    URL.revokeObjectURL(url);
                    notify("Downloaded 1-Click Windows MT5 Connector (.bat). Double-click it while MT5 Demo is open.");
                  } catch (e: any) {
                    notify(e?.message || "Unable to download MT5 connector launcher.", "err");
                  }
                }}
              >
                <Download size={13} /> Download 1-Click Windows MT5 Connector (.bat)
              </button>
              <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", lineHeight: 1.45 }}>
                On macOS/Linux or prefer zero local install? Select <strong>OANDA v20</strong>,{" "}
                <strong>cTrader Open API</strong>, or connect with a <strong>Cloud MT5 Gateway</strong> token in Advanced Options.
              </div>
            </div>
          </div>

          <div className="cy-card">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10, flexWrap: "wrap", gap: 6 }}>
              <h3 style={{ margin: 0, fontSize: 15.5 }}>Configured Broker Profiles ({brokers.length})</h3>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <span className={`cy-badge ${activeWorkspace?.trading_environment === "live" ? "cy-badge-red" : "cy-badge-cyan"}`}>
                  Workspace: {String(activeWorkspace?.trading_environment || "demo").toUpperCase()}
                </span>
                <span className="cy-badge cy-badge-neutral">
                  Runtime: {tradingStatus?.broker_adapter ?? "simulated_demo"}
                </span>
              </div>
            </div>

            {tradingStatus?.broker_healthy === false && (
              <div
                className="cy-card-elevated"
                style={{
                  marginBottom: 12,
                  borderColor: "rgba(239,68,68,0.45)",
                  color: "#FCA5A5",
                  fontSize: 12,
                }}
              >
                <strong>Active Broker Offline:</strong> {tradingStatus.broker_error || "Verify bridge/API credentials and click Test Connection."}
              </div>
            )}

            <div className="cy-card-elevated" style={{ marginBottom: 12, padding: "10px 12px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 6 }}>
                <strong style={{ fontSize: 12.5 }}>Workspace Execution Environment</strong>
                <span className={`cy-badge ${tradingStatus?.allow_live_trading ? "cy-badge-green" : "cy-badge-amber"}`}>
                  {tradingStatus?.allow_live_trading ? "Live Trading Opt-In Active (.env)" : "Live Locked in .env (Demo Only)"}
                </span>
              </div>
              {activeWorkspace?.trading_environment === "live" ? (
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <span style={{ fontSize: 12, color: "#FCA5A5" }}>
                    Orders route directly to your active LIVE broker subject to Risk Engine gates.
                  </span>
                  <button
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ fontSize: 12, padding: "5px 10px" }}
                    disabled={envBusy}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      setEnvBusy(true);
                      try {
                        await cyrvantaApi.updateWorkspaceEnvironment(token, activeWorkspace.id, "demo", false);
                        setLiveEnvConfirm(false);
                        await refreshProfile();
                        await loadAll();
                        notify("Workspace switched back to isolated DEMO Sandbox.");
                      } catch (e: any) {
                        notify(e?.message || "Failed to switch back to DEMO.", "err");
                      } finally {
                        setEnvBusy(false);
                      }
                    }}
                  >
                    Switch Back to DEMO Sandbox
                  </button>
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <label style={{ display: "flex", alignItems: "center", gap: 7, fontSize: 12, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={liveEnvConfirm}
                      onChange={(e) => setLiveEnvConfirm(e.target.checked)}
                    />
                    Confirm real-capital execution responsibility (requires active LIVE broker + CYRVANTA_ALLOW_LIVE_TRADING=true)
                  </label>
                  <button
                    type="button"
                    className="cy-btn cy-btn-danger"
                    style={{ fontSize: 12, padding: "6px 11px", alignSelf: "flex-start" }}
                    disabled={envBusy || !liveEnvConfirm || !tradingStatus?.allow_live_trading}
                    onClick={async () => {
                      if (!token || !activeWorkspace) return;
                      setEnvBusy(true);
                      try {
                        await cyrvantaApi.updateWorkspaceEnvironment(token, activeWorkspace.id, "live", liveEnvConfirm);
                        setLiveEnvConfirm(false);
                        await refreshProfile();
                        await loadAll();
                        notify("Workspace switched to LIVE Trading. Risk Engine gates remain enforced.");
                      } catch (e: any) {
                        notify(e?.message || "Unable to switch workspace to LIVE.", "err");
                      } finally {
                        setEnvBusy(false);
                      }
                    }}
                  >
                    {envBusy ? "Switching..." : "Switch Workspace to LIVE"}
                  </button>
                </div>
              )}
            </div>

            <p style={{ margin: "0 0 12px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
              Click <strong>Test Connection</strong> for honest reachability &amp; latency verification before activating.
            </p>

            {brokers.length === 0 ? (
              <div className="cy-card-elevated" style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>
                Running on built-in <strong>CYRVANTA Paper Broker Engine</strong> (112 global instruments).
                Connect IC Markets, Pepperstone, FP Markets, Tickmill, XM, HFM, OANDA, cTrader, or IBKR on the left.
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
                        <button
                          type="button"
                          className="cy-btn cy-btn-secondary"
                          style={{ padding: "5px 10px", fontSize: 12 }}
                          onClick={async () => {
                            if (!token || !activeWorkspace) return;
                            const res = await cyrvantaApi.importBrokerSymbols(token, activeWorkspace.id, b.id);
                            notify(
                              `Imported ${res.imported_count} tradable instruments from ${res.broker_name} (${res.source}).`,
                            );
                          }}
                        >
                          <Download size={12} /> Import All Symbols
                        </button>
                        {!b.is_active && (
                          <button
                            type="button"
                            className="cy-btn cy-btn-primary"
                            style={{ padding: "5px 10px", fontSize: 12 }}
                            onClick={async () => {
                              if (!token || !activeWorkspace) return;
                              try {
                                await cyrvantaApi.activateBroker(token, activeWorkspace.id, b.id);
                                await refreshProfile();
                                notify(`Activated ${b.account_label}.`);
                                await loadAll();
                              } catch (e: any) {
                                notify(e?.message || "Failed to activate broker.", "err");
                              }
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
                            try {
                              await cyrvantaApi.deleteBroker(token, activeWorkspace.id, b.id);
                              await refreshProfile();
                              notify(`Deleted ${b.account_label}.`);
                              await loadAll();
                            } catch (e: any) {
                              notify(e?.message || "Failed to delete broker.", "err");
                            }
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

          {/* Smart Multi-Broker Execution Router ("Broker X-Ray") */}
          {brokerXRay && (
            <div className="cy-card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
                <div>
                  <h3 style={{ margin: 0, fontSize: 15.5 }}>
                    Broker X-Ray — Smart Multi-Broker Execution Cost &amp; Slippage Audit ({brokerXRay.symbol})
                  </h3>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                    {brokerXRay.summary_insight}
                  </div>
                </div>
                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <select
                    className="cy-select"
                    value={xraySymbol}
                    style={{ width: 120, padding: "6px 8px", fontSize: 12 }}
                    onChange={async (e) => {
                      const s = e.target.value;
                      setXraySymbol(s);
                      if (token && activeWorkspace) {
                        setBrokerXRay(await cyrvantaApi.brokerXRay(token, activeWorkspace.id, s));
                      }
                    }}
                  >
                    {["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "US500", "BTCUSD"].map((s) => (
                      <option key={s} value={s}>{s}</option>
                    ))}
                  </select>
                  <span className="cy-badge cy-badge-green">SAVE ${brokerXRay.max_savings_usd_per_lot}/LOT</span>
                </div>
              </div>
              <div className="cy-table-wrap">
                <table className="cy-table cy-tabular">
                  <thead>
                    <tr>
                      <th>Broker Venue</th>
                      <th>Spread</th>
                      <th>Commission</th>
                      <th>Slippage</th>
                      <th>All-In Cost / Lot</th>
                      <th>Quality Score</th>
                      <th>Routing Tag</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(brokerXRay.venues ?? []).map((v: any) => (
                      <tr key={v.broker_type}>
                        <td>
                          <strong>{v.broker_name}</strong>
                          <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>{v.protocol}</div>
                        </td>
                        <td>{v.estimated_spread_pips}p</td>
                        <td>{v.commission_pips_equivalent}p</td>
                        <td>{v.observed_slippage_pips}p</td>
                        <td style={{ fontWeight: 700, color: "#00D5EB" }}>
                          {v.all_in_cost_pips}p (${v.all_in_cost_usd_per_lot})
                        </td>
                        <td>
                          <span className={`cy-badge ${v.execution_quality_score >= 85 ? "cy-badge-green" : "cy-badge-neutral"}`}>
                            {v.execution_quality_score}/100
                          </span>
                        </td>
                        <td>
                          {v.recommendation_tag ? (
                            <span className="cy-badge cy-badge-cyan">{v.recommendation_tag}</span>
                          ) : v.is_connected_in_workspace ? (
                            <span className="cy-badge cy-badge-green">CONNECTED</span>
                          ) : (
                            <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>{v.tier}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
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
                        <strong>Finnhub FX News Wire</strong>
                        <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                          Active source: {providerStatus.news_intelligence.provider}
                        </div>
                      </div>
                      <span className={`cy-badge ${providerStatus.news_intelligence.configured ? "cy-badge-green" : "cy-badge-amber"}`}>
                        {providerStatus.news_intelligence.configured ? "LIVE KEYED" : "DEMO FALLBACK"}
                      </span>
                    </div>
                  )}
                  {providerStatus?.economic_calendar && (
                    <div className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 12.5 }}>
                      <div>
                        <strong>Economic Calendar Feed</strong>
                        <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                          Active: {providerStatus.economic_calendar.active_provider || providerStatus.economic_calendar.provider}
                        </div>
                      </div>
                      <span className={`cy-badge ${providerStatus.economic_calendar.is_live_provider ? "cy-badge-green" : "cy-badge-amber"}`}>
                        {providerStatus.economic_calendar.is_live_provider ? "LIVE STREAM" : "DEMO FALLBACK"}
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

          {/* Server-Side API Key Guide */}
          <div className="cy-card">
            <h3 style={{ margin: "0 0 8px", fontSize: 15 }}>Server-Side API Key Policy (.env Only — Zero Browser Exposure)</h3>
            <p style={{ margin: "0 0 10px", fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
              All third-party market-data, broker, OAuth, and SMTP credentials are loaded strictly in backend <code>.env</code> and NEVER
              shipped to browser JavaScript. <strong>Frankfurter</strong> and <strong>ExchangeRate-API Open</strong> work
              immediately with zero key; configure any of the keys below in <code>.env</code> and restart the backend to
              unlock live upstream feeds:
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
                            "smc_orderblock_liquidity",
                            "news_fundamental_catalyst",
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

                <div className="cy-card-elevated" style={{ display: "grid", gap: 8, borderColor: "rgba(0,213,235,0.35)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 13 }}>Trading Style Engine (1-Click Desk Profile)</div>
                      <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                        Switch cleanly between disciplined Realistic Scalper (tight spreads, +0.8R BE, 45m time-stop)
                        and Normal Swing Trading (M15/H4 confluence, 1.8R+ targets).
                      </div>
                    </div>
                    <span className={`cy-badge ${botData?.config?.trading_style === "realistic_scalper" ? "cy-badge-cyan" : "cy-badge-green"}`}>
                      ACTIVE: {botData?.config?.trading_style === "realistic_scalper" ? "REALISTIC SCALPER" : "NORMAL TRADING"}
                    </span>
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                    <button
                      type="button"
                      className={`cy-btn ${botData?.config?.trading_style === "realistic_scalper" ? "cy-btn-primary" : "cy-btn-secondary"}`}
                      onClick={async () => {
                        if (!token || !activeWorkspace) return;
                        const res = await cyrvantaApi.applyTradingStyle(token, activeWorkspace.id, "realistic_scalper");
                        notify(res.summary || "Realistic Scalper Mode activated.");
                        await loadAll();
                      }}
                    >
                      Realistic Scalper Mode ($10–$100+ Safe)
                    </button>
                    <button
                      type="button"
                      className={`cy-btn ${botData?.config?.trading_style !== "realistic_scalper" ? "cy-btn-primary" : "cy-btn-secondary"}`}
                      onClick={async () => {
                        if (!token || !activeWorkspace) return;
                        const res = await cyrvantaApi.applyTradingStyle(token, activeWorkspace.id, "normal_trading");
                        notify(res.summary || "Normal Swing Trading Mode activated.");
                        await loadAll();
                      }}
                    >
                      Normal Trading Mode (M15/H4 Swing)
                    </button>
                  </div>
                  {pm.max_hold_minutes && (
                    <div style={{ fontSize: 11.5, color: "#38E8FF" }}>
                      Scalper Time-Stop active: stagnant trades auto-exit after <strong>{pm.max_hold_minutes} minutes</strong>.
                    </div>
                  )}
                </div>

                <div className="cy-grid-2" style={{ gap: 10 }}>
                  <label className="cy-card-elevated" style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={Boolean(botData?.config?.scalping_mode_enabled)}
                      onChange={async (e) => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                          scalping_mode_enabled: e.target.checked,
                        });
                        notify(`Fast Scalping Mode ${e.target.checked ? "ENABLED" : "DISABLED"}.`);
                        await loadAll();
                      }}
                    />
                    <span>Fast Micro-Scalp Mode ($10–$100+)</span>
                  </label>
                  <label className="cy-card-elevated" style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={Boolean(botData?.config?.strict_a_plus_only ?? true)}
                      onChange={async (e) => {
                        if (!token || !activeWorkspace) return;
                        await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                          strict_a_plus_only: e.target.checked,
                        });
                        notify(`Strict A+ Anti-Blowout Gate ${e.target.checked ? "ENABLED" : "DISABLED"}.`);
                        await loadAll();
                      }}
                    />
                    <span>Strict A+ Only (≥80% Confluence)</span>
                  </label>
                </div>

                <div className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 12.5 }}>Daily Autonomous Trade Cap</div>
                    <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                      Hard daily cap preventing over-trading on small or funded accounts.
                    </div>
                  </div>
                  <select
                    className="cy-select"
                    style={{ width: 115, padding: "6px 8px", fontSize: 12 }}
                    value={Number(botData?.config?.max_trades_per_day ?? 8)}
                    onChange={async (e) => {
                      if (!token || !activeWorkspace) return;
                      const val = Number(e.target.value) || 8;
                      await cyrvantaApi.updateBotConfig(token, activeWorkspace.id, { max_trades_per_day: val });
                      notify(`Daily autonomous cap set to ${val} trades/day.`);
                      await loadAll();
                    }}
                  >
                    {[2, 4, 6, 8, 12, 20, 30].map((n) => (
                      <option key={n} value={n}>{n} / day</option>
                    ))}
                  </select>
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
                <Play size={14} /> {cycleBusy ? "Running 8-Strategy Bot Cycle..." : "Run Bot Cycle Now"}
              </button>
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="cy-card" style={{ borderColor: "rgba(0,213,235,0.34)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 8 }}>
                <h3 style={{ margin: 0, fontSize: 15.5 }}>Account Scaling, Risk % &amp; Strict Protection</h3>
                <span className="cy-badge cy-badge-green">SERVER RISK LIMITS LOCKED</span>
              </div>
              <p style={{ margin: "0 0 10px", fontSize: 12, color: "var(--cy-text-secondary)", lineHeight: 1.45 }}>
                Configure lot precision and risk percentages synced with the server Risk Engine. Drawdown Throttle and hard stops remain enforced across Demo and Live sessions.
              </p>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 10 }}>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ fontSize: 11.5, padding: "5px 9px" }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    setCfgLotMode("cent");
                    setCfgAdaptiveMicro(true);
                    setCfgRiskPct(1.0);
                    setCfgDailyPct(2.5);
                    setCfgMaxDdPct(8.0);
                    await Promise.all([
                      cyrvantaApi.updateRiskLimits(token, activeWorkspace.id, {
                        account_lot_mode: "cent",
                        adaptive_micro_sizing: true,
                        max_per_trade_pct: 1.0,
                        max_daily_loss_pct: 2.5,
                        max_drawdown_pct: 8.0,
                      }),
                      cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                        strict_a_plus_only: true,
                        max_trades_per_day: 6,
                      }),
                    ]);
                    notify("Applied Strict Never-Blow-Account Fortress preset (1% / 2.5% Daily / 8% Max DD).");
                    await loadAll();
                  }}
                >
                  Strict Fortress Preset (1% / 8% DD)
                </button>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ fontSize: 11.5, padding: "5px 9px" }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    setCfgLotMode("nano");
                    setCfgAdaptiveMicro(true);
                    setCfgRiskPct(1.5);
                    setCfgDailyPct(3.5);
                    setCfgMaxDdPct(10.0);
                    await Promise.all([
                      cyrvantaApi.updateRiskLimits(token, activeWorkspace.id, {
                        account_lot_mode: "nano",
                        adaptive_micro_sizing: true,
                        max_per_trade_pct: 1.5,
                        max_daily_loss_pct: 3.5,
                        max_drawdown_pct: 10.0,
                      }),
                      cyrvantaApi.updateBotConfig(token, activeWorkspace.id, {
                        scalping_mode_enabled: true,
                        strict_a_plus_only: true,
                        max_trades_per_day: 12,
                        position_management: {
                          break_even_enabled: true,
                          break_even_trigger_r: 0.8,
                          trailing_stop_enabled: true,
                          trailing_distance_pips: 12.0,
                        },
                      }),
                    ]);
                    notify("Applied $10–$100 Micro-Scalp preset (Nano 1-Unit scaling + Fast BE/Trailing).");
                    await loadAll();
                  }}
                >
                  $10–$100 Micro-Scalp Preset (Nano)
                </button>
              </div>
              <div className="cy-grid-2" style={{ gap: 8, marginBottom: 8 }}>
                <div>
                  <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Account Lot Mode</label>
                  <select className="cy-select" value={cfgLotMode} onChange={(e) => setCfgLotMode(e.target.value)}>
                    <option value="standard">Standard (0.01 = 1,000u)</option>
                    <option value="mini">Mini (0.01 = 100u)</option>
                    <option value="micro">Micro (0.01 = 10u)</option>
                    <option value="cent">Cent ($10+ Scaled)</option>
                    <option value="nano">Nano (1-Unit Precision)</option>
                  </select>
                </div>
                <label className="cy-card-elevated" style={{ display: "flex", alignItems: "center", gap: 7, fontSize: 12, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={cfgAdaptiveMicro}
                    onChange={(e) => setCfgAdaptiveMicro(e.target.checked)}
                  />
                  <span>Adaptive $10+ Micro Auto-Scale</span>
                </label>
              </div>
              <div className="cy-grid-3" style={{ gap: 8, marginBottom: 10 }}>
                <div>
                  <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Risk / Trade %</label>
                  <input
                    className="cy-input cy-tabular"
                    type="number"
                    step={0.25}
                    min={0.25}
                    max={5}
                    value={cfgRiskPct}
                    onChange={(e) => setCfgRiskPct(Number(e.target.value))}
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Daily Loss %</label>
                  <input
                    className="cy-input cy-tabular"
                    type="number"
                    step={0.5}
                    min={0.5}
                    max={15}
                    value={cfgDailyPct}
                    onChange={(e) => setCfgDailyPct(Number(e.target.value))}
                  />
                </div>
                <div>
                  <label style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Max DD %</label>
                  <input
                    className="cy-input cy-tabular"
                    type="number"
                    step={1}
                    min={2}
                    max={30}
                    value={cfgMaxDdPct}
                    onChange={(e) => setCfgMaxDdPct(Number(e.target.value))}
                  />
                </div>
              </div>
              <button
                type="button"
                className="cy-btn cy-btn-primary"
                style={{ width: "100%" }}
                disabled={savingLimits}
                onClick={async () => {
                  if (!token || !activeWorkspace) return;
                  if (cfgRiskPct <= 0 || cfgRiskPct > 5 || cfgDailyPct <= 0 || cfgDailyPct > 15 || cfgMaxDdPct < 2 || cfgMaxDdPct > 30) {
                    notify("Risk bounds not applied: Per-Trade max 5%, Daily max 15%, Max DD 2%–30%.", "err");
                    return;
                  }
                  setSavingLimits(true);
                  try {
                    await cyrvantaApi.updateRiskLimits(token, activeWorkspace.id, {
                      account_lot_mode: cfgLotMode,
                      adaptive_micro_sizing: cfgAdaptiveMicro,
                      max_per_trade_pct: cfgRiskPct,
                      max_daily_loss_pct: cfgDailyPct,
                      max_drawdown_pct: cfgMaxDdPct,
                    });
                    notify("Account lot scaling & percentage caps saved to server Risk Engine.");
                    await loadAll();
                  } finally {
                    setSavingLimits(false);
                  }
                }}
              >
                {savingLimits ? "Saving..." : "Apply Lot Mode & Risk Percentages"}
              </button>
            </div>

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

            {tvWebhook && (
              <div className="cy-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                  <h3 style={{ margin: 0, fontSize: 15, display: "flex", alignItems: "center", gap: 7 }}>
                    <Webhook size={15} color="#00D5EB" /> TradingView Pine Script Webhook Receiver
                  </h3>
                  <span className="cy-badge cy-badge-green">RISK-GATED DEMO</span>
                </div>
                <p style={{ margin: "0 0 10px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
                  {tvWebhook.safety_note}
                </p>
                <div className="cy-card-elevated" style={{ fontSize: 11.5, marginBottom: 8 }}>
                  <div style={{ color: "var(--cy-text-secondary)", marginBottom: 3 }}>Webhook Endpoint URL</div>
                  <code style={{ color: "#38BDF8", wordBreak: "break-all" }}>{tvWebhook.webhook_url}</code>
                </div>
                <div className="cy-card-elevated" style={{ fontSize: 11.5 }}>
                  <div style={{ color: "var(--cy-text-secondary)", marginBottom: 3 }}>Pine Script Alert JSON Template</div>
                  <pre style={{ margin: 0, fontSize: 11, color: "#CBD5E1", whiteSpace: "pre-wrap" }}>
                    {JSON.stringify(tvWebhook.sample_pine_alert_json, null, 2)}
                  </pre>
                </div>
              </div>
            )}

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
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>RATE LIMITER BACKEND</div>
              <div style={{ fontSize: 13, fontWeight: 700, marginTop: 6, color: "#00D5EB" }}>
                {obs?.rate_limit_backend === "redis_distributed" ? "Redis Distributed" : "In-Memory Sliding"}
              </div>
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

      {/* TAB 7: PRODUCTION GO-LIVE LAUNCH READINESS GATE */}
      {!loading && tab === "readiness" && readinessGate && (
        <div className="cy-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 14 }}>
            <div>
              <h3 style={{ margin: 0, fontSize: 16 }}>Production Go-Live Readiness Gate</h3>
              <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 2 }}>
                Live programmatic verification of security secrets, PostgreSQL/Redis scaling, Google OAuth, API keys &amp; external governance gates.
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <span className={`cy-badge ${readinessGate.demo_beta_ready ? "cy-badge-green" : "cy-badge-red"}`}>
                DEMO BETA: {readinessGate.demo_beta_ready ? "READY" : "BLOCKED"}
              </span>
              <span className={`cy-badge ${readinessGate.public_commercial_launch_ready ? "cy-badge-green" : "cy-badge-amber"}`}>
                COMMERCIAL LAUNCH: {readinessGate.score_pct}% ({readinessGate.passed_checks}/{readinessGate.total_checks})
              </span>
            </div>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            {(readinessGate.checks ?? []).map((c: any) => (
              <div
                key={c.id}
                className="cy-card-elevated"
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 12,
                  flexWrap: "wrap",
                  borderColor: c.passed ? "rgba(34,197,94,0.35)" : "rgba(245,158,11,0.35)",
                }}
              >
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {c.passed ? <CheckCircle2 size={15} color="#22C55E" /> : <XCircle size={15} color="#F59E0B" />}
                    <strong style={{ fontSize: 13 }}>{c.title}</strong>
                    <span className="cy-badge cy-badge-neutral" style={{ fontSize: 10 }}>{c.category}</span>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 3 }}>{c.detail}</div>
                </div>
                <span className={`cy-badge ${c.passed ? "cy-badge-green" : "cy-badge-amber"}`}>
                  {c.passed ? "VERIFIED" : "ACTION REQUIRED"}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 8: PLANS */}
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
