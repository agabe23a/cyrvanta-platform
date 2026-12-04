"use client";

import React, { useEffect, useState } from "react";
import { X, Zap, Link2, ShieldAlert, CheckCircle2, Copy } from "lucide-react";
import { cyrvantaApi } from "@/services/apiClient";
import { useAuth } from "@/hooks/useAuth";

const SAMPLE_SIGNALS = [
  "BUY GOLD 2645 SL 2630 TP 2675",
  "SELL EUR/USD @ 1.0885 SL 1.0910 TP 1.0830",
  "LONG NAS100 21180 SL 21110 TP 21350",
  "SHORT GU 1.2730 SL 1.2760 TP 1.2660",
];

export function TapToTradeModal({
  open,
  onClose,
  initialInput = "",
}: {
  open: boolean;
  onClose: () => void;
  initialInput?: string;
}) {
  const { token, activeWorkspace } = useAuth();
  const [tab, setTab] = useState<"parse" | "build">("parse");
  const [inputText, setInputText] = useState(initialInput || SAMPLE_SIGNALS[0]);
  const [parsed, setParsed] = useState<any>(null);
  const [explicitConfirm, setExplicitConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [execResult, setExecResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);

  // Builder state
  const [bSymbol, setBSymbol] = useState("GOLD");
  const [bSide, setBSide] = useState<"buy" | "sell">("buy");
  const [bEntry, setBEntry] = useState("2645");
  const [bSl, setBSl] = useState("2630");
  const [bTp, setBTp] = useState("2675");
  const [bNote, setBNote] = useState("H4 trend continuation setup");
  const [built, setBuilt] = useState<any>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (initialInput) {
      setInputText(initialInput);
      setTab("parse");
    }
  }, [initialInput]);

  useEffect(() => {
    if (!open || !token || !activeWorkspace || !initialInput) return;
    setError(null);
    cyrvantaApi
      .tapParse(token, activeWorkspace.id, initialInput)
      .then((res) => setParsed(res))
      .catch((e: any) => setError(e?.message || "Failed to decode Tap-to-Trade link."));
  }, [open, token, activeWorkspace, initialInput]);

  if (!open) return null;

  async function handleParse(txt = inputText) {
    if (!token || !activeWorkspace || !txt.trim()) return;
    setBusy(true);
    setError(null);
    setExecResult(null);
    setExplicitConfirm(false);
    try {
      const res = await cyrvantaApi.tapParse(token, activeWorkspace.id, txt);
      setParsed(res);
    } catch (e: any) {
      setParsed(null);
      setError(e?.message || "Unable to parse signal.");
    } finally {
      setBusy(false);
    }
  }

  async function handleExecute() {
    if (!token || !activeWorkspace || !parsed?.parsed || !explicitConfirm) return;
    setBusy(true);
    setError(null);
    try {
      const p = parsed.parsed;
      const res = await cyrvantaApi.tapExecute(token, activeWorkspace.id, {
        symbol: p.resolved_symbol,
        side: p.side,
        stop_loss: p.stop_loss,
        take_profit: p.take_profit,
        explicit_confirmed: true,
        note: p.note || "Tap-to-Trade signal",
      });
      setExecResult(res);
    } catch (e: any) {
      setError(e?.message || "Tap-to-Trade execution rejected.");
    } finally {
      setBusy(false);
    }
  }

  async function handleBuild() {
    if (!token || !activeWorkspace) return;
    setBusy(true);
    setError(null);
    try {
      const res = await cyrvantaApi.tapBuild(token, activeWorkspace.id, {
        symbol: bSymbol,
        side: bSide,
        entry_price: bEntry ? Number(bEntry) : null,
        stop_loss: Number(bSl),
        take_profit: Number(bTp),
        note: bNote,
      });
      setBuilt(res);
    } catch (e: any) {
      setError(e?.message || "Unable to build signal link.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Tap-to-Trade Signal Parser and Builder"
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 80,
        background: "rgba(4, 12, 24, 0.78)",
        backdropFilter: "blur(6px)",
        display: "grid",
        placeItems: "center",
        padding: 16,
      }}
    >
      <div
        className="cy-card cy-animate-in"
        onClick={(e) => e.stopPropagation()}
        style={{ width: "100%", maxWidth: 640, maxHeight: "92vh", overflowY: "auto" }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
          <div>
            <h2 style={{ margin: 0, fontSize: 17, display: "flex", alignItems: "center", gap: 8 }}>
              <Zap size={17} color="#00D5EB" /> Tap-to-Trade Signal Parser &amp; Builder
            </h2>
            <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 2 }}>
              Decision-support execution with alias resolution, automatic risk sizing &amp; mandatory confirmation.
            </div>
          </div>
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ padding: 6 }}
            aria-label="Close Tap-to-Trade modal"
            onClick={onClose}
          >
            <X size={15} />
          </button>
        </div>

        <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
          <button
            type="button"
            className={`cy-btn ${tab === "parse" ? "cy-btn-primary" : "cy-btn-secondary"}`}
            style={{ padding: "6px 12px", fontSize: 12.5 }}
            onClick={() => setTab("parse")}
          >
            <Zap size={13} /> Parse &amp; Trade Signal
          </button>
          <button
            type="button"
            className={`cy-btn ${tab === "build" ? "cy-btn-primary" : "cy-btn-secondary"}`}
            style={{ padding: "6px 12px", fontSize: 12.5 }}
            onClick={() => setTab("build")}
          >
            <Link2 size={13} /> Build Shareable Link
          </button>
        </div>

        {error && (
          <div
            style={{
              padding: 10,
              borderRadius: 8,
              background: "rgba(239,68,68,0.14)",
              border: "1px solid rgba(239,68,68,0.4)",
              color: "#FCA5A5",
              fontSize: 12.5,
              marginBottom: 12,
            }}
          >
            {error}
          </div>
        )}

        {tab === "parse" ? (
          <div style={{ display: "grid", gap: 12 }}>
            <div>
              <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                Paste Free-Text Signal or Encoded Tap-to-Trade Link
              </label>
              <textarea
                className="cy-input"
                rows={2}
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                placeholder="BUY GOLD 2645 SL 2630 TP 2675"
              />
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                {SAMPLE_SIGNALS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    className="cy-btn cy-btn-secondary"
                    style={{ padding: "3px 8px", fontSize: 10.5 }}
                    onClick={() => {
                      setInputText(s);
                      handleParse(s);
                    }}
                  >
                    {s.split(" ").slice(0, 2).join(" ")}
                  </button>
                ))}
              </div>
            </div>

            <button
              type="button"
              className="cy-btn cy-btn-primary"
              disabled={busy}
              onClick={() => handleParse()}
            >
              {busy ? "Parsing & Calculating Risk-Throttled Lots..." : "Parse Signal & Preview Risk"}
            </button>

            {parsed?.parsed && (
              <div className="cy-card-elevated" style={{ display: "grid", gap: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <strong style={{ fontSize: 16 }}>{parsed.parsed.resolved_symbol}</strong>
                    <span className={`cy-badge ${parsed.parsed.side === "buy" ? "cy-badge-green" : "cy-badge-red"}`}>
                      {String(parsed.parsed.side).toUpperCase()}
                    </span>
                    {parsed.parsed.alias_applied && (
                      <span className="cy-badge cy-badge-cyan">
                        ALIAS: {parsed.parsed.raw_symbol_token} → {parsed.parsed.resolved_symbol}
                      </span>
                    )}
                  </div>
                  <span style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                    Live: <strong>{parsed.live_market_price}</strong> · Spread {parsed.live_spread_pips}p
                  </span>
                </div>

                <div style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gap: 8, fontSize: 12 }}>
                  <div>
                    <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>STOP LOSS</div>
                    <strong style={{ color: "#F87171" }}>{parsed.parsed.stop_loss}</strong>
                  </div>
                  <div>
                    <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>TAKE PROFIT</div>
                    <strong style={{ color: "#4ADE80" }}>{parsed.parsed.take_profit}</strong>
                  </div>
                  <div>
                    <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>RISK-SIZED LOTS</div>
                    <strong style={{ color: "#00D5EB" }}>{parsed.sizing?.lots ?? 0}</strong>
                  </div>
                  <div>
                    <div style={{ fontSize: 10, color: "var(--cy-text-secondary)" }}>RISK / R:R</div>
                    <strong>
                      ${parsed.sizing?.risk_usd ?? 0} · {parsed.parsed.risk_reward_ratio}R
                    </strong>
                  </div>
                </div>

                {(parsed.warnings ?? []).length > 0 && (
                  <div
                    style={{
                      padding: 9,
                      borderRadius: 8,
                      background: "rgba(245,158,11,0.12)",
                      border: "1px solid rgba(245,158,11,0.35)",
                      fontSize: 11.5,
                      color: "#FCD34D",
                      display: "grid",
                      gap: 4,
                    }}
                  >
                    {parsed.warnings.map((w: string, i: number) => (
                      <div key={i} style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <ShieldAlert size={13} /> {w}
                      </div>
                    ))}
                  </div>
                )}

                <label style={{ display: "flex", alignItems: "flex-start", gap: 8, fontSize: 12, cursor: "pointer" }}>
                  <input
                    type="checkbox"
                    checked={explicitConfirm}
                    onChange={(e) => setExplicitConfirm(e.target.checked)}
                    style={{ marginTop: 2 }}
                  />
                  <span>
                    I explicitly confirm submitting this{" "}
                    <strong>{String(activeWorkspace?.trading_environment || "demo").toUpperCase()}</strong> order
                    subject to CYRVANTA&apos;s server-side Risk Engine, Drawdown Throttle, and spread limits.
                  </span>
                </label>

                <button
                  type="button"
                  disabled={!explicitConfirm || busy}
                  className={`cy-btn ${parsed.parsed.side === "buy" ? "cy-btn-buy" : "cy-btn-sell"}`}
                  onClick={handleExecute}
                >
                  {busy
                    ? "Validating Risk Engine..."
                    : `Confirm & Execute ${String(parsed.parsed.side).toUpperCase()} ${parsed.parsed.resolved_symbol}`}
                </button>
              </div>
            )}

            {execResult && (
              <div
                className="cy-card-elevated"
                style={{
                  borderColor: execResult.risk_approval?.approved ? "rgba(34,197,94,0.5)" : "rgba(239,68,68,0.5)",
                  fontSize: 12.5,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700 }}>
                  <CheckCircle2 size={15} color={execResult.risk_approval?.approved ? "#4ADE80" : "#F87171"} />
                  {execResult.risk_approval?.approved
                    ? `Order Filled @ ${execResult.execution?.fill_price} (${execResult.execution?.filled_lots} lots · Desk: ${execResult.desk_id})`
                    : `Risk Engine Rejected: ${(execResult.risk_approval?.rejection_reasons || []).join(" · ")}`}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            <div className="cy-grid-2" style={{ gap: 10 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Symbol or Alias</label>
                <input className="cy-input" value={bSymbol} onChange={(e) => setBSymbol(e.target.value)} placeholder="GOLD, NAS100, EURUSD" />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Direction</label>
                <select className="cy-select" value={bSide} onChange={(e) => setBSide(e.target.value as "buy" | "sell")}>
                  <option value="buy">BUY / LONG</option>
                  <option value="sell">SELL / SHORT</option>
                </select>
              </div>
            </div>
            <div className="cy-grid-3" style={{ gap: 10 }}>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Entry (Optional)</label>
                <input className="cy-input" value={bEntry} onChange={(e) => setBEntry(e.target.value)} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Stop Loss</label>
                <input className="cy-input" value={bSl} onChange={(e) => setBSl(e.target.value)} />
              </div>
              <div>
                <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Take Profit</label>
                <input className="cy-input" value={bTp} onChange={(e) => setBTp(e.target.value)} />
              </div>
            </div>
            <div>
              <label style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>Decision-Support Note</label>
              <input className="cy-input" value={bNote} onChange={(e) => setBNote(e.target.value)} />
            </div>
            <button type="button" className="cy-btn cy-btn-primary" disabled={busy} onClick={handleBuild}>
              {busy ? "Encoding Shareable Link..." : "Generate Shareable Tap-to-Trade Link"}
            </button>
            {built && (
              <div className="cy-card-elevated" style={{ fontSize: 12, display: "grid", gap: 8 }}>
                <div>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>Formatted Signal Text</div>
                  <code style={{ color: "#E2E8F0" }}>{built.formatted_text}</code>
                </div>
                <div>
                  <div style={{ fontSize: 10.5, color: "var(--cy-text-secondary)" }}>Shareable Encoded Link</div>
                  <code style={{ color: "#00D5EB", wordBreak: "break-all" }}>
                    {typeof window !== "undefined" ? `${window.location.origin}${built.shareable_path}` : built.shareable_path}
                  </code>
                </div>
                <button
                  type="button"
                  className="cy-btn cy-btn-secondary"
                  style={{ padding: "6px 10px", fontSize: 11.5 }}
                  onClick={() => {
                    const url =
                      typeof window !== "undefined"
                        ? `${window.location.origin}${built.shareable_path}`
                        : built.shareable_path;
                    navigator.clipboard?.writeText(url);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1800);
                  }}
                >
                  <Copy size={12} /> {copied ? "Copied Shareable URL!" : "Copy Shareable URL"}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
