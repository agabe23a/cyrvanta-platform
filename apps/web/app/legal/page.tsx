"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { PolicyReader } from "@/components/common/PolicyReader";

export default function LegalPoliciesPage() {
  const [initialDoc, setInitialDoc] = useState("terms_of_service");

  useEffect(() => {
    if (typeof window !== "undefined") {
      const q = new URLSearchParams(window.location.search).get("doc");
      if (q) setInitialDoc(q);
    }
  }, []);

  return (
    <div style={{ maxWidth: 1180, margin: "0 auto", padding: "28px 20px 64px" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: 12,
          marginBottom: 22,
        }}
      >
        <Link href="/">
          <CyrvantaLogo size={32} showWordmark showTagline />
        </Link>
        <div style={{ display: "flex", gap: 8 }}>
          <Link href="/settings" className="cy-btn cy-btn-secondary" style={{ fontSize: 13 }}>
            Settings Hub
          </Link>
          <Link href="/" className="cy-btn cy-btn-secondary" style={{ fontSize: 13 }}>
            ← Back to Homepage
          </Link>
        </div>
      </div>

      <div className="cy-card" style={{ marginBottom: 18 }}>
        <span className="cy-badge cy-badge-amber">
          COMPREHENSIVE POLICY DRAFTS — PENDING EXTERNAL LEGAL COUNSEL REVIEW
        </span>
        <h1 style={{ fontFamily: "var(--cy-font-display)", margin: "10px 0 6px", fontSize: 26 }}>
          CYRVANTA Legal, Risk Disclosure & Governance Centre
        </h1>
        <p style={{ margin: 0, color: "var(--cy-text-secondary)", fontSize: 13.5, lineHeight: 1.6 }}>
          Full structured policy documentation covering platform terms, data privacy, cookies,
          leveraged trading risk, acceptable use, automated execution governance, and third-party
          MetaTrader 5 broker connections. Every document below is served directly from source.
        </p>
      </div>

      <PolicyReader key={initialDoc} initialKey={initialDoc} />
    </div>
  );
}
