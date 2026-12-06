"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function ObservatoryPage() {
  const { token, activeWorkspace } = useAuth();
  const [obs, setObs] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const res = await cyrvantaApi.observatory(token, activeWorkspace.id);
      setObs(res);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const badgeFor = (st: string) =>
    st === "operational"
      ? "cy-badge-green"
      : st === "degraded" || st === "maintenance"
        ? "cy-badge-amber"
        : "cy-badge-red";

  return (
    <AppShell
      title="System Observatory"
      subtitle="Verified live infrastructure health, DB/API latency, data freshness & alerts — never unverified"
    >
      {loading && !obs ? (
        <div className="cy-card"><CyrvantaLoader label="Probing database health, broker connectivity, API P95 latency & 24/7 daemon..." /></div>
      ) : (
        <>
      <div className="cy-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span style={{ fontSize: 13, color: "var(--cy-text-secondary)" }}>OVERALL SYSTEM STATE</span>
            <span className={`cy-badge ${badgeFor(obs?.overall_status ?? "degraded")}`}>
              {obs?.overall_status ?? "checking"}
            </span>
          </div>
          <button type="button" className="cy-btn cy-btn-secondary" onClick={load}>
            <RefreshCw size={14} /> Re-Verify Telemetry
          </button>
        </div>

        <div className="cy-grid-4 cy-tabular" style={{ marginTop: 14 }}>
          <div className="cy-card-elevated">
            <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>API AVG / P95 LATENCY</div>
            <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
              {obs?.metrics?.api_latency_avg_ms ?? 0}ms / {obs?.metrics?.api_latency_p95_ms ?? 0}ms
            </div>
          </div>
          <div className="cy-card-elevated">
            <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>SERVER ERROR RATE</div>
            <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
              {obs?.metrics?.server_error_rate_pct ?? 0}%
            </div>
          </div>
          <div className="cy-card-elevated">
            <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>CPU LOAD (1M)</div>
            <div style={{ fontSize: 20, fontWeight: 800, marginTop: 4 }}>
              {obs?.resources?.cpu_load_1m ?? 0}
            </div>
          </div>
          <div className="cy-card-elevated">
            <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>RATE LIMITER / MEM</div>
            <div style={{ fontSize: 15, fontWeight: 800, marginTop: 5 }}>
              {obs?.rate_limit_backend === "redis_distributed" ? "Redis" : "Local"} ·{" "}
              {obs?.resources?.memory_used_pct != null ? `${obs.resources.memory_used_pct}%` : "N/A"}
            </div>
          </div>
        </div>
      </div>

      <div className="cy-grid-2">
        <div className="cy-card">
          <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Verified Subsystems</h3>
          <div style={{ display: "grid", gap: 8 }}>
            {Object.entries(obs?.subsystems ?? {}).map(([name, info]: [string, any]) => (
              <div key={name} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: 13 }}>
                <div>
                  <strong style={{ textTransform: "capitalize" }}>{name.replaceAll("_", " ")}</strong>
                  {info.latency_ms != null && (
                    <span style={{ color: "var(--cy-text-secondary)", marginLeft: 8 }}>{info.latency_ms}ms</span>
                  )}
                  {info.data_freshness_seconds != null && (
                    <span style={{ color: "var(--cy-text-secondary)", marginLeft: 8 }}>
                      Age {info.data_freshness_seconds}s
                    </span>
                  )}
                </div>
                <span className={`cy-badge ${badgeFor(info.status)}`}>{info.status}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="cy-card">
          <h3 style={{ margin: "0 0 12px", fontSize: 15 }}>Critical Alerts & Scheduled Jobs</h3>
          {(obs?.alerts?.length ?? 0) === 0 ? (
            <div className="cy-card-elevated" style={{ borderColor: "rgba(34,197,94,0.35)", fontSize: 13, marginBottom: 12 }}>
              Zero critical infrastructure alerts active.
            </div>
          ) : (
            <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
              {obs.alerts.map((al: any, i: number) => (
                <div key={i} className="cy-card-elevated" style={{ borderColor: "#EF4444", fontSize: 12.5, color: "#FCA5A5" }}>
                  <strong>[{al.severity.toUpperCase()}] {al.component}:</strong> {al.message}
                </div>
              ))}
            </div>
          )}
          <div style={{ display: "grid", gap: 6, fontSize: 12.5 }}>
            {Object.entries(obs?.scheduled_jobs ?? {}).map(([job, meta]: [string, any]) => (
              <div key={job} style={{ display: "flex", justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid rgba(30,58,95,0.45)" }}>
                <span>{job}</span>
                <span style={{ color: "#00D5EB" }}>{meta.status} (every {meta.interval_seconds}s)</span>
              </div>
            ))}
          </div>
        </div>
      </div>
        </>
      )}
    </AppShell>
  );
}
