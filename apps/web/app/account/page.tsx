"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function AccountPage() {
  const { token, user, activeWorkspace, refreshProfile } = useAuth();
  const [sessions, setSessions] = useState<any[]>([]);
  const [sub, setSub] = useState<any>(null);
  const [plans, setPlans] = useState<any[]>([]);
  const [brokers, setBrokers] = useState<any[]>([]);
  const [mfaSecret, setMfaSecret] = useState<any>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [brokerType, setBrokerType] = useState("ic_markets_demo");
  const [brokerLabel, setBrokerLabel] = useState("IC Markets Raw Demo");
  const [brokerPass, setBrokerPass] = useState("");
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    try {
      const [sess, sInfo, pList, bList] = await Promise.all([
        cyrvantaApi.listSessions(token),
        cyrvantaApi.getSubscription(token, activeWorkspace.id),
        cyrvantaApi.subscriptionPlans(),
        cyrvantaApi.listBrokers(token, activeWorkspace.id),
      ]);
      setSessions(sess);
      setSub(sInfo);
      setPlans(pList.plans ?? []);
      setBrokers(bList);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  return (
    <AppShell
      title="Account, IAM & Settings"
      subtitle="Multi-factor authentication, session revocation, encrypted demo brokers & subscription entitlements"
    >
      <div
        className="cy-card-elevated"
        style={{
          marginBottom: 14,
          borderColor: "rgba(0,213,235,0.38)",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 10,
          fontSize: 12.5,
        }}
      >
        <span>
          Configure Cloud MT5, Windows MT5 Bridge, OANDA, Automation Bot, Webhook Secrets, and 1-Click Broker Imports inside the full Settings Hub.
        </span>
        <Link href="/settings" className="cy-btn cy-btn-primary" style={{ padding: "6px 12px", fontSize: 12 }}>
          Open Settings Hub
        </Link>
      </div>
      {msg && <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "#00D5EB", fontSize: 13 }}>{msg}</div>}
      {loading && (
        <div className="cy-card" style={{ marginBottom: 16 }}>
          <CyrvantaLoader label="Loading IAM profile, active sessions, encrypted demo brokers & plans..." />
        </div>
      )}

      <div className="cy-grid-2" style={{ marginBottom: 16 }}>
        {/* Identity & MFA */}
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Identity & Security</h3>
          <div style={{ fontSize: 13, display: "grid", gap: 6, marginBottom: 14 }}>
            <div><strong>Name:</strong> {user?.full_name}</div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span><strong>Email:</strong> {user?.email} ({user?.email_verified ? "Verified" : "Unverified"})</span>
              {!user?.email_verified && token && (
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "3px 8px", fontSize: 11 }}
                  onClick={async () => {
                    const res = await cyrvantaApi.resendVerification(token);
                    setMsg(
                      res.dev_verification_token
                        ? `Verification token issued (dev): ${res.dev_verification_token}`
                        : "Verification email dispatched.",
                    );
                  }}
                >
                  Resend Verification
                </button>
              )}
            </div>
            <div><strong>Role:</strong> <span className="cy-badge cy-badge-cyan">{user?.role}</span></div>
            <div><strong>MFA Status:</strong> <span className={`cy-badge ${user?.mfa_enabled ? "cy-badge-green" : "cy-badge-amber"}`}>{user?.mfa_enabled ? "ENABLED" : "NOT ENABLED"}</span></div>
          </div>

          {!user?.mfa_enabled ? (
            <div style={{ display: "grid", gap: 8 }}>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                onClick={async () => {
                  if (!token) return;
                  const res = await cyrvantaApi.mfaSetup(token);
                  setMfaSecret(res);
                }}
              >
                Setup TOTP Authenticator MFA
              </button>
              {mfaSecret && (
                <div className="cy-card-elevated" style={{ fontSize: 12 }}>
                  <div>Manual Secret: <code>{mfaSecret.manual_secret}</code></div>
                  <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                    <input className="cy-input" placeholder="6-digit code" value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} />
                    <button
                      type="button"
                      className="cy-btn cy-btn-primary"
                      onClick={async () => {
                        if (!token) return;
                        await cyrvantaApi.mfaEnable(token, mfaCode);
                        setMsg("TOTP MFA enabled on your account.");
                        setMfaSecret(null);
                        await refreshProfile();
                      }}
                    >
                      Verify & Enable
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div style={{ fontSize: 12.5, color: "#4ade80" }}>TOTP Multi-Factor Authentication is protecting this account.</div>
          )}
        </div>

        {/* Encrypted Broker Connections Quick Summary */}
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Broker Connections (Fernet Encrypted)</h3>
          <p style={{ margin: "0 0 10px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
            Credentials are encrypted at rest and never returned by APIs. Full Demo &amp; Live activation controls live in{" "}
            <Link href="/settings?tab=brokers" style={{ color: "#00D5EB" }}>Settings → Brokers</Link>.
          </p>
          <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
            <select className="cy-select" value={brokerType} onChange={(e) => setBrokerType(e.target.value)}>
              <option value="ic_markets_demo">IC Markets Demo (MT5 / Raw ECN)</option>
              <option value="pepperstone_demo">Pepperstone Demo (MT5 Razor)</option>
              <option value="fp_markets_demo">FP Markets Demo (MT5 Raw)</option>
              <option value="tickmill_demo">Tickmill Demo (MT5 Pro)</option>
              <option value="xm_mt5_demo">XM Global MT5 Demo</option>
              <option value="hfm_mt5_demo">HFM (HotForex) MT5 Demo</option>
              <option value="cloud_mt5_demo">Cloud MT5 Gateway (Zero-Install)</option>
              <option value="mt5_bridge">Generic Windows MT5 Bridge</option>
            </select>
            <input className="cy-input" value={brokerLabel} onChange={(e) => setBrokerLabel(e.target.value)} placeholder="Broker Label" />
            <input className="cy-input" type="password" value={brokerPass} onChange={(e) => setBrokerPass(e.target.value)} placeholder="Broker Trading Password / API Token (write-only)" />
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                if (!brokerPass.trim()) {
                  setMsg("Enter a valid broker password or API token before saving.");
                  return;
                }
                await cyrvantaApi.addBroker(token, activeWorkspace.id, {
                  broker_type: brokerType,
                  account_label: brokerLabel,
                  server_name: "MT5-Demo-Server",
                  environment: "demo",
                  credentials: { password: brokerPass },
                });
                setBrokerPass("");
                setMsg("Encrypted broker connection saved (credentials redacted from responses).");
                await load();
              }}
            >
              Add Encrypted Demo Broker
            </button>
          </div>
          {brokers.map((b) => (
            <div key={b.id} className="cy-card-elevated" style={{ fontSize: 12.5, marginBottom: 6, display: "flex", justifyContent: "space-between" }}>
              <span><strong>{b.account_label}</strong> ({b.broker_type})</span>
              <span className="cy-badge cy-badge-cyan">{b.environment}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Subscriptions & Active Sessions */}
      <div className="cy-grid-2">
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>
            Subscription Tier ({sub?.entitlements?.display_name ?? "Explorer"} · {sub?.status ?? "trialing"})
          </h3>
          <div style={{ display: "grid", gap: 8 }}>
            {plans.map((p) => (
              <div key={p.tier_id} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <div>
                  <strong>{p.display_name}</strong>
                  <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                    Up to {p.max_forex_pairs} FX pairs · {p.max_active_strategies} strategies · Demo mode
                  </div>
                </div>
                <button
                  type="button"
                  className={`cy-btn ${sub?.entitlements?.tier_id === p.tier_id ? "cy-btn-primary" : "cy-btn-secondary"}`}
                  style={{ padding: "5px 11px", fontSize: 12 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    await cyrvantaApi.changeSubscription(token, activeWorkspace.id, p.tier_id);
                    setMsg(`Workspace tier updated to ${p.display_name} (Demo No-Op billing).`);
                    await load();
                  }}
                >
                  {sub?.entitlements?.tier_id === p.tier_id ? "Active" : "Switch"}
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Active Sessions & Device Revocation</h3>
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
                      setMsg(`Session ${s.id.slice(0, 8)} revoked.`);
                      await load();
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
    </AppShell>
  );
}
