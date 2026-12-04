"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ShieldCheck, ShieldAlert, ArrowLeft } from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { cyrvantaApi } from "@/services/apiClient";

export default function PublicVerifyPassportPage() {
  const params = useParams<{ id: string }>();
  const passportId = params?.id || "";
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!passportId) return;
    cyrvantaApi
      .verifyPassport(passportId)
      .then((res) => setData(res))
      .catch((e: any) => setError(e?.message || "Passport ID not found or expired."))
      .finally(() => setLoading(false));
  }, [passportId]);

  return (
    <div style={{ minHeight: "100vh", padding: "32px 20px", maxWidth: 820, margin: "0 auto" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 24 }}>
        <Link href="/">
          <CyrvantaLogo size={34} showWordmark showTagline />
        </Link>
        <Link href="/dashboard" className="cy-btn cy-btn-secondary" style={{ fontSize: 12.5 }}>
          <ArrowLeft size={14} /> Open Workspace
        </Link>
      </div>

      {loading ? (
        <div className="cy-card">
          <CyrvantaLoader label={`Verifying SHA-256 cryptographic ledger chain for Passport ${passportId}...`} />
        </div>
      ) : error ? (
        <div className="cy-card" style={{ borderColor: "rgba(239,68,68,0.45)" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, color: "#FCA5A5", marginBottom: 8 }}>
            <ShieldAlert size={20} />
            <strong>Verification Failed</strong>
          </div>
          <p style={{ margin: 0, fontSize: 13, color: "var(--cy-text-secondary)" }}>{error}</p>
        </div>
      ) : (
        <div className="cy-card cy-animate-in">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
            <div>
              <div style={{ fontSize: 11, letterSpacing: "0.1em", color: "#00D5EB", fontWeight: 700 }}>
                PUBLIC CRYPTOGRAPHIC STRATEGY PASSPORT
              </div>
              <h1 style={{ margin: "4px 0 0", fontSize: 22 }}>{data?.passport_id}</h1>
            </div>
            <span className={`cy-badge ${data?.chain_intact ? "cy-badge-green" : "cy-badge-red"}`}>
              <ShieldCheck size={13} />
              {data?.chain_intact ? "SHA-256 CHAIN VERIFIED INTACT" : "TAMPERING DETECTED"}
            </span>
          </div>

          <div className="cy-grid-4" style={{ marginTop: 18 }}>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Environment</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>{String(data?.environment || "DEMO").toUpperCase()}</div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Total Trades Audited</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>{data?.total_trades ?? 0}</div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Ledger Chain Links</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>{data?.chain_length ?? 0}</div>
            </div>
            <div className="cy-card-elevated">
              <div style={{ fontSize: 11, color: "var(--cy-text-secondary)" }}>Win Rate</div>
              <div style={{ fontSize: 18, fontWeight: 700, marginTop: 4 }}>{data?.win_rate_pct ?? 0}%</div>
            </div>
          </div>

          <div className="cy-card-elevated" style={{ marginTop: 14, fontSize: 12 }}>
            <div style={{ color: "var(--cy-text-secondary)", marginBottom: 4 }}>Head SHA-256 Hash Anchor</div>
            <code style={{ color: "#38BDF8", wordBreak: "break-all" }}>{data?.head_hash || "GENESIS"}</code>
          </div>
          <p style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", marginTop: 14, marginBottom: 0 }}>
            Verified directly against CYRVANTA&apos;s append-only hash-chained execution ledger. Past simulated or demo
            performance does not guarantee future live market results.
          </p>
        </div>
      )}
    </div>
  );
}
