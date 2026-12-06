"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";

export type ToastKind = "success" | "warning" | "error" | "info";

export interface ToastPayload {
  kind?: ToastKind;
  title?: string;
  message: string;
  durationMs?: number;
}

interface ToastItem {
  id: string;
  kind: ToastKind;
  title: string;
  message: string;
  durationMs: number;
}

type Listener = (toast: ToastItem) => void;
const listeners = new Set<Listener>();

const DEFAULT_TITLES: Record<ToastKind, string> = {
  success: "Applied",
  warning: "Not Applied",
  error: "Action Failed",
  info: "System Notice",
};

export function pushToast(payload: ToastPayload): void {
  const kind: ToastKind = payload.kind ?? "info";
  const item: ToastItem = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    kind,
    title: payload.title || DEFAULT_TITLES[kind],
    message: payload.message,
    durationMs: payload.durationMs ?? (kind === "error" || kind === "warning" ? 6500 : 4200),
  };
  listeners.forEach((fn) => fn(item));
}

interface ToastContextValue {
  push: (payload: ToastPayload) => void;
  success: (message: string, title?: string) => void;
  warning: (message: string, title?: string) => void;
  notApplied: (message: string, title?: string) => void;
  error: (message: string, title?: string) => void;
  info: (message: string, title?: string) => void;
}

const ToastContext = createContext<ToastContextValue>({
  push: pushToast,
  success: (message, title) => pushToast({ kind: "success", title: title ?? "Applied", message }),
  warning: (message, title) => pushToast({ kind: "warning", title: title ?? "Warning", message }),
  notApplied: (message, title) => pushToast({ kind: "warning", title: title ?? "Change Not Applied", message }),
  error: (message, title) => pushToast({ kind: "error", title: title ?? "Error", message }),
  info: (message, title) => pushToast({ kind: "info", title: title ?? "Notice", message }),
});

export function useToast() {
  return useContext(ToastContext);
}

const PALETTE: Record<
  ToastKind,
  { border: string; bg: string; accent: string; Icon: React.ComponentType<{ size?: number; color?: string }> }
> = {
  success: {
    border: "rgba(34, 197, 94, 0.52)",
    bg: "rgba(8, 29, 24, 0.96)",
    accent: "#4ADE80",
    Icon: CheckCircle2,
  },
  warning: {
    border: "rgba(245, 158, 11, 0.56)",
    bg: "rgba(36, 24, 8, 0.96)",
    accent: "#FBBF24",
    Icon: AlertTriangle,
  },
  error: {
    border: "rgba(239, 68, 68, 0.6)",
    bg: "rgba(38, 12, 18, 0.96)",
    accent: "#F87171",
    Icon: XCircle,
  },
  info: {
    border: "rgba(0, 213, 235, 0.5)",
    bg: "rgba(9, 25, 48, 0.96)",
    accent: "#00D5EB",
    Icon: Info,
  },
};

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: string) => {
    setItems((prev) => prev.filter((t) => t.id !== id));
  }, []);

  useEffect(() => {
    const onToast: Listener = (next) => {
      setItems((prev) => {
        // Deduplicate identical active message to prevent flooding during rapid retries
        const filtered = prev.filter((p) => !(p.message === next.message && p.kind === next.kind));
        return [next, ...filtered].slice(0, 5);
      });
      window.setTimeout(() => {
        dismiss(next.id);
      }, next.durationMs);
    };
    listeners.add(onToast);
    return () => {
      listeners.delete(onToast);
    };
  }, [dismiss]);

  const value = useMemo<ToastContextValue>(
    () => ({
      push: pushToast,
      success: (message, title) => pushToast({ kind: "success", title: title ?? "Applied", message }),
      warning: (message, title) => pushToast({ kind: "warning", title: title ?? "Warning", message }),
      notApplied: (message, title) =>
        pushToast({ kind: "warning", title: title ?? "Change Not Applied", message }),
      error: (message, title) => pushToast({ kind: "error", title: title ?? "Error", message }),
      info: (message, title) => pushToast({ kind: "info", title: title ?? "Notice", message }),
    }),
    [],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div
        aria-live="polite"
        style={{
          position: "fixed",
          top: 16,
          right: 16,
          zIndex: 9999,
          display: "flex",
          flexDirection: "column",
          gap: 10,
          width: "min(390px, calc(100vw - 24px))",
          pointerEvents: "none",
        }}
      >
        {items.map((item) => {
          const style = PALETTE[item.kind];
          const Icon = style.Icon;
          return (
            <div
              key={item.id}
              role={item.kind === "error" || item.kind === "warning" ? "alert" : "status"}
              style={{
                pointerEvents: "auto",
                background: style.bg,
                border: `1px solid ${style.border}`,
                borderLeft: `4px solid ${style.accent}`,
                borderRadius: 12,
                padding: "11px 13px",
                boxShadow: "0 14px 34px rgba(2, 8, 20, 0.72)",
                backdropFilter: "blur(12px)",
                color: "#F8FAFC",
                display: "flex",
                alignItems: "flex-start",
                gap: 10,
                animation: "cyToastIn 200ms cubic-bezier(0.22, 1, 0.36, 1)",
              }}
            >
              <Icon size={17} color={style.accent} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 12.5, fontWeight: 700, color: style.accent, marginBottom: 2 }}>
                  {item.title}
                </div>
                <div style={{ fontSize: 12, color: "#E2E8F0", lineHeight: 1.45, wordBreak: "break-word" }}>
                  {item.message}
                </div>
              </div>
              <button
                type="button"
                aria-label="Dismiss notification"
                onClick={() => dismiss(item.id)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: "#94A3B8",
                  cursor: "pointer",
                  padding: 2,
                  lineHeight: 1,
                }}
              >
                <X size={14} />
              </button>
            </div>
          );
        })}
      </div>
      <style>{`
        @keyframes cyToastIn {
          from { opacity: 0; transform: translate3d(18px, -6px, 0) scale(0.97); }
          to { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
        }
      `}</style>
    </ToastContext.Provider>
  );
}
