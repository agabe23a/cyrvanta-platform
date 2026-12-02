"use client";

import React, { useId } from "react";

export function CyrvantaLogo({
  size = 34,
  showWordmark = true,
  showTagline = false,
}: {
  size?: number;
  showWordmark?: boolean;
  showTagline?: boolean;
}) {
  const uid = useId().replace(/:/g, "");
  const gradId = `cyPrismGrad_${uid}`;
  const glowId = `cyPrismGlow_${uid}`;

  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 10 }}>
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden="true"
        style={{ flexShrink: 0 }}
      >
        <defs>
          <linearGradient id={gradId} x1="8" y1="6" x2="56" y2="58" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#00D5EB" />
            <stop offset="55%" stopColor="#1E6BF1" />
            <stop offset="100%" stopColor="#0E47B5" />
          </linearGradient>
          <linearGradient id={glowId} x1="21" y1="20" x2="43" y2="34" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#67F5FF" />
            <stop offset="100%" stopColor="#00D5EB" />
          </linearGradient>
        </defs>
        <polygon
          points="32,4 56,18 56,28 45,22 32,15 19,22 19,42 32,49 45,42 56,36 56,46 32,60 8,46 8,18"
          fill={`url(#${gradId})`}
        />
        <polygon points="32,20 43,26 32,32 21,26" fill={`url(#${glowId})`} fillOpacity="0.92" />
        <polygon points="21,28 31,34 31,45 21,39" fill="#0A2547" fillOpacity="0.72" />
      </svg>
      {showWordmark && (
        <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.1 }}>
          <span
            style={{
              fontFamily: "var(--cy-font-display)",
              fontWeight: 800,
              fontSize: Math.max(15, Math.round(size * 0.5)),
              letterSpacing: "0.14em",
              color: "#F8FAFC",
            }}
          >
            CYRVANTA
          </span>
          {showTagline && (
            <span
              style={{
                fontSize: 9.5,
                letterSpacing: "0.18em",
                color: "var(--cy-text-secondary)",
                marginTop: 3,
              }}
            >
              INTELLIGENCE. PRECISION. CONTROL.
            </span>
          )}
        </div>
      )}
    </div>
  );
}
