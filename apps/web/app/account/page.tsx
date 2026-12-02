"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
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
  const [brokerLabel, setBrokerLabel] = useState("Demo MT5 Bridge");
  const [brokerPass, setBrokerPass] = useState("");
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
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
  }, [token, activeWorkspace]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  return (
    <AppShell
      title="Account, IAM & Settings"
      subtitle="Multi-factor authentication, session revocation, encrypted demo brokers & subscription entitlements"
    >
      {msg && <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "#00D5EB", fontSize: 13 }}>{msg}</div>}

      <div className="cy-grid-2" style={{ marginBottom: 16 }}>
        {/* Identity & MFA */}
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Identity & Security</h3>
          <div style={{ fontSize: 13, display: "grid", gap: 6, marginBottom: 14 }}>
            <div><strong>Name:</strong> {user?.full_name}</div>
            <div><strong>Email:</strong> {user?.email} ({user?.email_verified ? "Verified" : "Unverified"})</div>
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

        {/* Encrypted Write-Only Demo Broker Connections */}
        <div className="cy-card">
          <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Demo Broker Connections (Fernet Encrypted)</h3>
          <p style={{ margin: "0 0 10px", fontSize: 12, color: "var(--cy-text-secondary)" }}>
            Credentials are encrypted at rest and never returned by APIs. Trading-only demo accounts only.
          </p>
          <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
            <input className="cy-input" value={brokerLabel} onChange={(e) => setBrokerLabel(e.target.value)} placeholder="Broker Label" />
            <input className="cy-input" type="password" value={brokerPass} onChange={(e) => setBrokerPass(e.target.value)} placeholder="Demo Trading Password (write-only)" />
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                await cyrvantaApi.addBroker(token, activeWorkspace.id, {
                  broker_type: "mt5_bridge",
                  account_label: brokerLabel,
                  server_name: "MT5-Demo-Server",
                  environment: "demo",
                  credentials: { password: brokerPass || "demo-only" },
                });
                setBrokerPass("");
                setMsg("Encrypted demo broker connection saved (credentials redacted from responses).");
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
