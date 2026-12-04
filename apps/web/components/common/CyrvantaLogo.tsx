"use client";

import React, { useId } from "react";

export function CyrvantaLogo({
  size = 36,
  showWordmark = true,
  showTagline = false,
}: {
  size?: number;
  showWordmark?: boolean;
  showTagline?: boolean;
}) {
  const uid = useId().replace(/:/g, "");
  const shieldGrad = `cyShield_${uid}`;
  const arcGrad = `cyArc_${uid}`;
  const pulseGrad = `cyPulse_${uid}`;

  return (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 11 }}>
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden="true"
        style={{
          flexShrink: 0,
          filter: "drop-shadow(0 0 10px rgba(0, 213, 235, 0.24))",
        }}
      >
        <defs>
          <linearGradient id={shieldGrad} x1="6" y1="4" x2="58" y2="60" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#0E284B" />
            <stop offset="100%" stopColor="#07162B" />
          </linearGradient>
          <linearGradient id={arcGrad} x1="12" y1="10" x2="54" y2="54" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#5CF4FF" />
            <stop offset="50%" stopColor="#00D5EB" />
            <stop offset="100%" stopColor="#1E6BF1" />
          </linearGradient>
          <linearGradient id={pulseGrad} x1="26" y1="40" x2="48" y2="20" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#00D5EB" />
            <stop offset="100%" stopColor="#4ADE80" />
          </linearGradient>
        </defs>
        {/* Outer Institutional Octagonal Crest */}
        <rect
          x="3"
          y="3"
          width="58"
          height="58"
          rx="16"
          fill={`url(#${shieldGrad})`}
          stroke={`url(#${arcGrad})`}
          strokeWidth="2.2"
        />
        {/* Inner Precision Ring */}
        <rect
          x="7.5"
          y="7.5"
          width="49"
          height="49"
          rx="12.5"
          stroke="#1E3A5F"
          strokeOpacity="0.65"
          strokeWidth="1"
        />
        {/* Iconic Architectural 'C' Vector Monogram */}
        <path
          d="M44.5 21.5C41.4 17.8 36.9 15.8 31.8 15.8C22.7 15.8 15.8 22.8 15.8 32C15.8 41.2 22.7 48.2 31.8 48.2C36.9 48.2 41.4 46.2 44.5 42.5"
          stroke={`url(#${arcGrad})`}
          strokeWidth="6.2"
          strokeLinecap="round"
        />
        {/* Precision Quant Signal Pulse Core */}
        <path
          d="M27.5 36.5L33.5 30.5L37.5 34.5L47 24.5"
          stroke={`url(#${pulseGrad})`}
          strokeWidth="3.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="47.2" cy="24.3" r="3.1" fill="#4ADE80" />
      </svg>
      {showWordmark && (
        <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.08 }}>
          <span
            style={{
              fontFamily: "var(--cy-font-display)",
              fontWeight: 800,
              fontSize: Math.max(15, Math.round(size * 0.48)),
              letterSpacing: "0.15em",
              background: "linear-gradient(90deg, #F8FAFC 0%, #CFFAFE 75%, #38E8FF 100%)",
              WebkitBackgroundClip: "text",
              WebkitTextFillColor: "transparent",
            }}
          >
            CYRVANTA
          </span>
          {showTagline && (
            <span
              style={{
                fontSize: 9.2,
                letterSpacing: "0.18em",
                color: "var(--cy-text-secondary)",
                marginTop: 3,
              }}
            >
              INTELLIGENCE · PRECISION · CONTROL
            </span>
          )}
        </div>
      )}
    </div>
  );
}
