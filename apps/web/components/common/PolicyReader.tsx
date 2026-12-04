"use client";

import React, { useEffect, useState } from "react";
import { FileText, ShieldCheck, BookOpen } from "lucide-react";
import { cyrvantaApi } from "@/services/apiClient";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";

interface PolicyDocPayload {
  policy_key: string;
  title: string;
  version: string;
  status: string;
  doc_path: string;
  word_count: number;
  content_markdown: string;
}

/**
 * Clean, zero-dependency Markdown renderer for official CYRVANTA policy documents.
 */
function renderPolicyMarkdown(md: string) {
  const lines = md.split("\n");
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyPrefix: number) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul
        key={`ul-${keyPrefix}`}
        style={{
          margin: "6px 0 12px",
          paddingLeft: 20,
          display: "flex",
          flexDirection: "column",
          gap: 6,
          color: "#CBD5E1",
          fontSize: 13.5,
          lineHeight: 1.65,
        }}
      >
        {listItems.map((item, idx) => (
          <li key={idx} dangerouslySetInnerHTML={{ __html: formatInline(item) }} />
        ))}
      </ul>,
    );
    listItems = [];
  };

  const formatInline = (text: string) =>
    text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\*\*(.+?)\*\*/g, '<strong style="color:#F8FAFC">$1</strong>')
      .replace(/`([^`]+)`/g, '<code style="background:rgba(0,213,235,0.12);color:#38E8FF;padding:1px 5px;border-radius:4px;font-size:12px">$1</code>');

  lines.forEach((rawLine, idx) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(idx);
      return;
    }
    if (line === "---") {
      flushList(idx);
      blocks.push(
        <hr key={`hr-${idx}`} style={{ border: "none", borderTop: "1px solid var(--cy-border-subtle)", margin: "14px 0" }} />,
      );
      return;
    }
    if (line.startsWith("# ")) {
      flushList(idx);
      blocks.push(
        <h2
          key={`h1-${idx}`}
          style={{ margin: "0 0 8px", fontSize: 20, fontFamily: "var(--cy-font-display)", color: "#F8FAFC" }}
        >
          {line.slice(2)}
        </h2>,
      );
      return;
    }
    if (line.startsWith("## ")) {
      flushList(idx);
      blocks.push(
        <h3
          key={`h2-${idx}`}
          style={{ margin: "18px 0 8px", fontSize: 15.5, color: "#38E8FF", fontFamily: "var(--cy-font-display)" }}
        >
          {line.slice(3)}
        </h3>,
      );
      return;
    }
    if (line.startsWith("- ") || /^\d+\.\s/.test(line)) {
      listItems.push(line.replace(/^(-\s|\d+\.\s)/, ""));
      return;
    }
    if (line.startsWith("|")) {
      flushList(idx);
      if (/^\|[\s-:|]+\|$/.test(line)) return;
      const cells = line
        .split("|")
        .slice(1, -1)
        .map((c) => c.trim());
      blocks.push(
        <div
          key={`tbl-${idx}`}
          style={{
            display: "grid",
            gridTemplateColumns: `repeat(${Math.max(1, cells.length)}, minmax(0, 1fr))`,
            gap: 8,
            padding: "7px 10px",
            borderBottom: "1px solid rgba(30,58,95,0.5)",
            fontSize: 12.5,
            color: "#CBD5E1",
          }}
        >
          {cells.map((c, ci) => (
            <span key={ci} dangerouslySetInnerHTML={{ __html: formatInline(c) }} />
          ))}
        </div>,
      );
      return;
    }
    flushList(idx);
    blocks.push(
      <p
        key={`p-${idx}`}
        style={{ margin: "0 0 10px", fontSize: 13.5, color: "#CBD5E1", lineHeight: 1.68 }}
        dangerouslySetInnerHTML={{ __html: formatInline(line) }}
      />,
    );
  });
  flushList(lines.length);
  return blocks;
}

export function PolicyReader({ initialKey = "terms_of_service" }: { initialKey?: string }) {
  const [registry, setRegistry] = useState<any>(null);
  const [activeKey, setActiveKey] = useState<string>(initialKey);
  const [doc, setDoc] = useState<PolicyDocPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const selectPolicy = (key: string) => {
    setActiveKey(key);
    if (typeof window !== "undefined" && window.location.pathname === "/legal") {
      const url = new URL(window.location.href);
      url.searchParams.set("doc", key);
      window.history.replaceState(null, "", url.toString());
    }
  };

  useEffect(() => {
    cyrvantaApi
      .policies()
      .then((res) => setRegistry(res))
      .catch(() => {});
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    cyrvantaApi
      .policyDocument(activeKey)
      .then((res) => {
        if (active) setDoc(res);
      })
      .catch((e: any) => {
        if (active) setError(e?.message || "Failed to load policy document.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [activeKey]);

  const docEntries = Object.entries(registry?.documents ?? {}) as [string, any][];

  const fallbackDocs: [string, { title: string; version: string }][] = [
    ["terms_of_service", { title: "Terms of Service", version: "1.0.0" }],
    ["privacy_policy", { title: "Privacy Policy", version: "1.0.0" }],
    ["cookie_policy", { title: "Cookie Policy", version: "1.0.0" }],
    ["risk_disclosure", { title: "Risk Disclosure", version: "1.0.0" }],
    ["acceptable_use_policy", { title: "Acceptable Use Policy", version: "1.0.0" }],
    ["automated_trading_disclosure", { title: "Automated Trading Disclosure", version: "1.0.0" }],
    ["broker_connection_agreement", { title: "Broker Connection Agreement", version: "1.0.0" }],
  ];
  const activeEntries = docEntries.length > 0 ? docEntries : fallbackDocs;

  return (
    <div style={{ display: "grid", gridTemplateColumns: "minmax(220px, 260px) minmax(0, 1fr)", gap: 16 }} className="cy-policy-grid">
      <style>{`@media (max-width: 860px) { .cy-policy-grid { grid-template-columns: 1fr !important; } }`}</style>

      {/* Policy Directory */}
      <div className="cy-card" style={{ padding: 14, alignSelf: "start" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
          <BookOpen size={15} color="#00D5EB" />
          <strong style={{ fontSize: 13.5 }}>Policy Registry ({activeEntries.length})</strong>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
          {activeEntries.map(([key, meta]) => {
            const selected = key === activeKey;
            return (
              <button
                key={key}
                type="button"
                onClick={() => selectPolicy(key)}
                style={{
                  textAlign: "left",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 8,
                  padding: "9px 10px",
                  borderRadius: 9,
                  cursor: "pointer",
                  fontSize: 12.5,
                  fontWeight: selected ? 700 : 500,
                  background: selected ? "rgba(0, 213, 235, 0.16)" : "rgba(19, 41, 71, 0.4)",
                  border: selected ? "1px solid rgba(0, 213, 235, 0.45)" : "1px solid transparent",
                  color: selected ? "#F8FAFC" : "#CBD5E1",
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
                  <FileText size={13} color={selected ? "#00D5EB" : "#94A3B8"} />
                  {meta.title}
                </span>
                <span style={{ fontSize: 10.5, color: "#94A3B8" }}>Active Policy</span>
              </button>
            );
          })}
        </div>

        {registry && (
          <div
            className="cy-card-elevated"
            style={{ marginTop: 12, fontSize: 11.5, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}
          >
            <div><strong>Min Age:</strong> {registry.minimum_age}+ years</div>
            <div><strong>Restricted:</strong> {(registry.restricted_countries ?? []).join(", ")}</div>
          </div>
        )}
      </div>

      {/* Policy Document Viewer */}
      <div className="cy-card" style={{ padding: 20 }}>
        {loading ? (
          <CyrvantaLoader compact label="Loading full policy document..." />
        ) : error ? (
          <div style={{ color: "#FCA5A5", fontSize: 13 }}>{error}</div>
        ) : doc ? (
          <>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 8,
                paddingBottom: 12,
                marginBottom: 14,
                borderBottom: "1px solid var(--cy-border-subtle)",
              }}
            >
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <span className="cy-badge cy-badge-cyan">Governance Standard</span>
                <span className="cy-badge cy-badge-amber">
                  {doc.status.replaceAll("_", " ")}
                </span>
                <span style={{ fontSize: 11.5, color: "var(--cy-text-secondary)" }}>
                  {doc.word_count} words · <code>{doc.doc_path}</code>
                </span>
              </div>
              <span style={{ fontSize: 11.5, color: "#4ADE80", display: "inline-flex", alignItems: "center", gap: 5 }}>
                <ShieldCheck size={13} /> Served Live From Policy Source
              </span>
            </div>

            <div>{renderPolicyMarkdown(doc.content_markdown)}</div>
          </>
        ) : null}
      </div>
    </div>
  );
}
