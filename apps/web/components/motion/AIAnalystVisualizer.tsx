"use client";

import React from "react";
import { useReducedMotion } from "@/hooks/useMotion";

/**
 * Restrained visual representation of verified workspace sources feeding CYRVANTA AI Analyst.
 * Flowing data pathways animate ONLY while an analysis query is actively running.
 */
export function AIAnalystVisualizer({ active }: { active: boolean }) {
  const reduced = useReducedMotion();
  const animate = active && !reduced;

  return (
    <div
      style={{
        background: "#071426",
        border: "1px solid var(--cy-border-subtle)",
        borderRadius: 12,
        padding: "10px 14px",
      }}
    >
      <svg viewBox="0 0 640 120" style={{ width: "100%", height: 104 }}>
        {[
          { y: 20, label: "Market Data" },
          { y: 50, label: "Econ Calendar" },
          { y: 80, label: "Risk Engine" },
          { y: 108, label: "Trade Journal" },
        ].map((src) => (
          <g key={src.label}>
            <path
              d={`M 140 ${src.y} C 240 ${src.y}, 280 62, 390 62`}
              fill="none"
              stroke={active ? "#00D5EB" : "#1E3A5F"}
              strokeWidth={active ? 2 : 1.2}
              className={animate ? "cy-ai-flow" : ""}
            />
            <rect
              x="12"
              y={src.y - 12}
              width="128"
              height="22"
              rx="6"
              fill="#0D1E36"
              stroke={active ? "rgba(0,213,235,0.5)" : "#1E3A5F"}
            />
            <text x="76" y={src.y + 3} textAnchor="middle" fill="#CBD5E1" fontSize="10.5">
              {src.label}
            </text>
          </g>
        ))}

        <rect
          x="390"
          y="36"
          width="230"
          height="52"
          rx="12"
          fill="#0D2645"
          stroke={active ? "#00D5EB" : "#1E3A5F"}
          strokeWidth={active ? 2 : 1.2}
        />
        <text x="505" y="59" textAnchor="middle" fill="#F8FAFC" fontSize="12" fontWeight="700">
          CYRVANTA AI ANALYST
        </text>
        <text x="505" y="76" textAnchor="middle" fill="#00D5EB" fontSize="10">
          {active ? "Synthesizing verified telemetry..." : "Read-Only · Advisory Only"}
        </text>
      </svg>
    </div>
  );
}
