"use client";

import React from "react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { useReducedMotion } from "@/hooks/useMotion";

/**
 * Reusable institutional orbital loader & shimmer skeleton blocks.
 * Strictly GPU-composited and respects prefers-reduced-motion.
 */
export function CyrvantaLoader({
  label = "Synchronizing live market telemetry...",
  compact = false,
}: {
  label?: string;
  compact?: boolean;
}) {
  const reduced = useReducedMotion();
  const outer = compact ? 54 : 84;
  const inner = compact ? 38 : 60;

  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        gap: compact ? 10 : 14,
        padding: compact ? "16px 12px" : "34px 20px",
      }}
    >
      <div style={{ position: "relative", width: outer, height: outer, display: "grid", placeItems: "center" }}>
        <div
          className={!reduced ? "cy-orbit-spin" : ""}
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: "9999px",
            border: "2px solid rgba(0, 213, 235, 0.14)",
            borderTopColor: "#00D5EB",
            borderRightColor: "rgba(30, 107, 241, 0.65)",
          }}
        />
        <div
          className={!reduced ? "cy-orbit-reverse" : ""}
          style={{
            position: "absolute",
            width: inner,
            height: inner,
            borderRadius: "9999px",
            border: "1.5px dashed rgba(0, 213, 235, 0.35)",
          }}
        />
        <div
          style={{
            width: compact ? 28 : 42,
            height: compact ? 28 : 42,
            borderRadius: "9999px",
            background: "rgba(7, 20, 38, 0.96)",
            border: "1px solid rgba(0, 213, 235, 0.35)",
            display: "grid",
            placeItems: "center",
            boxShadow: "0 0 20px rgba(0, 213, 235, 0.22)",
          }}
        >
          <CyrvantaLogo size={compact ? 18 : 26} showWordmark={false} />
        </div>
      </div>
      {label && (
        <div style={{ fontSize: compact ? 12 : 13, color: "var(--cy-text-secondary)", textAlign: "center" }}>
          {label}
        </div>
      )}
    </div>
  );
}

export function CyrvantaSkeleton({
  height = 88,
  rows = 1,
}: {
  height?: number;
  rows?: number;
}) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="cy-shimmer"
          style={{
            height,
            borderRadius: 12,
            border: "1px solid rgba(30, 58, 95, 0.55)",
          }}
        />
      ))}
    </div>
  );
}
