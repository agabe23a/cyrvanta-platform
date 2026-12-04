"use client";

import React, { useEffect, useRef, useState } from "react";
import { useMotionPreference } from "@/hooks/useMotion";

export function KpiCountUp({
  value,
  prefix = "",
  suffix = "",
  decimals = 2,
  showSign = false,
}: {
  value: number;
  prefix?: string;
  suffix?: string;
  decimals?: number;
  showSign?: boolean;
}) {
  const { mode } = useMotionPreference();
  const safeVal = Number.isFinite(value) ? value : 0;
  const [display, setDisplay] = useState<number>(safeVal);
  const prevRef = useRef<number>(safeVal);

  useEffect(() => {
    if (mode === "off") {
      prevRef.current = safeVal;
      setDisplay(safeVal);
      return;
    }
    const startVal = prevRef.current;
    const delta = safeVal - startVal;
    if (Math.abs(delta) < 1e-6) {
      setDisplay(safeVal);
      return;
    }
    const durationMs = mode === "lite" ? 180 : 420;
    const startTs = performance.now();
    let rafId = 0;

    const tick = (now: number) => {
      const t = Math.min(1, (now - startTs) / durationMs);
      const eased = 1 - Math.pow(1 - t, 3);
      setDisplay(startVal + delta * eased);
      if (t < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        prevRef.current = safeVal;
      }
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [safeVal, mode]);

  const sign = showSign && display > 0 ? "+" : display < 0 ? "-" : "";
  const formatted = Math.abs(display).toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });

  return (
    <span className="cy-tabular">
      {sign}
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
}
