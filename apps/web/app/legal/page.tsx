"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { cyrvantaApi } from "@/services/apiClient";

export default function LegalPoliciesPage() {
  const [policies, setPolicies] = useState<any>(null);

  useEffect(() => {
    cyrvantaApi.policies().then(setPolicies).catch(() => setPolicies(null));
  }, []);

  const docs = policies?.documents ? Object.entries(policies.documents) : [];

  return (
    <div style={{ maxWidth: 920, margin: "0 auto", padding: "32px 20px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 24 }}>
        <CyrvantaLogo size={32} showWordmark />
        <Link href="/" className="cy-btn cy-btn-secondary">← Back to Homepage</Link>
      </div>
      <div className="cy-card">
        <span className="cy-badge cy-badge-amber">ENGINEERING DRAFTS — PENDING LEGAL COUNSEL REVIEW</span>
        <h1 style={{ fontFamily: "var(--cy-font-display)", margin: "12px 0 8px" }}>
          Account Policies & Customer Protection Framework
        </h1>
        <p style={{ color: "var(--cy-text-secondary)", fontSize: 13.5, lineHeight: 1.6 }}>
          Minimum age requirement: <strong>{policies?.minimum_age ?? 18}+</strong> · Restricted jurisdictions enforced at registration:{" "}
          <code>{(policies?.restricted_countries ?? ["KP", "IR", "SY", "CU"]).join(", ")}</code>.
          CYRVANTA does not claim regulatory certification without formal counsel review.
        </p>

        <div style={{ display: "grid", gap: 10, marginTop: 18 }}>
          {docs.map(([key, meta]: [string, any]) => (
            <div key={key} className="cy-card-elevated" style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
              <div>
                <div style={{ fontWeight: 700 }}>{meta.title}</div>
                <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>
                  Source: <code>{meta.doc_path}</code>
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <span className="cy-badge cy-badge-cyan">v{meta.version}</span>
                <span className="cy-badge cy-badge-neutral">{meta.status}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
