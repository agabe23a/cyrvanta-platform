"use client";

import React, { useCallback, useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";
import { Scissors, Layers } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";

const CyrvantaRadarWidget = dynamic(
  () => import("@/components/radar/CyrvantaRadarWidget").then((m) => m.CyrvantaRadarWidget),
  { ssr: false, loading: () => <CyrvantaLoader label="Initializing CYRVANTA Radar scanner..." /> },
);
import { useToast } from "@/components/common/ToastProvider";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";
import { useWorkspaceStream } from "@/hooks/useWorkspaceStream";

const RADAR_STREAM_BENCHMARKS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "BTCUSD"];

export default function RadarPage() {
  const router = useRouter();
  const { token, activeWorkspace } = useAuth();
  const toast = useToast();
  const stream = useWorkspaceStream(token, activeWorkspace?.id ?? null, RADAR_STREAM_BENCHMARKS);
  const [scan, setScan] = useState<any>(null);
  const [config, setConfig] = useState<any>(null);
  const [bursts, setBursts] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const runScan = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const [res, bRes] = await Promise.all([
        cyrvantaApi.radarScan(token, activeWorkspace.id),
        cyrvantaApi.listScalpBursts(token, activeWorkspace.id).catch(() => ({ bursts: [] })),
      ]);
      setScan(res.scan);
      setConfig(res.config);
      setBursts(bRes?.bursts ?? []);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    runScan().catch(() => {});
  }, [runScan]);

  const activeBursts = bursts.filter((b) => b.status === "ACTIVE");

  return (
    <AppShell
      title="CYRVANTA RADAR"
      subtitle="Multi-strategy weighted confluence across 112 global instruments · A+-only sound alerts · Strict 4-Leg Scalp Burst"
    >
      {notice && (
        <div
          className="cy-card-elevated"
          style={{
            marginBottom: 14,
            borderColor: notice.kind === "ok" ? "rgba(34,197,94,0.5)" : "rgba(239,68,68,0.5)",
            color: notice.kind === "ok" ? "#86EFAC" : "#FCA5A5",
            fontSize: 13,
          }}
        >
          {notice.text}
        </div>
      )}

      {/* Live Multi-Asset WebSocket Quote Strip */}
      {Object.keys(stream.ticks).length > 0 && (
        <div
          className="cy-card-elevated cy-tabular"
          style={{
            marginBottom: 14,
            padding: "8px 12px",
            display: "flex",
            gap: 14,
            flexWrap: "wrap",
            alignItems: "center",
            fontSize: 11.5,
          }}
        >
          <span className="cy-badge cy-badge-green" style={{ fontSize: 10 }}>WS STREAM</span>
          {RADAR_STREAM_BENCHMARKS.map((sym) => {
            const t = stream.ticks[sym];
            if (!t) return null;
            return (
              <span key={sym}>
                <strong>{sym}</strong> {t.bid}{" "}
                <span style={{ color: "#00D5EB" }}>({t.spread_pips}p)</span>
              </span>
            );
          })}
        </div>
      )}

      {/* Active Smart 4-Leg A+ Scalp Bursts with 1-Click Immediate Cut */}
      {activeBursts.length > 0 && (
        <div className="cy-card" style={{ marginBottom: 14, borderColor: "rgba(239,68,68,0.5)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
            <h3 style={{ margin: 0, fontSize: 14.5, display: "flex", alignItems: "center", gap: 7 }}>
              <Layers size={15} color="#00D5EB" /> Active A+ 4-Leg Scalp Bursts (Immediate-Cut Guard Armed)
            </h3>
            <span className="cy-badge cy-badge-cyan">{activeBursts.length} ACTIVE</span>
          </div>
          <div style={{ display: "grid", gap: 8 }}>
            {activeBursts.map((b) => (
              <div
                key={b.burst_id}
                className="cy-card-elevated"
                style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, fontSize: 12 }}
              >
                <div>
                  <strong>
                    {b.symbol} {String(b.side).toUpperCase()}
                  </strong>{" "}
                  · {b.legs?.length || 4} micro-legs ({b.total_lots} lots total · {b.total_risk_pct}% combined risk) · Auto-Cut Guard @ -{b.immediate_cut_adverse_r}R / {b.max_hold_seconds}s
                </div>
                <button
                  type="button"
                  className="cy-btn cy-btn-danger"
                  style={{ padding: "6px 12px", fontSize: 12 }}
                  onClick={async () => {
                    if (!token || !activeWorkspace) return;
                    const res = await cyrvantaApi.cutScalpBurstNow(token, activeWorkspace.id, b.burst_id);
                    setNotice({
                      kind: "ok",
                      text: `Immediate Cut executed on ${b.symbol} burst (${res.legs_closed} leg(s) exited cleanly).`,
                    });
                    await runScan();
                  }}
                >
                  <Scissors size={13} /> Immediate Cut All Legs
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {loading && !scan ? (
        <div className="cy-card">
          <CyrvantaLoader label="Scanning global instruments across institutional strategy engines & calculating weighted confluence..." />
        </div>
      ) : (
        <CyrvantaRadarWidget
          scanData={scan}
          config={config}
          loading={loading}
          onRefresh={runScan}
          onAction={async (action) => {
            if (!token || !activeWorkspace) return;
            await cyrvantaApi.radarAction(token, activeWorkspace.id, action);
            await runScan();
          }}
          onConfigChange={async (patch) => {
            if (!token || !activeWorkspace) return;
            await cyrvantaApi.radarConfig(token, activeWorkspace.id, patch);
            await runScan();
          }}
          onAddWatchlist={async (sym) => {
            if (!token || !activeWorkspace) return;
            await cyrvantaApi.addToWatchlist(token, activeWorkspace.id, "active_focus", sym);
            const txt = `Added ${sym} to your Active Focus watchlist.`;
            setNotice({ kind: "ok", text: txt });
            toast.success(txt);
          }}
          onSelectSymbol={(sym) => router.push(`/trade?symbol=${sym}`)}
          onOneClickOrder={async (payload) => {
            if (!token || !activeWorkspace) return;
            setNotice(null);
            try {
              const res = await cyrvantaApi.radarOneClickOrder(token, activeWorkspace.id, payload);
              const approved = Boolean(res?.risk_approval?.approved);
              if (approved) {
                const txt = `Confirmed ${payload.setup_grade} ${payload.side.toUpperCase()} ${payload.symbol} filled @ ${res.execution?.fill_price} (${res.execution?.filled_lots} lots).`;
                setNotice({ kind: "ok", text: txt });
                toast.success(txt, "Radar Order Executed");
              } else {
                const txt = `Risk Engine blocked ${payload.symbol}: ${(res?.risk_approval?.rejection_reasons || []).join(" · ") || "Policy cap reached."}`;
                setNotice({ kind: "err", text: txt });
                toast.notApplied(txt, "Radar Order Rejected");
              }
            } catch (e: any) {
              const txt = e?.message || "One-click confirmed order rejected.";
              setNotice({ kind: "err", text: txt });
              toast.error(txt, "Radar Order Failed");
            }
          }}
          onScalpBurst={async (payload) => {
            if (!token || !activeWorkspace) return;
            setNotice(null);
            try {
              const res = await cyrvantaApi.executeScalpBurst(token, activeWorkspace.id, {
                ...payload,
                legs_count: 4,
                immediate_cut_adverse_r: 0.45,
                max_hold_seconds: 600,
                explicit_confirmed: true,
              });
              if ((res.legs_filled ?? 0) === 0) {
                const firstReject = res.leg_reports?.[0]?.rejections?.[0] || "Blocked by server risk limits.";
                const txt = `Scalp Burst not filled on ${payload.symbol}: ${firstReject}`;
                setNotice({ kind: "err", text: txt });
                toast.notApplied(txt, "Scalp Burst Blocked");
              } else {
                const txt = `Smart A+ Scalp Burst launched on ${payload.symbol}: ${res.legs_filled}/4 leg(s) filled (1× risk budget + Immediate-Cut Guard).`;
                setNotice({ kind: "ok", text: txt });
                toast.success(txt, "Scalp Burst Active");
              }
              await runScan();
            } catch (e: any) {
              const txt = e?.message || "Smart A+ Scalp Burst rejected.";
              setNotice({ kind: "err", text: txt });
              toast.error(txt, "Scalp Burst Error");
            }
          }}
        />
      )}
    </AppShell>
  );
}
