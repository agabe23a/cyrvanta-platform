"use client";

import { useEffect, useRef, useState } from "react";
import { cyrvantaApi } from "@/services/apiClient";

export interface WorkspaceStreamSnapshot {
  connected: boolean;
  lastTickAt: string | null;
  eurusdBid: number | null;
  eurusdAsk: number | null;
  equityUsd: number | null;
  pendingProposalsCount: number | null;
}

/**
 * Connects to CYRVANTA's authenticated WebSocket stream (/api/v1/ws/{workspace_id})
 * with automatic exponential backoff reconnection and clean unmount teardown.
 */
export function useWorkspaceStream(
  token: string | null,
  workspaceId: string | null,
): WorkspaceStreamSnapshot {
  const [state, setState] = useState<WorkspaceStreamSnapshot>({
    connected: false,
    lastTickAt: null,
    eurusdBid: null,
    eurusdAsk: null,
    equityUsd: null,
    pendingProposalsCount: null,
  });
  const retryRef = useRef<number>(1000);

  useEffect(() => {
    if (!token || !workspaceId || typeof window === "undefined") return;
    let closed = false;
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (closed) return;
      try {
        ws = new WebSocket(cyrvantaApi.workspaceWsUrl(workspaceId, token));
        ws.onopen = () => {
          retryRef.current = 1500;
          if (!closed) setState((prev) => ({ ...prev, connected: true }));
        };
        ws.onmessage = (evt) => {
          try {
            const msg = JSON.parse(evt.data);
            if (msg.type === "connected" || msg.type === "telemetry_tick") {
              setState({
                connected: true,
                lastTickAt: msg.timestamp ?? null,
                eurusdBid: msg.eurusd?.bid ?? null,
                eurusdAsk: msg.eurusd?.ask ?? null,
                equityUsd: typeof msg.equity_usd === "number" ? msg.equity_usd : null,
                pendingProposalsCount:
                  typeof msg.pending_proposals_count === "number"
                    ? msg.pending_proposals_count
                    : null,
              });
            }
          } catch {
            // Ignore malformed telemetry frame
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
          ws?.close();
        };
      } catch {
        setState((prev) => ({ ...prev, connected: false }));
      }
    };

    connect();
    return () => {
      closed = true;
      if (timer) clearTimeout(timer);
      ws?.close();
    };
  }, [token, workspaceId]);

  return state;
}
