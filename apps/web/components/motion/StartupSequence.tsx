"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, XCircle, Loader2 } from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { cyrvantaApi } from "@/services/apiClient";
import { useReducedMotion } from "@/hooks/useMotion";

type CheckState = "pending" | "ok" | "degraded" | "offline";

export function StartupSequence({ onComplete }: { onComplete: () => void }) {
  const reduced = useReducedMotion();
  const [backendStatus, setBackendStatus] = useState<CheckState>("pending");
  const [dbStatus, setDbStatus] = useState<CheckState>("pending");
  const [demoGuard, setDemoGuard] = useState<CheckState>("pending");
  const [message, setMessage] = useState("Verifying live backend services...");
  const [finished, setFinished] = useState(false);

  useEffect(() => {
    let active = true;
    async function runDiagnostics() {
      try {
        const h = await cyrvantaApi.health();
        if (!active) return;
        setBackendStatus(h.status === "ok" ? "ok" : "degraded");
        setDemoGuard(h.trading_environment === "demo" ? "ok" : "degraded");

        const r = await cyrvantaApi.readiness();
        if (!active) return;
        setDbStatus(r.database === "connected" ? "ok" : "offline");
        setMessage(
          r.status === "ready"
            ? "All verified core subsystems operational (DEMO environment)."
            : "System ready with degraded subsystem — check System Observatory.",
        );
        setFinished(true);
        setTimeout(() => {
          if (active) onComplete();
        }, reduced ? 250 : 900);
      } catch {
        if (!active) return;
        setBackendStatus("offline");
        setDbStatus("offline");
        setDemoGuard("offline");
        setMessage("Backend API unreachable at configured URL. Verify uvicorn is running on port 8000.");
        setFinished(true);
      }
    }
    runDiagnostics();
    return () => {
      active = false;
    };
  }, [onComplete, reduced]);

  const iconFor = (s: CheckState) => {
    if (s === "pending") return <Loader2 size={15} color="#00D5EB" />;
    if (s === "ok") return <CheckCircle2 size={15} color="#22C55E" />;
    if (s === "degraded") return <AlertTriangle size={15} color="#F59E0B" />;
    return <XCircle size={15} color="#EF4444" />;
  };

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 100,
        background: "radial-gradient(circle at 50% 35%, #0F2747 0%, #071426 70%)",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
      }}
    >
      <div style={{ position: "relative", marginBottom: 28, display: "grid", placeItems: "center" }}>
        {!reduced && (
          <>
            <div
              className="cy-ring-expand"
              style={{
                position: "absolute",
                width: 110,
                height: 110,
                borderRadius: "9999px",
                border: "1px solid rgba(0, 213, 235, 0.35)",
              }}
            />
            <div
              className="cy-ring-expand"
              style={{
                position: "absolute",
                width: 150,
                height: 150,
                borderRadius: "9999px",
                border: "1px solid rgba(30, 107, 241, 0.25)",
                animationDelay: "0.6s",
              }}
            />
          </>
        )}
        <div
          style={{
            padding: 18,
            borderRadius: "20px",
            background: "rgba(13, 30, 54, 0.9)",
            border: "1px solid rgba(0, 213, 235, 0.4)",
            boxShadow: "0 0 40px rgba(0, 213, 235, 0.22)",
          }}
        >
          <CyrvantaLogo size={46} showWordmark showTagline />
        </div>
      </div>

      <div className="cy-card" style={{ width: "100%", maxWidth: 420 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 10, fontSize: 13 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ color: "var(--cy-text-secondary)" }}>Backend API Telemetry</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              {iconFor(backendStatus)} {backendStatus.toUpperCase()}
            </span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ color: "var(--cy-text-secondary)" }}>Database Connectivity</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              {iconFor(dbStatus)} {dbStatus.toUpperCase()}
            </span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ color: "var(--cy-text-secondary)" }}>Demo-Only Safety Guard</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              {iconFor(demoGuard)} {demoGuard.toUpperCase()}
            </span>
          </div>
        </div>
        <p style={{ margin: "14px 0 0", fontSize: 12, color: "var(--cy-text-secondary)" }}>{message}</p>
        {finished && backendStatus === "offline" && (
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ width: "100%", marginTop: 14 }}
            onClick={onComplete}
          >
            Continue to Interface
          </button>
        )}
      </div>
    </div>
  );
}
