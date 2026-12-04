"use client";

import React, { useState } from "react";
import Link from "next/link";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { cyrvantaApi } from "@/services/apiClient";

export default function ForgotPasswordPage() {
  const [step, setStep] = useState<"request" | "confirm">("request");
  const [email, setEmail] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleRequest(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      const res = await cyrvantaApi.requestPasswordReset(email);
      if (res?.dev_reset_token) {
        setResetToken(res.dev_reset_token);
        setMsg("Local dev reset token issued cleanly. Enter your new password below.");
      } else {
        setMsg("If an account exists for that email, a single-use reset token has been dispatched.");
      }
      setStep("confirm");
    } catch (err: any) {
      setError(err?.message || "Unable to request password reset.");
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirm(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      await cyrvantaApi.confirmPasswordReset(resetToken, newPassword);
      setMsg("Password updated & all previous sessions revoked cleanly. You may sign in now.");
    } catch (err: any) {
      setError(err?.message || "Password reset failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 20 }}>
      <div className="cy-card cy-animate-in" style={{ maxWidth: 430, width: "100%" }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 16 }}>
          <CyrvantaLogo size={38} showWordmark showTagline />
        </div>
        <h1 style={{ margin: "0 0 6px", fontSize: 20, textAlign: "center" }}>Reset Account Password</h1>
        <p style={{ margin: "0 0 16px", fontSize: 12.5, color: "var(--cy-text-secondary)", textAlign: "center" }}>
          Single-use SHA-256 reset token with automatic revocation of all prior sessions.
        </p>

        {error && (
          <div style={{ padding: 10, borderRadius: 8, background: "rgba(239,68,68,0.16)", border: "1px solid #EF4444", color: "#FCA5A5", fontSize: 12.5, marginBottom: 12 }}>
            {error}
          </div>
        )}
        {msg && (
          <div style={{ padding: 10, borderRadius: 8, background: "rgba(34,197,94,0.14)", border: "1px solid rgba(34,197,94,0.4)", color: "#86EFAC", fontSize: 12.5, marginBottom: 12 }}>
            {msg}
          </div>
        )}

        {step === "request" ? (
          <form onSubmit={handleRequest} style={{ display: "grid", gap: 12 }}>
            <div>
              <label style={{ fontSize: 12, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                Account Email
              </label>
              <input className="cy-input" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </div>
            <button type="submit" className="cy-btn cy-btn-primary" disabled={busy}>
              {busy ? "Issuing Reset Token..." : "Send Password Reset Token"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleConfirm} style={{ display: "grid", gap: 12 }}>
            <div>
              <label style={{ fontSize: 12, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                Reset Token
              </label>
              <input className="cy-input" required value={resetToken} onChange={(e) => setResetToken(e.target.value)} />
            </div>
            <div>
              <label style={{ fontSize: 12, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                New Password (12+ chars)
              </label>
              <input
                className="cy-input"
                type="password"
                minLength={12}
                required
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            <button type="submit" className="cy-btn cy-btn-primary" disabled={busy}>
              {busy ? "Updating Password..." : "Confirm New Password"}
            </button>
          </form>
        )}

        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 16, fontSize: 12.5, color: "var(--cy-text-secondary)" }}>
          <Link href="/auth/login" style={{ color: "#00D5EB" }}>← Back to Sign In</Link>
          <Link href="/">Homepage</Link>
        </div>
      </div>
    </div>
  );
}
