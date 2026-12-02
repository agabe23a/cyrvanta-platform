"use client";

import React, { useEffect, useState } from "react";
import { CheckCircle2, AlertTriangle, XCircle, Loader2, ShieldCheck } from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { cyrvantaApi } from "@/services/apiClient";
import { useReducedMotion } from "@/hooks/useMotion";

type CheckState = "pending" | "ok" | "degraded" | "offline";

export function StartupSequence({ onComplete }: { onComplete: () => void }) {
  const reduced = useReducedMotion();
  const [backendStatus, setBackendStatus] = useState<CheckState>("pending");
  const [dbStatus, setDbStatus] = useState<CheckState>("pending");
  const [demoGuard, setDemoGuard] = useState<CheckState>("pending");
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [apiVersion, setApiVersion] = useState<string>("");
  const [progress, setProgress] = useState<number>(18);
  const [message, setMessage] = useState("Establishing authenticated telemetry handshake...");
  const [finished, setFinished] = useState(false);

  useEffect(() => {
    let active = true;
    async function runDiagnostics() {
      const t0 = performance.now();
      try {
        const h = await cyrvantaApi.health();
        const dt = Math.max(1, Math.round(performance.now() - t0));
        if (!active) return;
        setLatencyMs(dt);
        setApiVersion(h.version || "0.2.1");
        setBackendStatus(h.status === "ok" ? "ok" : "degraded");
        setDemoGuard(h.trading_environment === "demo" ? "ok" : "degraded");
        setProgress(62);
        setMessage("Verifying database integrity & demo risk boundaries...");

        const r = await cyrvantaApi.readiness();
        if (!active) return;
        setDbStatus(r.database === "connected" ? "ok" : "offline");
        setProgress(100);
        setMessage(
          r.status === "ready"
            ? `Core subsystems verified in ${dt} ms · DEMO Risk Guard armed.`
            : "System ready with degraded subsystem — review System Observatory.",
        );
        setFinished(true);
        setTimeout(() => {
          if (active) onComplete();
        }, reduced ? 220 : 820);
      } catch {
        if (!active) return;
        setBackendStatus("offline");
        setDbStatus("offline");
        setDemoGuard("offline");
        setProgress(100);
        setMessage(
          "Backend API unreachable at configured URL. Verify uvicorn is running on port 8000.",
        );
        setFinished(true);
      }
    }
    runDiagnostics();
    return () => {
      active = false;
    };
  }, [onComplete, reduced]);

  const iconFor = (s: CheckState) => {
    if (s === "pending") return <Loader2 size={14} color="#00D5EB" className={!reduced ? "cy-orbit-spin" : ""} />;
    if (s === "ok") return <CheckCircle2 size={14} color="#22C55E" />;
    if (s === "degraded") return <AlertTriangle size={14} color="#F59E0B" />;
    return <XCircle size={14} color="#EF4444" />;
  };

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 100,
        background:
          "radial-gradient(circle at 50% 30%, #102B4F 0%, #071426 62%, #040C18 100%)",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
        overflow: "hidden",
      }}
    >
      {/* Subtle precision grid backdrop */}
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          inset: 0,
          backgroundImage:
            "linear-gradient(rgba(0,213,235,0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(0,213,235,0.04) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
          maskImage: "radial-gradient(circle at 50% 45%, black 15%, transparent 72%)",
          pointerEvents: "none",
        }}
      />

      {/* Orbital Emblem */}
      <div style={{ position: "relative", width: 158, height: 158, display: "grid", placeItems: "center", marginBottom: 22 }}>
        {!reduced && (
          <>
            <div
              className="cy-orbit-spin"
              style={{
                position: "absolute",
                inset: 0,
                borderRadius: "9999px",
                border: "1.5px solid rgba(0, 213, 235, 0.14)",
                borderTopColor: "#00D5EB",
                borderLeftColor: "rgba(30, 107, 241, 0.55)",
              }}
            />
            <div
              className="cy-orbit-reverse"
              style={{
                position: "absolute",
                inset: 14,
                borderRadius: "9999px",
                border: "1px dashed rgba(0, 213, 235, 0.3)",
              }}
            />
            <div
              className="cy-ring-expand"
              style={{
                position: "absolute",
                inset: 24,
                borderRadius: "9999px",
                border: "1px solid rgba(0, 213, 235, 0.32)",
              }}
            />
          </>
        )}
        <div
          style={{
            width: 96,
            height: 96,
            borderRadius: "24px",
            background: "linear-gradient(160deg, rgba(16, 40, 74, 0.96), rgba(7, 20, 38, 0.98))",
            border: "1px solid rgba(0, 213, 235, 0.45)",
            boxShadow: "0 0 42px rgba(0, 213, 235, 0.25), inset 0 0 20px rgba(0, 213, 235, 0.12)",
            display: "grid",
            placeItems: "center",
            zIndex: 2,
          }}
        >
          <CyrvantaLogo size={50} showWordmark={false} />
        </div>
      </div>

      <div style={{ textAlign: "center", marginBottom: 22, position: "relative", zIndex: 2 }}>
        <div
          style={{
            fontFamily: "var(--cy-font-display)",
            fontWeight: 800,
            fontSize: 22,
            letterSpacing: "0.2em",
            color: "#F8FAFC",
          }}
        >
          CYRVANTA
        </div>
        <div style={{ fontSize: 10.5, letterSpacing: "0.24em", color: "#38E8FF", marginTop: 4 }}>
          INTELLIGENCE · PRECISION · CONTROL
        </div>
      </div>

      <div
        className="cy-card"
        style={{
          width: "100%",
          maxWidth: 430,
          position: "relative",
          zIndex: 2,
          borderColor: "rgba(0, 213, 235, 0.28)",
        }}
      >
        {/* Smooth Progress Rail */}
        <div
          style={{
            height: 4,
            borderRadius: 999,
            background: "rgba(30, 58, 95, 0.65)",
            overflow: "hidden",
            marginBottom: 14,
          }}
        >
          <div
            style={{
              height: "100%",
              width: `${progress}%`,
              background:
                backendStatus === "offline"
                  ? "#EF4444"
                  : "linear-gradient(90deg, #00D5EB 0%, #1E6BF1 100%)",
              transition: "width 360ms cubic-bezier(0.22, 1, 0.36, 1)",
            }}
          />
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 9, fontSize: 12.5 }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ color: "var(--cy-text-secondary)" }}>
              Backend API Telemetry {apiVersion ? `(v${apiVersion})` : ""}
            </span>
            <span className="cy-tabular" style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
              {latencyMs !== null && <span style={{ color: "#94A3B8", fontSize: 11 }}>{latencyMs}ms</span>}
              {iconFor(backendStatus)} {backendStatus.toUpperCase()}
            </span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ color: "var(--cy-text-secondary)" }}>Database & Audit Ledger</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
              {iconFor(dbStatus)} {dbStatus.toUpperCase()}
            </span>
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ color: "var(--cy-text-secondary)" }}>Non-Bypassable Demo Risk Guard</span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontWeight: 600 }}>
              {iconFor(demoGuard)} {demoGuard.toUpperCase()}
            </span>
          </div>
        </div>

        <div
          style={{
            marginTop: 14,
            paddingTop: 11,
            borderTop: "1px solid var(--cy-border-subtle)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            fontSize: 11.5,
            color: "var(--cy-text-secondary)",
          }}
        >
          <span>{message}</span>
          <ShieldCheck size={14} color="#00D5EB" style={{ flexShrink: 0 }} />
        </div>

        {finished && backendStatus === "offline" && (
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ width: "100%", marginTop: 12 }}
            onClick={onComplete}
          >
            Continue to Interface
          </button>
        )}
      </div>
    </div>
  );
}
