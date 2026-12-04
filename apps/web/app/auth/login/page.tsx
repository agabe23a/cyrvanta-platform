"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { GoogleSignInButton } from "@/components/auth/GoogleSignInButton";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function LoginPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [needsMfa, setNeedsMfa] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await cyrvantaApi.login({
        email,
        password,
        ...(mfaCode ? { mfa_code: mfaCode } : {}),
        device_label: "CYRVANTA Web Browser",
      });
      await setSession(res.access_token, res.refresh_token);
      router.push("/dashboard");
    } catch (err: any) {
      const msg = err?.message || "Sign-in failed.";
      if (msg.toLowerCase().includes("mfa")) setNeedsMfa(true);
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 20 }}>
      <form onSubmit={handleSubmit} className="cy-card cy-animate-in" style={{ maxWidth: 420, width: "100%" }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 18 }}>
          <CyrvantaLogo size={38} showWordmark showTagline />
        </div>
        <h1 style={{ margin: "0 0 6px", fontSize: 20, textAlign: "center" }}>Sign In to CYRVANTA</h1>
        <p style={{ margin: "0 0 18px", fontSize: 12.5, color: "var(--cy-text-secondary)", textAlign: "center" }}>
          Protected by brute-force lockout, server-tracked sessions & optional TOTP MFA.
        </p>

        {error && (
          <div style={{ padding: 10, borderRadius: 8, background: "rgba(239,68,68,0.16)", border: "1px solid #EF4444", color: "#FCA5A5", fontSize: 12.5, marginBottom: 12 }}>
            {error}
          </div>
        )}

        <div style={{ display: "grid", gap: 12 }}>
          <div>
            <label style={{ fontSize: 12, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>Email</label>
            <input className="cy-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label style={{ fontSize: 12, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>Password</label>
            <input className="cy-input" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          {needsMfa && (
            <div>
              <label style={{ fontSize: 12, color: "#00D5EB", display: "block", marginBottom: 4 }}>6-Digit Authenticator MFA Code</label>
              <input className="cy-input" maxLength={6} value={mfaCode} onChange={(e) => setMfaCode(e.target.value)} placeholder="123456" />
            </div>
          )}
          <button type="submit" className="cy-btn cy-btn-primary" disabled={busy}>
            {busy ? "Authenticating..." : "Sign In"}
          </button>
          <div style={{ display: "flex", alignItems: "center", gap: 10, margin: "4px 0" }}>
            <div style={{ flex: 1, height: 1, background: "var(--cy-border-subtle)" }} />
            <span style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>OR</span>
            <div style={{ flex: 1, height: 1, background: "var(--cy-border-subtle)" }} />
          </div>
          <GoogleSignInButton mode="signin" />
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 16, fontSize: 12.5, color: "var(--cy-text-secondary)", flexWrap: "wrap", gap: 8 }}>
          <Link href="/auth/register" style={{ color: "#00D5EB" }}>Create account</Link>
          <Link href="/auth/forgot-password" style={{ color: "#94A3B8" }}>Forgot password?</Link>
          <Link href="/">← Homepage</Link>
        </div>
      </form>
    </div>
  );
}
