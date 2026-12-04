"use client";

import { useCallback, useEffect, useState, type RefObject } from "react";

export type MotionMode = "full" | "lite" | "off";

const STORAGE_KEY = "cyrvanta_motion_mode";
const MOTION_EVENT = "cyrvanta-motion-change";

function readInitialMode(): MotionMode {
  if (typeof window === "undefined") return "full";
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (stored === "full" || stored === "lite" || stored === "off") return stored;
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return "off";
  }
  return "full";
}

function applyMotionAttr(mode: MotionMode) {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.cyMotion = mode;
  }
}

export function useMotionPreference() {
  const [mode, setModeState] = useState<MotionMode>("full");

  useEffect(() => {
    const initial = readInitialMode();
    setModeState(initial);
    applyMotionAttr(initial);

    const onSync = () => {
      const next = readInitialMode();
      setModeState(next);
      applyMotionAttr(next);
    };
    window.addEventListener(MOTION_EVENT, onSync);

    let mq: MediaQueryList | null = null;
    const onSystemChange = (e: MediaQueryListEvent) => {
      if (e.matches && !window.localStorage.getItem(STORAGE_KEY)) {
        setModeState("off");
        applyMotionAttr("off");
      }
    };
    if (window.matchMedia) {
      mq = window.matchMedia("(prefers-reduced-motion: reduce)");
      mq.addEventListener("change", onSystemChange);
    }
    return () => {
      window.removeEventListener(MOTION_EVENT, onSync);
      mq?.removeEventListener("change", onSystemChange);
    };
  }, []);

  const setMode = useCallback((next: MotionMode) => {
    setModeState(next);
    if (typeof window !== "undefined") {
      window.localStorage.setItem(STORAGE_KEY, next);
      applyMotionAttr(next);
      window.dispatchEvent(new Event(MOTION_EVENT));
    }
  }, []);

  const cycleMode = useCallback(() => {
    const order: MotionMode[] = ["full", "lite", "off"];
    const next = order[(order.indexOf(mode) + 1) % order.length];
    setMode(next);
  }, [mode, setMode]);

  return { mode, setMode, cycleMode };
}

export function useReducedMotion(): boolean {
  const { mode } = useMotionPreference();
  return mode === "off";
}

export function useInView(ref: RefObject<Element | null>): boolean {
  const [inView, setInView] = useState(true);

  useEffect(() => {
    if (!ref.current || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]) setInView(entries[0].isIntersecting);
      },
      { threshold: 0.05 },
    );
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref]);

  return inView;
}
