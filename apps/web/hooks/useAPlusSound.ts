"use client";

import { useCallback, useEffect, useState } from "react";

const SOUND_STORAGE_KEY = "cyrvanta_aplus_sound_enabled";
const PUSH_STORAGE_KEY = "cyrvanta_aplus_push_enabled";

/**
 * Institutional A+-Only Audio & Background Browser Notification Engine.
 * Strictly triggers ONLY for newly detected Grade A+ Radar setups; never spams for A/B/Monitoring.
 */
export function useAPlusSound() {
  const [enabled, setEnabled] = useState(true);
  const [pushEnabled, setPushEnabled] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (window.localStorage.getItem(SOUND_STORAGE_KEY) === "0") setEnabled(false);
    if (
      window.localStorage.getItem(PUSH_STORAGE_KEY) === "1" &&
      "Notification" in window &&
      window.Notification.permission === "granted"
    ) {
      setPushEnabled(true);
    }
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

  const togglePushNotifications = useCallback(async () => {
    if (typeof window === "undefined" || !("Notification" in window)) return false;
    if (pushEnabled) {
      setPushEnabled(false);
      window.localStorage.setItem(PUSH_STORAGE_KEY, "0");
      return false;
    }
    let perm = window.Notification.permission;
    if (perm === "default") {
      perm = await window.Notification.requestPermission();
    }
    const granted = perm === "granted";
    setPushEnabled(granted);
    window.localStorage.setItem(PUSH_STORAGE_KEY, granted ? "1" : "0");
    return granted;
  }, [pushEnabled]);

  const playAPlusChime = useCallback(
    (forceTest = false) => {
      if (typeof window === "undefined") return;
      if (!enabled && !forceTest) return;
      try {
        const AudioCtx =
          window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const now = ctx.currentTime;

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
        // Browser autoplay policy may require an initial user gesture
      }
    },
    [enabled],
  );

  const notifyAPlusSetup = useCallback(
    (symbol: string, side: string, confluencePct: number) => {
      if (typeof window === "undefined" || !pushEnabled || !("Notification" in window)) return;
      if (window.Notification.permission !== "granted") return;
      try {
        new window.Notification(`CYRVANTA A+ Signal · ${side.toUpperCase()} ${symbol}`, {
          body: `${Math.round(confluencePct)}% weighted multi-strategy confluence verified (Decision Support).`,
          icon: "/icon.svg",
          tag: `cyrvanta-aplus-${symbol}-${side}`,
        });
      } catch {
        // Ignore browser notification restrictions
      }
    },
    [pushEnabled],
  );

  return {
    soundEnabled: enabled,
    toggleSound,
    playAPlusChime,
    pushEnabled,
    togglePushNotifications,
    notifyAPlusSetup,
  };
}
