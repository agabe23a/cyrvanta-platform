"use client";

import React from "react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { useReducedMotion } from "@/hooks/useMotion";

/**
 * Reusable institutional orbital loader & Liquid-Glass shimmer skeleton blocks.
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
      aria-busy="true"
      style={{
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        gap: compact ? 10 : 14,
        padding: compact ? "16px 12px" : "28px 20px",
      }}
    >
      <div style={{ position: "relative", width: outer, height: outer, display: "grid", placeItems: "center" }}>
        <div
          className={!reduced ? "cy-orbit-spin" : ""}
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: "9999px",
            border: "2px solid rgba(0, 213, 235, 0.16)",
            borderTopColor: "#00D5EB",
            borderRightColor: "rgba(30, 107, 241, 0.7)",
          }}
        />
        <div
          className={!reduced ? "cy-orbit-reverse" : ""}
          style={{
            position: "absolute",
            width: inner,
            height: inner,
            borderRadius: "9999px",
            border: "1.5px dashed rgba(0, 213, 235, 0.42)",
          }}
        />
        <div
          className="cy-glass-pill"
          style={{
            width: compact ? 28 : 42,
            height: compact ? 28 : 42,
            borderRadius: "9999px",
            display: "grid",
            placeItems: "center",
            boxShadow: "0 0 22px rgba(0, 213, 235, 0.28)",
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
    <div aria-busy="true" aria-label="Loading content" style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%" }}>
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="cy-shimmer"
          style={{
            height,
            borderRadius: 14,
            border: "1px solid rgba(125, 185, 255, 0.18)",
          }}
        />
      ))}
    </div>
  );
}

export function CyrvantaCardSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="cy-grid-4" aria-busy="true" aria-label="Loading metrics">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="cy-card" style={{ display: "grid", gap: 10 }}>
          <div className="cy-shimmer" style={{ height: 12, width: "54%", borderRadius: 999 }} />
          <div className="cy-shimmer" style={{ height: 30, width: "74%", borderRadius: 10 }} />
          <div className="cy-shimmer" style={{ height: 12, width: "42%", borderRadius: 999 }} />
        </div>
      ))}
    </div>
  );
}

export function CyrvantaChartSkeleton({ height = 320 }: { height?: number }) {
  return (
    <div className="cy-card" aria-busy="true" aria-label="Loading interactive chart" style={{ display: "grid", gap: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
        <div className="cy-shimmer" style={{ height: 18, width: 190, borderRadius: 999 }} />
        <div style={{ display: "flex", gap: 6 }}>
          <div className="cy-shimmer" style={{ height: 24, width: 48, borderRadius: 8 }} />
          <div className="cy-shimmer" style={{ height: 24, width: 48, borderRadius: 8 }} />
          <div className="cy-shimmer" style={{ height: 24, width: 48, borderRadius: 8 }} />
        </div>
      </div>
      <div
        className="cy-shimmer"
        style={{
          height,
          borderRadius: 14,
          border: "1px solid rgba(125, 185, 255, 0.16)",
        }}
      />
    </div>
  );
}

export function CyrvantaTableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="cy-card" aria-busy="true" aria-label="Loading table rows" style={{ display: "grid", gap: 10 }}>
      <div className="cy-shimmer" style={{ height: 16, width: "36%", borderRadius: 999 }} />
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="cy-shimmer" style={{ height: 34, borderRadius: 10 }} />
      ))}
    </div>
  );
}

export function CyrvantaWorkspaceSkeleton({ label }: { label?: string }) {
  return (
    <div style={{ display: "grid", gap: 16 }} aria-busy="true">
      {label && (
        <div className="cy-card-elevated" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "10px 14px" }}>
          <span style={{ fontSize: 12.5, color: "var(--cy-text-secondary)" }}>{label}</span>
          <span className="cy-badge cy-badge-cyan">HYDRATING TELEMETRY</span>
        </div>
      )}
      <CyrvantaCardSkeleton count={4} />
      <CyrvantaChartSkeleton height={290} />
      <CyrvantaTableSkeleton rows={4} />
    </div>
  );
}
