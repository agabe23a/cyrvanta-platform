"use client";

import React, { useMemo } from "react";

interface BarPoint {
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

interface OverlayPosition {
  position_id: string;
  symbol: string;
  side: "buy" | "sell";
  entry_price: number;
  stop_loss?: number | null;
  take_profit?: number | null;
  volume_lots?: number;
}

/**
 * Institutional Interactive Execution Overlay Chart.
 * Renders real CYRVANTA OHLC candlesticks with live Bid/Ask line, proposed Entry/SL/TP zones,
 * and open-position / 4-Leg Scalp Burst horizontal price levels.
 */
export function ExecutionOverlayChart({
  symbol,
  bars,
  livePrice,
  proposedSide,
  proposedSl,
  proposedTp,
  openPositions = [],
  height = 420,
}: {
  symbol: string;
  bars: BarPoint[];
  livePrice?: number | null;
  proposedSide?: "buy" | "sell";
  proposedSl?: number | null;
  proposedTp?: number | null;
  openPositions?: OverlayPosition[];
  height?: number;
}) {
  const visible = useMemo(() => bars.slice(-64), [bars]);
  const symPositions = useMemo(
    () => openPositions.filter((p) => String(p.symbol).toUpperCase() === symbol.toUpperCase()),
    [openPositions, symbol],
  );

  const bounds = useMemo(() => {
    const prices: number[] = [];
    for (const b of visible) {
      prices.push(b.high, b.low);
    }
    if (livePrice && livePrice > 0) prices.push(livePrice);
    if (proposedSl && proposedSl > 0) prices.push(proposedSl);
    if (proposedTp && proposedTp > 0) prices.push(proposedTp);
    for (const p of symPositions) {
      if (p.entry_price) prices.push(p.entry_price);
      if (p.stop_loss) prices.push(p.stop_loss);
      if (p.take_profit) prices.push(p.take_profit);
    }
    if (prices.length === 0) return { min: 0, max: 1 };
    const lo = Math.min(...prices);
    const hi = Math.max(...prices);
    const pad = Math.max((hi - lo) * 0.08, hi * 0.0005);
    return { min: lo - pad, max: hi + pad };
  }, [visible, livePrice, proposedSl, proposedTp, symPositions]);

  const width = 920;
  const padLeft = 14;
  const padRight = 84;
  const padTop = 18;
  const padBottom = 26;
  const plotW = width - padLeft - padRight;
  const plotH = height - padTop - padBottom;
  const span = Math.max(1e-9, bounds.max - bounds.min);

  const yOf = (price: number) => padTop + ((bounds.max - price) / span) * plotH;
  const digits =
    bounds.max >= 1000 ? 2 : bounds.max >= 50 ? 3 : 5;

  if (visible.length === 0) {
    return (
      <div
        style={{
          height,
          display: "grid",
          placeItems: "center",
          background: "#071426",
          borderRadius: 10,
          color: "var(--cy-text-secondary)",
          fontSize: 13,
        }}
      >
        Loading historical OHLC bars &amp; live execution levels for {symbol}...
      </div>
    );
  }

  const stepX = plotW / Math.max(1, visible.length);
  const candleW = Math.max(3, Math.min(11, stepX * 0.65));

  const gridLines = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const px = bounds.max - span * t;
    return { y: yOf(px), label: px.toFixed(digits) };
  });

  const entryY = livePrice ? yOf(livePrice) : null;
  const slY = proposedSl ? yOf(proposedSl) : null;
  const tpY = proposedTp ? yOf(proposedTp) : null;

  return (
    <div style={{ width: "100%", background: "#061120", borderRadius: 10, border: "1px solid var(--cy-border-subtle)", overflow: "hidden" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          padding: "8px 12px",
          borderBottom: "1px solid rgba(30,58,95,0.5)",
          fontSize: 11.5,
          flexWrap: "wrap",
          gap: 8,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <strong style={{ color: "#F8FAFC" }}>{symbol} · M15 Execution Overlay</strong>
          {livePrice ? (
            <span className="cy-badge cy-badge-cyan cy-tabular">LIVE: {livePrice.toFixed(digits)}</span>
          ) : null}
          {symPositions.length > 0 && (
            <span className="cy-badge cy-badge-green">{symPositions.length} OPEN POSITION(S) PLOTTED</span>
          )}
        </div>
        <div style={{ display: "flex", gap: 10, color: "var(--cy-text-secondary)", fontSize: 11 }}>
          <span><strong style={{ color: "#00D5EB" }}>━━</strong> Live / Entry</span>
          <span><strong style={{ color: "#22C55E" }}>━━</strong> Take Profit</span>
          <span><strong style={{ color: "#EF4444" }}>━━</strong> Stop Loss</span>
        </div>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height, display: "block" }}>
        {/* Horizontal Price Grid */}
        {gridLines.map((g, i) => (
          <g key={i}>
            <line x1={padLeft} y1={g.y} x2={width - padRight} y2={g.y} stroke="rgba(148,163,184,0.1)" strokeDasharray="3 4" />
            <text x={width - padRight + 6} y={g.y + 4} fill="#64748B" fontSize="10" fontFamily="monospace">
              {g.label}
            </text>
          </g>
        ))}

        {/* Proposed Risk / Reward Shaded Zones */}
        {entryY !== null && slY !== null && (
          <rect
            x={padLeft}
            y={Math.min(entryY, slY)}
            width={plotW}
            height={Math.max(1, Math.abs(slY - entryY))}
            fill="rgba(239, 68, 68, 0.08)"
          />
        )}
        {entryY !== null && tpY !== null && (
          <rect
            x={padLeft}
            y={Math.min(entryY, tpY)}
            width={plotW}
            height={Math.max(1, Math.abs(tpY - entryY))}
            fill="rgba(34, 197, 94, 0.08)"
          />
        )}

        {/* OHLC Candlesticks */}
        {visible.map((b, idx) => {
          const cx = padLeft + idx * stepX + stepX / 2;
          const bull = b.close >= b.open;
          const color = bull ? "#22C55E" : "#EF4444";
          const topBody = yOf(Math.max(b.open, b.close));
          const botBody = yOf(Math.min(b.open, b.close));
          return (
            <g key={b.timestamp + idx}>
              <line x1={cx} y1={yOf(b.high)} x2={cx} y2={yOf(b.low)} stroke={color} strokeWidth="1.2" />
              <rect
                x={cx - candleW / 2}
                y={topBody}
                width={candleW}
                height={Math.max(1.5, botBody - topBody)}
                fill={color}
                rx="1"
              />
            </g>
          );
        })}

        {/* Proposed Order SL / TP / Live Price Lines */}
        {slY !== null && proposedSl && (
          <g>
            <line x1={padLeft} y1={slY} x2={width - padRight} y2={slY} stroke="#EF4444" strokeWidth="1.4" strokeDasharray="5 3" />
            <rect x={width - padRight + 2} y={slY - 9} width={78} height={18} rx="4" fill="#991B1B" />
            <text x={width - padRight + 6} y={slY + 3.5} fill="#FEE2E2" fontSize="9.5" fontFamily="monospace">
              SL {proposedSl.toFixed(digits)}
            </text>
          </g>
        )}
        {tpY !== null && proposedTp && (
          <g>
            <line x1={padLeft} y1={tpY} x2={width - padRight} y2={tpY} stroke="#22C55E" strokeWidth="1.4" strokeDasharray="5 3" />
            <rect x={width - padRight + 2} y={tpY - 9} width={78} height={18} rx="4" fill="#166534" />
            <text x={width - padRight + 6} y={tpY + 3.5} fill="#DCFCE7" fontSize="9.5" fontFamily="monospace">
              TP {proposedTp.toFixed(digits)}
            </text>
          </g>
        )}
        {entryY !== null && livePrice && (
          <g>
            <line x1={padLeft} y1={entryY} x2={width - padRight} y2={entryY} stroke="#00D5EB" strokeWidth="1.5" />
            <rect x={width - padRight + 2} y={entryY - 9} width={78} height={18} rx="4" fill="#0E7490" />
            <text x={width - padRight + 6} y={entryY + 3.5} fill="#ECFEFF" fontSize="9.5" fontFamily="monospace">
              {proposedSide ? proposedSide.toUpperCase() : "PX"} {livePrice.toFixed(digits)}
            </text>
          </g>
        )}

        {/* Open Position & 4-Leg Scalp Burst Horizontal Overlays */}
        {symPositions.map((pos, i) => {
          const py = yOf(pos.entry_price);
          const pSlY = pos.stop_loss ? yOf(pos.stop_loss) : null;
          const pTpY = pos.take_profit ? yOf(pos.take_profit) : null;
          return (
            <g key={pos.position_id}>
              <line x1={padLeft} y1={py} x2={width - padRight} y2={py} stroke="#38BDF8" strokeWidth="1.8" />
              <text x={padLeft + 6} y={py - 4} fill="#38BDF8" fontSize="10" fontWeight="700" fontFamily="monospace">
                POS #{i + 1} {pos.side.toUpperCase()} {pos.volume_lots ?? ""}L @ {pos.entry_price.toFixed(digits)}
              </text>
              {pSlY !== null && (
                <line x1={padLeft} y1={pSlY} x2={width - padRight} y2={pSlY} stroke="#F87171" strokeWidth="1.2" />
              )}
              {pTpY !== null && (
                <line x1={padLeft} y1={pTpY} x2={width - padRight} y2={pTpY} stroke="#4ADE80" strokeWidth="1.2" />
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}
