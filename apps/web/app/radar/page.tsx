"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/layout/AppShell";
import { CyrvantaRadarWidget } from "@/components/radar/CyrvantaRadarWidget";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

export default function RadarPage() {
  const router = useRouter();
  const { token, activeWorkspace } = useAuth();
  const [scan, setScan] = useState<any>(null);
  const [config, setConfig] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const runScan = useCallback(async () => {
    if (!token || !activeWorkspace) return;
    setLoading(true);
    try {
      const res = await cyrvantaApi.radarScan(token, activeWorkspace.id);
      setScan(res.scan);
      setConfig(res.config);
    } finally {
      setLoading(false);
    }
  }, [token, activeWorkspace]);

  useEffect(() => {
    runScan().catch(() => {});
  }, [runScan]);

  return (
    <AppShell
      title="CYRVANTA RADAR"
      subtitle="Multi-strategy weighted confluence scanner across 112 global instruments with one-click confirmed execution"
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
      {loading && !scan ? (
        <div className="cy-card">
          <CyrvantaLoader label="Scanning global instruments across 6 institutional strategy engines & calculating weighted confluence..." />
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
            setNotice({ kind: "ok", text: `Added ${sym} to your Active Focus watchlist.` });
          }}
          onSelectSymbol={(sym) => router.push(`/trade?symbol=${sym}`)}
          onOneClickOrder={async (payload) => {
            if (!token || !activeWorkspace) return;
            setNotice(null);
            try {
              const res = await cyrvantaApi.radarOneClickOrder(token, activeWorkspace.id, payload);
              const approved = Boolean(res?.risk_approval?.approved);
              if (approved) {
                setNotice({
                  kind: "ok",
                  text: `Confirmed ${payload.setup_grade} ${payload.side.toUpperCase()} ${payload.symbol} filled @ ${res.execution?.fill_price} (${res.execution?.filled_lots} lots · SL ${payload.stop_loss} / TP ${payload.take_profit} · Hash ${String(res.passport_entry_hash || "").slice(0, 12)}).`,
                });
              } else {
                setNotice({
                  kind: "err",
                  text: `Risk Engine blocked ${payload.symbol}: ${(res?.risk_approval?.rejection_reasons || []).join(" · ") || "Policy cap reached."}`,
                });
              }
            } catch (e: any) {
              setNotice({ kind: "err", text: e?.message || "One-click confirmed order rejected." });
            }
          }}
        />
      )}
    </AppShell>
  );
}
