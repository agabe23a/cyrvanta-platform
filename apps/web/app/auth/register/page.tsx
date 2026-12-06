"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { GoogleSignInButton } from "@/components/auth/GoogleSignInButton";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function RegisterPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [workspaceName, setWorkspaceName] = useState("My CYRVANTA Demo Desk");
  const [countryCode, setCountryCode] = useState("US");
  const [age, setAge] = useState(25);
  const [acceptPolicies, setAcceptPolicies] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const reg = await cyrvantaApi.register({
        full_name: fullName,
        email,
        password,
        workspace_name: workspaceName,
        country_code: countryCode,
        age: Number(age),
        accept_required_policies: acceptPolicies,
      });
      if (reg.dev_verification_token) {
        await cyrvantaApi.verifyEmail(reg.dev_verification_token);
      }
      const login = await cyrvantaApi.login({
        email,
        password,
        device_label: "Initial Web Registration",
      });
      await setSession(login.access_token, login.refresh_token);
      router.push("/dashboard");
    } catch (err: any) {
      setError(err?.message || "Registration failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 20 }}>
      <form onSubmit={handleSubmit} className="cy-card cy-animate-in" style={{ maxWidth: 480, width: "100%" }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 16 }}>
          <CyrvantaLogo size={36} showWordmark showTagline />
        </div>
        <h1 style={{ margin: "0 0 6px", fontSize: 20, textAlign: "center" }}>Create CYRVANTA Account</h1>
        <p style={{ margin: "0 0 16px", fontSize: 12.5, color: "var(--cy-text-secondary)", textAlign: "center" }}>
          Eligibility & legal consent version tracking enforced server-side.
        </p>

        {error && (
          <div style={{ padding: 10, borderRadius: 8, background: "rgba(239,68,68,0.16)", border: "1px solid #EF4444", color: "#FCA5A5", fontSize: 12.5, marginBottom: 12 }}>
            {error}
          </div>
        )}

        <div style={{ display: "grid", gap: 11 }}>
          <div>
            <label style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>Full Name</label>
            <input className="cy-input" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
          </div>
          <div>
            <label style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>Email Address</label>
            <input className="cy-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>Password (min 10 characters)</label>
            <input className="cy-input" type="password" minLength={10} required value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <div>
            <label style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>Demo Workspace Name</label>
            <input className="cy-input" required value={workspaceName} onChange={(e) => setWorkspaceName(e.target.value)} />
          </div>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div>
              <label style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>Country (ISO)</label>
              <input className="cy-input" maxLength={2} value={countryCode} onChange={(e) => setCountryCode(e.target.value.toUpperCase())} />
            </div>
            <div>
              <label style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>Age (Min 18)</label>
              <input className="cy-input" type="number" min={1} max={120} value={age} onChange={(e) => setAge(Number(e.target.value))} />
            </div>
          </div>

          <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 12, color: "#CBD5E1", cursor: "pointer" }}>
            <input type="checkbox" checked={acceptPolicies} onChange={(e) => setAcceptPolicies(e.target.checked)} style={{ marginTop: 2 }} />
            <span>
              I accept the{" "}
              <Link href="/legal" style={{ color: "#00D5EB" }}>
                Terms of Service, Privacy Policy &amp; Risk Disclosure
              </Link>{" "}
              and understand CYRVANTA operates in DEMO mode with no profit guarantees.
            </span>
          </label>

          <button type="submit" className="cy-btn cy-btn-primary" disabled={busy}>
            {busy ? "Creating Workspace..." : "Create Demo Account"}
          </button>
          <div style={{ display: "flex", alignItems: "center", gap: 10, margin: "2px 0" }}>
            <div style={{ flex: 1, height: 1, background: "var(--cy-border-subtle)" }} />
            <span style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>OR</span>
            <div style={{ flex: 1, height: 1, background: "var(--cy-border-subtle)" }} />
          </div>
          <GoogleSignInButton mode="signup" />
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 14, fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
          <Link href="/auth/login" style={{ color: "#00D5EB" }}>Already registered? Sign In</Link>
          <Link href="/">← Homepage</Link>
        </div>
      </form>
    </div>
  );
}
