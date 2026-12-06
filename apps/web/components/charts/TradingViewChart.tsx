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

const TV_EXACT_MAP: Record<string, string> = {
  XAUUSD: "OANDA:XAUUSD",
  XAGUSD: "OANDA:XAGUSD",
  XPTUSD: "OANDA:XPTUSD",
  XPDUSD: "OANDA:XPDUSD",
  XAUEUR: "OANDA:XAUEUR",
  XAUGBP: "OANDA:XAUGBP",
  USOIL: "TVC:USOIL",
  UKOIL: "TVC:UKOIL",
  NGAS: "NYMEX:NG1!",
  COPPER: "COMEX:HG1!",
  WHEAT: "CBOT:ZW1!",
  CORN: "CBOT:ZC1!",
  COFFEE: "ICEUS:KC1!",
  SUGAR: "ICEUS:SB1!",
  US500: "OANDA:SPX500USD",
  US100: "OANDA:NAS100USD",
  US30: "OANDA:US30USD",
  US2000: "OANDA:US2000USD",
  DE40: "OANDA:DE30EUR",
  UK100: "OANDA:UK100GBP",
  FR40: "OANDA:FR40EUR",
  EU50: "OANDA:EU50EUR",
  JP225: "OANDA:JP225USD",
  HK50: "OANDA:HK33HKD",
  AU200: "OANDA:AU200AUD",
  CH20: "OANDA:CH20CHF",
  ES35: "CAPITALCOM:SPAIN35",
  IT40: "CAPITALCOM:ITALY40",
  CN50: "OANDA:CN50USD",
  VIX: "TVC:VIX",
  BNBUSD: "BINANCE:BNBUSDT",
  TONUSD: "BYBIT:TONUSDT",
  SUIUSD: "BINANCE:SUIUSDT",
  APTUSD: "BINANCE:APTUSDT",
  ARBUSD: "BINANCE:ARBUSDT",
  OPUSD: "BINANCE:OPUSDT",
  MATICUSD: "BINANCE:MATICUSDT",
};

const TV_CRYPTO_BASES = new Set([
  "BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD", "ADAUSD", "AVAXUSD",
  "LINKUSD", "DOTUSD", "LTCUSD", "DOGEUSD", "NEARUSD", "BCHUSD", "XLMUSD",
]);

export function resolveTradingViewSymbol(symbol: string): string {
  const clean = symbol.toUpperCase().replace("/", "").trim();
  if (TV_EXACT_MAP[clean]) return TV_EXACT_MAP[clean];
  if (TV_CRYPTO_BASES.has(clean)) return `COINBASE:${clean}`;
  return `FX:${clean}`;
}

const TV_WATCHLIST: string[] = [
  "FX:EURUSD",
  "FX:GBPUSD",
  "FX:USDJPY",
  "FX:AUDUSD",
  "FX:USDCAD",
  "FX:USDCHF",
  "FX:EURJPY",
  "FX:GBPJPY",
  "OANDA:XAUUSD",
  "OANDA:XAGUSD",
  "TVC:USOIL",
  "TVC:UKOIL",
  "OANDA:NAS100USD",
  "OANDA:SPX500USD",
  "OANDA:US30USD",
  "OANDA:DE30EUR",
  "OANDA:UK100GBP",
  "COINBASE:BTCUSD",
  "COINBASE:ETHUSD",
  "COINBASE:SOLUSD",
  "COINBASE:XRPUSD",
  "FX:USDZAR",
  "FX:USDMXN",
  "FX:USDTRY",
];

const QUICK_SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "US100", "US500", "USOIL", "BTCUSD", "ETHUSD"];
const TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"];

/**
 * Interactive dual-mode chart:
 * 1. TradingView Advanced Real-Time Chart Widget (112+ multi-asset mapping, drawing tools, studies & watchlist)
 * 2. Built-in CYRVANTA SVG Candlestick + Dual EMA Chart (works 100% offline from backend bars)
 */
export function TradingViewChart({
  symbol = "EURUSD",
  timeframe = "M15",
  bars = [],
  height = 460,
  onSymbolSelect,
  onTimeframeChange,
}: {
  symbol: string;
  timeframe: string;
  bars?: BarPoint[];
  height?: number;
  onSymbolSelect?: (sym: string) => void;
  onTimeframeChange?: (tf: string) => void;
}) {
  const [mode, setMode] = useState<"tradingview" | "cyrvanta">("tradingview");
  const tvContainerRef = useRef<HTMLDivElement>(null);
  const resolvedTvSymbol = resolveTradingViewSymbol(symbol);

  useEffect(() => {
    if (mode !== "tradingview" || !tvContainerRef.current) return;
    const container = tvContainerRef.current;
    let cancelled = false;
    const rafId = requestAnimationFrame(() => {
      if (cancelled || !container.isConnected) return;
      container.innerHTML = "";
      const wrapper = document.createElement("div");
      wrapper.className = "tradingview-widget-container";
      wrapper.style.height = "100%";
      wrapper.style.width = "100%";
      const widgetEl = document.createElement("div");
      widgetEl.className = "tradingview-widget-container__widget";
      widgetEl.style.height = "100%";
      widgetEl.style.width = "100%";
      const script = document.createElement("script");
      script.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
      script.type = "text/javascript";
      script.async = true;
      script.innerHTML = JSON.stringify({
        autosize: true,
        symbol: resolvedTvSymbol,
        interval: TV_INTERVALS[timeframe] ?? "15",
        timezone: "Etc/UTC",
        theme: "dark",
        style: "1",
        locale: "en",
        backgroundColor: "#071426",
        gridColor: "rgba(30, 58, 95, 0.35)",
        hide_top_toolbar: false,
        hide_side_toolbar: false,
        allow_symbol_change: true,
        withdateranges: true,
        details: true,
        hotlist: false,
        calendar: false,
        save_image: true,
        watchlist: TV_WATCHLIST,
        studies: ["STD;EMA", "STD;RSI", "STD;MACD"],
        support_host: "https://www.tradingview.com",
      });
      wrapper.appendChild(widgetEl);
      wrapper.appendChild(script);
      container.appendChild(wrapper);
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
      container.innerHTML = "";
    };
  }, [resolvedTvSymbol, timeframe, mode]);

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
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span style={{ fontWeight: 700, fontSize: 15 }}>{symbol}</span>
          <span className="cy-badge cy-badge-cyan">{resolvedTvSymbol}</span>
          <span className="cy-badge cy-badge-neutral">{timeframe}</span>
        </div>
        <div style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
          {onTimeframeChange &&
            TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                type="button"
                className={`cy-btn ${timeframe === tf ? "cy-btn-primary" : "cy-btn-secondary"}`}
                style={{ padding: "4px 8px", fontSize: 11 }}
                onClick={() => onTimeframeChange(tf)}
              >
                {tf}
              </button>
            ))}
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

      {onSymbolSelect && (
        <div style={{ display: "flex", gap: 5, flexWrap: "wrap", marginBottom: 8 }}>
          {QUICK_SYMBOLS.map((q) => (
            <button
              key={q}
              type="button"
              className={`cy-btn ${symbol.toUpperCase() === q ? "cy-btn-primary" : "cy-btn-secondary"}`}
              style={{ padding: "3px 8px", fontSize: 11 }}
              onClick={() => onSymbolSelect(q)}
            >
              {q}
            </button>
          ))}
        </div>
      )}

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
