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
  const [notice, setNotice] = useState<string | null>(null);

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
      subtitle="Circular holographic multi-pair scanner across 43 Forex pairs & M15–D1 timeframes"
    >
      {notice && (
        <div className="cy-card-elevated" style={{ marginBottom: 14, borderColor: "rgba(0,213,235,0.45)", fontSize: 13 }}>
          {notice}
        </div>
      )}
      {loading && !scan ? (
        <div className="cy-card">
          <CyrvantaLoader label="Scanning Forex universe across all 6 causal strategies & validating spread freshness..." />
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
          setNotice(`Added ${sym} to your active_focus watchlist.`);
        }}
        onSelectSymbol={(sym) => router.push(`/trade?symbol=${sym}`)}
      />
      )}
    </AppShell>
  );
}
