"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useUrlParam } from "@/hooks/useUrlParam";

export default function CalendarPage() {
  const { token, activeWorkspace } = useAuth();
  const [horizon, setHorizon] = useUrlParam<string>("horizon", "weekly");
  const [tz, setTz] = useUrlParam<string>("tz", "UTC");
  const [currency, setCurrency] = useState("");
  const [impact, setImpact] = useState("");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [preMin, setPreMin] = useState(15);
  const [postMin, setPostMin] = useState(15);
  const [blackoutOn, setBlackoutOn] = useState(true);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const res = await cyrvantaApi.calendar(token, activeWorkspace.id, {
        horizon,
        timezone_name: tz,
        currency: currency || undefined,
        impact: impact || undefined,
      });
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace, horizon, tz, currency, impact]);

  useEffect(() => {
    load().catch(() => {});
  }, [load]);

  const impactBadge = (imp: string) =>
    imp === "high" ? "cy-badge-red" : imp === "medium" ? "cy-badge-amber" : "cy-badge-neutral";

  return (
    <AppShell
      title="CYRVANTA Economic Intelligence Centre"
      subtitle="DST-aware macroeconomic calendar, exposed instruments & configurable Risk Engine blackout windows"
    >
      {/* Filters & Blackout Settings */}
      <div className="cy-card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
          <div style={{ display: "flex", gap: 6 }}>
            {["daily", "weekly", "monthly"].map((h) => (
              <button
                key={h}
                type="button"
                className={`cy-btn ${horizon === h ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "6px 12px", fontSize: 12.5, textTransform: "capitalize" }}
                onClick={() => setHorizon(h)}
              >
                {h}
              </button>
            ))}
          </div>
          <span className={`cy-badge ${data?.is_live_provider ? "cy-badge-green" : "cy-badge-amber"}`}>
            Source: {data?.active_provider ?? data?.provider ?? "demo_reference"}
          </span>
        </div>

        {data && !data.is_live_provider && (
          <div
            className="cy-card-elevated"
            style={{
              marginBottom: 12,
              borderColor: "rgba(239,68,68,0.45)",
              color: "#FCA5A5",
              fontSize: 12,
            }}
          >
            <strong>Synthetic Demo Reference Calendar Active:</strong> Live upstream macro feeds are currently restricted or offline. Event timestamps shown below are synthetic and NOT synchronized to live FOMC/NFP/CPI blackout windows.
          </div>
        )}

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
          <select className="cy-select" value={tz} onChange={(e) => setTz(e.target.value)}>
            <option value="UTC">UTC</option>
            <option value="America/New_York">America/New_York (EST/EDT)</option>
            <option value="Europe/London">Europe/London (GMT/BST)</option>
            <option value="Europe/Berlin">Europe/Berlin (CET/CEST)</option>
            <option value="Asia/Tokyo">Asia/Tokyo (JST)</option>
            <option value="Africa/Nairobi">Africa/Nairobi (EAT)</option>
          </select>
          <select className="cy-select" value={currency} onChange={(e) => setCurrency(e.target.value)}>
            <option value="">All Currencies</option>
            {["USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF"].map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
          <select className="cy-select" value={impact} onChange={(e) => setImpact(e.target.value)}>
            <option value="">All Impacts</option>
            <option value="high">High (Red)</option>
            <option value="medium">Medium (Amber)</option>
            <option value="low">Low (Neutral)</option>
          </select>
        </div>

        <div
          className="cy-card-elevated"
          style={{ marginTop: 14, display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 10, fontSize: 12.5 }}
        >
          <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <input type="checkbox" checked={blackoutOn} onChange={(e) => setBlackoutOn(e.target.checked)} />
            <strong>High-Impact Trading Blackout Restriction</strong>
          </label>
          <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <span>Pre (min):</span>
            <input className="cy-input" type="number" min={0} max={120} style={{ width: 64, padding: 6 }} value={preMin} onChange={(e) => setPreMin(Number(e.target.value))} />
            <span>Post (min):</span>
            <input className="cy-input" type="number" min={0} max={120} style={{ width: 64, padding: 6 }} value={postMin} onChange={(e) => setPostMin(Number(e.target.value))} />
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              style={{ padding: "6px 12px", fontSize: 12 }}
              onClick={async () => {
                if (!token || !activeWorkspace) return;
                await cyrvantaApi.updateBlackout(token, activeWorkspace.id, blackoutOn, preMin, postMin);
                setSavedMsg(`Blackout window updated: ${blackoutOn ? `Enabled (-${preMin}m / +${postMin}m)` : "Disabled"}.`);
                await load();
              }}
            >
              Save Blackout
            </button>
          </div>
        </div>
        {savedMsg && <div style={{ marginTop: 8, fontSize: 12, color: "#00D5EB" }}>{savedMsg}</div>}
      </div>

      {/* Events Table */}
      <div className="cy-card">
        {loading && !data ? (
          <CyrvantaLoader label={`Fetching ${horizon} economic releases in ${tz} & checking blackout windows...`} />
        ) : (
        <div className="cy-table-wrap">
          <table className="cy-table cy-tabular">
            <thead>
              <tr>
                <th>Time ({tz})</th>
                <th>CCY</th>
                <th>Event & Source</th>
                <th>Impact</th>
                <th>Actual</th>
                <th>Consensus</th>
                <th>Previous (Rev)</th>
                <th>Exposed Pairs</th>
              </tr>
            </thead>
            <tbody>
              {(data?.events ?? []).map((ev: any) => (
                <tr key={ev.event_id}>
                  <td style={{ whiteSpace: "nowrap" }}>{ev.local_time_iso?.slice(0, 16).replace("T", " ")}</td>
                  <td style={{ fontWeight: 700 }}>{ev.currency}</td>
                  <td>
                    <div style={{ fontWeight: 600 }}>{ev.title}</div>
                    <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>
                      {ev.country} · {ev.source} · {ev.release_status}
                    </div>
                  </td>
                  <td><span className={`cy-badge ${impactBadge(ev.impact)}`}>{ev.impact}</span></td>
                  <td style={{ fontWeight: 700, color: "#00D5EB" }}>{ev.actual ?? "—"}</td>
                  <td>{ev.consensus ?? "—"}</td>
                  <td>
                    {ev.previous ?? "—"}
                    {ev.revised_previous ? ` (${ev.revised_previous})` : ""}
                  </td>
                  <td style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                    {(ev.exposed_instruments ?? []).slice(0, 4).join(", ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        )}
      </div>
    </AppShell>
  );
}
