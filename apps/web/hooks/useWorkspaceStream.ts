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
  const retryRef = useRef<number>(1500);
  const preOpenFailuresRef = useRef<number>(0);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!token || !workspaceId || typeof window === "undefined") return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    preOpenFailuresRef.current = 0;

    const connect = () => {
      if (closed) return;
      let openedThisAttempt = false;
      try {
        const base = cyrvantaApi.workspaceWsUrl(workspaceId, token);
        const url = symbolsKey ? `${base}&symbols=${encodeURIComponent(symbolsKey)}` : base;
        const ws = new WebSocket(url);
        wsRef.current = ws;
        ws.onopen = () => {
          openedThisAttempt = true;
          preOpenFailuresRef.current = 0;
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
        ws.onclose = (evt) => {
          if (closed) return;
          setState((prev) => ({ ...prev, connected: false }));
          if (!openedThisAttempt) {
            preOpenFailuresRef.current += 1;
          }
          // Stop reconnect storm if server explicitly rejects token/workspace auth (4401/4403 or repeated pre-open rejects)
          if (evt.code === 4401 || evt.code === 4403 || preOpenFailuresRef.current >= 4) {
            return;
          }
          const wait = retryRef.current;
          retryRef.current = Math.min(30000, wait * 2);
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
      const sock = wsRef.current;
      wsRef.current = null;
      if (sock) {
        sock.onmessage = null;
        sock.onclose = null;
        sock.onerror = null;
        if (sock.readyState === WebSocket.CONNECTING) {
          sock.onopen = () => sock.close();
        } else if (sock.readyState === WebSocket.OPEN) {
          sock.close();
        }
      }
    };
  }, [token, workspaceId, symbolsKey]);

  return state;
}
