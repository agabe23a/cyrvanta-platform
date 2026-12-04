"use client";

import { useCallback, useEffect, useState } from "react";

const SOUND_STORAGE_KEY = "cyrvanta_aplus_sound_enabled";

/**
 * Institutional A+-Only Audio Alert Engine (Web Audio API — zero external audio files).
 * Strictly plays ONLY for verified A+ Radar confluence setups; never spams for A/B/Monitoring.
 */
export function useAPlusSound() {
  const [enabled, setEnabled] = useState(true);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const saved = window.localStorage.getItem(SOUND_STORAGE_KEY);
    if (saved === "0") setEnabled(false);
  }, []);

  const toggleSound = useCallback(() => {
    setEnabled((prev) => {
      const next = !prev;
      if (typeof window !== "undefined") {
        window.localStorage.setItem(SOUND_STORAGE_KEY, next ? "1" : "0");
      }
      return next;
    });
  }, []);

  const playAPlusChime = useCallback(
    (forceTest = false) => {
      if (typeof window === "undefined") return;
      if (!enabled && !forceTest) return;
      try {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const now = ctx.currentTime;

        // Clean dual-harmonic institutional crystal chime (C6 1046.5Hz -> G6 1568Hz)
        const notes = [
          { freq: 1046.5, start: 0.0, dur: 0.16, gain: 0.11 },
          { freq: 1567.98, start: 0.11, dur: 0.28, gain: 0.13 },
        ];
        for (const n of notes) {
          const osc = ctx.createOscillator();
          const amp = ctx.createGain();
          osc.type = "sine";
          osc.frequency.setValueAtTime(n.freq, now + n.start);
          amp.gain.setValueAtTime(0.0001, now + n.start);
          amp.gain.exponentialRampToValueAtTime(n.gain, now + n.start + 0.015);
          amp.gain.exponentialRampToValueAtTime(0.0001, now + n.start + n.dur);
          osc.connect(amp);
          amp.connect(ctx.destination);
          osc.start(now + n.start);
          osc.stop(now + n.start + n.dur + 0.02);
        }
        window.setTimeout(() => {
          ctx.close().catch(() => {});
        }, 650);
      } catch {
        // Browser autoplay policy may block until first user gesture; fail silently
      }
    },
    [enabled],
  );

  return { soundEnabled: enabled, toggleSound, playAPlusChime };
}
