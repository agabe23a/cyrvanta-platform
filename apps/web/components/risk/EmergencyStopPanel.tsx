"use client";

import React, { useState } from "react";
import { ShieldAlert, RotateCcw } from "lucide-react";

export function EmergencyStopPanel({
  active,
  reason,
  onEngage,
  onReset,
}: {
  active: boolean;
  reason?: string | null;
  onEngage: (reason: string, flatten: boolean) => Promise<void>;
  onReset: (reenableNewTrades: boolean, ack: string) => Promise<void>;
}) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [haltReason, setHaltReason] = useState("Operator precautionary emergency halt");
  const [busy, setBusy] = useState(false);

  return (
    <div
      className="cy-card"
      style={{
        background: active
          ? "linear-gradient(135deg, rgba(153,27,27,0.45) 0%, rgba(69,10,10,0.9) 100%)"
          : "linear-gradient(135deg, rgba(220,38,38,0.22) 0%, rgba(127,29,29,0.55) 100%)",
        borderColor: "rgba(239, 68, 68, 0.65)",
        boxShadow: "var(--cy-glow-danger)",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <ShieldAlert size={28} color="#FCA5A5" />
        <div style={{ flex: 1 }}>
          <div style={{ fontWeight: 800, fontSize: 15, color: "#FFFFFF" }}>
            {active ? "TRADING HALTED — EMERGENCY STOP ACTIVE" : "Emergency Stop"}
          </div>
          <div style={{ fontSize: 12, color: "#FECACA" }}>
            {active ? reason || "All new executions are blocked server-side." : "Stop all trading activities immediately"}
          </div>
        </div>
      </div>

      {!active ? (
        <button
          type="button"
          className="cy-btn cy-btn-danger"
          style={{ width: "100%", marginTop: 12 }}
          onClick={() => setConfirmOpen(true)}
        >
          Engage Emergency Stop
        </button>
      ) : (
        <button
          type="button"
          className="cy-btn cy-btn-secondary"
          style={{ width: "100%", marginTop: 12 }}
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await onReset(true, "Operator verified safety and reset halt");
            } finally {
              setBusy(false);
            }
          }}
        >
          <RotateCcw size={14} /> {busy ? "Resetting..." : "Controlled Reset & Re-Enable"}
        </button>
      )}

      {confirmOpen && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 80,
            background: "rgba(3, 10, 22, 0.82)",
            display: "grid",
            placeItems: "center",
            padding: 16,
          }}
          onClick={() => setConfirmOpen(false)}
        >
          <div
            className="cy-card"
            style={{ maxWidth: 440, width: "100%", borderColor: "#EF4444" }}
            onClick={(e) => e.stopPropagation()}
          >
            <h3 style={{ margin: "0 0 8px", color: "#FCA5A5" }}>Confirm Emergency Stop</h3>
            <p style={{ margin: "0 0 12px", fontSize: 13, color: "var(--cy-text-secondary)" }}>
              Server-side kill-switch will immediately block all strategies and manual orders and log an audit event.
            </p>
            <input
              className="cy-input"
              value={haltReason}
              onChange={(e) => setHaltReason(e.target.value)}
              placeholder="Audit reason for halt"
              style={{ marginBottom: 14 }}
            />
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              <button
                type="button"
                className="cy-btn cy-btn-danger"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await onEngage(haltReason, true);
                    setConfirmOpen(false);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Halt Trading + Flatten All Open Demo Positions
              </button>
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await onEngage(haltReason, false);
                    setConfirmOpen(false);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Halt New Trades Only (Keep Open Positions)
              </button>
              <button
                type="button"
                className="cy-btn"
                style={{ color: "var(--cy-text-secondary)" }}
                onClick={() => setConfirmOpen(false)}
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
