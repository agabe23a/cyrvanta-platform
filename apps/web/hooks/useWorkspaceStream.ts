"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { cyrvantaApi } from "@/services/apiClient";

export interface StreamTick {
  symbol: string;
  bid: number;
  ask: number;
  mid: number;
  spread_pips: number;
  pip_size: number;
  timestamp: string;
}

export interface WorkspaceStreamSnapshot {
  connected: boolean;
  lastTickAt: string | null;
  eurusdBid: number | null;
  eurusdAsk: number | null;
  equityUsd: number | null;
  pendingProposalsCount: number | null;
  ticks: Record<string, StreamTick>;
  openPositions: any[];
}

/**
 * Connects to CYRVANTA's authenticated multi-symbol WebSocket stream (/api/v1/ws/{workspace_id})
 * with live symbol subscription, automatic exponential backoff reconnection, and clean teardown.
 */
export function useWorkspaceStream(
  token: string | null,
  workspaceId: string | null,
  symbols?: string[],
): WorkspaceStreamSnapshot {
  const symbolsKey = useMemo(
    () => (symbols && symbols.length > 0 ? symbols.map((s) => s.toUpperCase()).join(",") : ""),
    [symbols],
  );
  const [state, setState] = useState<WorkspaceStreamSnapshot>({
    connected: false,
    lastTickAt: null,
    eurusdBid: null,
    eurusdAsk: null,
    equityUsd: null,
    pendingProposalsCount: null,
    ticks: {},
    openPositions: [],
  });
  const retryRef = useRef<number>(1000);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!token || !workspaceId || typeof window === "undefined") return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (closed) return;
      try {
        const base = cyrvantaApi.workspaceWsUrl(workspaceId, token);
        const url = symbolsKey ? `${base}&symbols=${encodeURIComponent(symbolsKey)}` : base;
        const ws = new WebSocket(url);
        wsRef.current = ws;
        ws.onopen = () => {
          retryRef.current = 1500;
          if (!closed) setState((prev) => ({ ...prev, connected: true }));
        };
        ws.onmessage = (evt) => {
          try {
            const msg = JSON.parse(evt.data);
            if (msg.type === "connected" || msg.type === "telemetry_tick") {
              setState((prev) => ({
                connected: true,
                lastTickAt: msg.timestamp ?? prev.lastTickAt,
                eurusdBid: msg.eurusd?.bid ?? prev.eurusdBid,
                eurusdAsk: msg.eurusd?.ask ?? prev.eurusdAsk,
                equityUsd: typeof msg.equity_usd === "number" ? msg.equity_usd : prev.equityUsd,
                pendingProposalsCount:
                  typeof msg.pending_proposals_count === "number"
                    ? msg.pending_proposals_count
                    : prev.pendingProposalsCount,
                ticks: msg.ticks ? { ...prev.ticks, ...msg.ticks } : prev.ticks,
                openPositions: Array.isArray(msg.open_positions) ? msg.open_positions : prev.openPositions,
              }));
            }
          } catch {
            // Ignore malformed frame
          }
        };
        ws.onclose = () => {
          if (closed) return;
          setState((prev) => ({ ...prev, connected: false }));
          const wait = retryRef.current;
          retryRef.current = Math.min(15000, wait * 1.8);
          timer = setTimeout(connect, wait);
        };
        ws.onerror = () => {
          ws.close();
        };
      } catch {
        setState((prev) => ({ ...prev, connected: false }));
      }
    };

    connect();
    return () => {
      closed = true;
      if (timer) clearTimeout(timer);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [token, workspaceId, symbolsKey]);

  return state;
}
