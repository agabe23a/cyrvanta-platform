"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { AlertTriangle, RotateCcw, Home } from "lucide-react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("CYRVANTA UI boundary caught runtime error:", error);
  }, [error]);

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 24 }}>
      <div className="cy-card" style={{ maxWidth: 480, width: "100%", textAlign: "center" }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 12 }}>
          <AlertTriangle size={34} color="#F59E0B" />
        </div>
        <h1 style={{ margin: "0 0 8px", fontSize: 20 }}>Workspace View Interrupted</h1>
        <p style={{ margin: "0 0 18px", fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.55 }}>
          An unexpected client rendering error occurred. Your server-side positions, risk guardrails, and
          Emergency Stop state remain completely intact and unaffected.
        </p>
        <div style={{ display: "flex", gap: 10, justifyContent: "center", flexWrap: "wrap" }}>
          <button type="button" className="cy-btn cy-btn-primary" onClick={reset}>
            <RotateCcw size={14} /> Reload Workspace View
          </button>
          <Link href="/dashboard" className="cy-btn cy-btn-secondary">
            <Home size={14} /> Return to Dashboard
          </Link>
        </div>
      </div>
    </div>
  );
}
