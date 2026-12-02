"use client";

import React, { useEffect, useRef, useState } from "react";

interface BarPoint {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

const TV_INTERVALS: Record<string, string> = {
  M1: "1",
  M5: "5",
  M15: "15",
  M30: "30",
  H1: "60",
  H4: "240",
  D1: "D",
};

/**
 * Interactive dual-mode chart:
 * 1. TradingView Advanced Real-Time Chart Widget (live multi-pair market analysis)
 * 2. Built-in CYRVANTA SVG Candlestick + Dual EMA Chart (works 100% offline from backend bars)
 */
export function TradingViewChart({
  symbol = "EURUSD",
  timeframe = "M15",
  bars = [],
  height = 390,
}: {
  symbol: string;
  timeframe: string;
  bars?: BarPoint[];
  height?: number;
}) {
  const [mode, setMode] = useState<"tradingview" | "cyrvanta">("tradingview");
  const tvContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (mode !== "tradingview" || !tvContainerRef.current) return;
    const container = tvContainerRef.current;
    container.innerHTML = "";
    const script = document.createElement("script");
    script.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
    script.type = "text/javascript";
    script.async = true;
    script.innerHTML = JSON.stringify({
      autosize: true,
      symbol: `FX:${symbol.toUpperCase()}`,
      interval: TV_INTERVALS[timeframe] ?? "15",
      timezone: "Etc/UTC",
      theme: "dark",
      style: "1",
      locale: "en",
      backgroundColor: "#071426",
      gridColor: "rgba(30, 58, 95, 0.35)",
      allow_symbol_change: true,
      calendar: false,
      studies: ["STD;EMA"],
      support_host: "https://www.tradingview.com",
    });
    container.appendChild(script);
    return () => {
      container.innerHTML = "";
    };
  }, [symbol, timeframe, mode]);

  const sliced = bars.slice(-60);
  const highs = sliced.map((b) => b.high);
  const lows = sliced.map((b) => b.low);
  const maxP = highs.length ? Math.max(...highs) : 1.09;
  const minP = lows.length ? Math.min(...lows) : 1.08;
  const span = Math.max(1e-6, maxP - minP);

  // Simple EMA helper for native SVG overlay
  const calcEma = (pts: BarPoint[], p: number) => {
    const k = 2 / (p + 1);
    const out: number[] = [];
    pts.forEach((b, i) => {
      out.push(i === 0 ? b.close : b.close * k + out[i - 1] * (1 - k));
    });
    return out;
  };
  const emaFast = calcEma(sliced, 9);
  const emaSlow = calcEma(sliced, 21);

  return (
    <div>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 10,
          flexWrap: "wrap",
          gap: 8,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span style={{ fontWeight: 700, fontSize: 15 }}>{symbol}</span>
          <span className="cy-badge cy-badge-cyan">{timeframe}</span>
        </div>
        <div style={{ display: "inline-flex", gap: 6 }}>
          <button
            type="button"
            className={`cy-btn ${mode === "tradingview" ? "cy-btn-primary" : "cy-btn-secondary"}`}
            style={{ padding: "5px 11px", fontSize: 12 }}
            onClick={() => setMode("tradingview")}
          >
            TradingView Live
          </button>
          <button
            type="button"
            className={`cy-btn ${mode === "cyrvanta" ? "cy-btn-primary" : "cy-btn-secondary"}`}
            style={{ padding: "5px 11px", fontSize: 12 }}
            onClick={() => setMode("cyrvanta")}
          >
            CYRVANTA Feed ({sliced.length})
          </button>
        </div>
      </div>

      {mode === "tradingview" ? (
        <div
          style={{
            height,
            borderRadius: 12,
            overflow: "hidden",
            border: "1px solid var(--cy-border-subtle)",
            background: "#071426",
            position: "relative",
          }}
        >
          <div ref={tvContainerRef} style={{ height: "100%", width: "100%" }} />
        </div>
      ) : (
        <div
          style={{
            height,
            borderRadius: 12,
            border: "1px solid var(--cy-border-subtle)",
            background: "#071426",
            padding: "10px 8px",
          }}
        >
          {sliced.length < 2 ? (
            <div style={{ height: "100%", display: "grid", placeItems: "center", color: "#94A3B8", fontSize: 13 }}>
              Loading CYRVANTA candle feed...
            </div>
          ) : (
            <svg viewBox="0 0 800 320" style={{ width: "100%", height: "100%" }}>
              {[0.2, 0.4, 0.6, 0.8].map((g) => (
                <line
                  key={g}
                  x1="0"
                  x2="735"
                  y1={g * 300}
                  y2={g * 300}
                  stroke="rgba(30,58,95,0.45)"
                  strokeDasharray="3 4"
                />
              ))}
              {sliced.map((b, i) => {
                const x = 12 + (i / Math.max(1, sliced.length - 1)) * 710;
                const yHigh = 290 - ((b.high - minP) / span) * 270;
                const yLow = 290 - ((b.low - minP) / span) * 270;
                const yOpen = 290 - ((b.open - minP) / span) * 270;
                const yClose = 290 - ((b.close - minP) / span) * 270;
                const bull = b.close >= b.open;
                const color = bull ? "#22C55E" : "#EF4444";
                return (
                  <g key={b.timestamp}>
                    <line x1={x} x2={x} y1={yHigh} y2={yLow} stroke={color} strokeWidth="1.2" />
                    <rect
                      x={x - 3.5}
                      y={Math.min(yOpen, yClose)}
                      width={7}
                      height={Math.max(1.5, Math.abs(yClose - yOpen))}
                      fill={color}
                      rx="1"
                    />
                  </g>
                );
              })}
              <polyline
                fill="none"
                stroke="#00D5EB"
                strokeWidth="1.6"
                points={emaFast
                  .map((v, i) => {
                    const x = 12 + (i / Math.max(1, sliced.length - 1)) * 710;
                    const y = 290 - ((v - minP) / span) * 270;
                    return `${x},${y}`;
                  })
                  .join(" ")}
              />
              <polyline
                fill="none"
                stroke="#F59E0B"
                strokeWidth="1.5"
                points={emaSlow
                  .map((v, i) => {
                    const x = 12 + (i / Math.max(1, sliced.length - 1)) * 710;
                    const y = 290 - ((v - minP) / span) * 270;
                    return `${x},${y}`;
                  })
                  .join(" ")}
              />
              <text x="742" y="26" fill="#94A3B8" fontSize="11">
                {maxP.toFixed(symbol.endsWith("JPY") ? 3 : 5)}
              </text>
              <text x="742" y="156" fill="#00D5EB" fontSize="11" fontWeight="700">
                {sliced[sliced.length - 1].close.toFixed(symbol.endsWith("JPY") ? 3 : 5)}
              </text>
              <text x="742" y="290" fill="#94A3B8" fontSize="11">
                {minP.toFixed(symbol.endsWith("JPY") ? 3 : 5)}
              </text>
            </svg>
          )}
        </div>
      )}
    </div>
  );
}
