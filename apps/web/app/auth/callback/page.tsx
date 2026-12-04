"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { useAuth } from "@/hooks/useAuth";

export default function OAuthCallbackPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const url = new URL(window.location.href);
    const queryErr = url.searchParams.get("error");
    if (queryErr) {
      setError(`Google Sign-In returned: ${queryErr.replace(/_/g, " ")}.`);
      return;
    }
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const accessToken = hashParams.get("access_token");
    const refreshToken = hashParams.get("refresh_token");
    if (!accessToken) {
      setError("No verified authentication token received from Google OAuth callback.");
      return;
    }
    // Strip token fragment immediately from browser URL bar & history
    window.history.replaceState(null, "", "/auth/callback");
    setSession(accessToken, refreshToken)
      .then(() => router.replace("/dashboard"))
      .catch((e: any) => setError(e?.message || "Failed to initialize CYRVANTA session."));
  }, [router, setSession]);

  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 24 }}>
      <div className="cy-card" style={{ maxWidth: 420, width: "100%", textAlign: "center" }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 14 }}>
          <CyrvantaLogo size={36} showWordmark />
        </div>
        {error ? (
          <>
            <div style={{ color: "#FCA5A5", fontSize: 13, marginBottom: 16 }}>{error}</div>
            <Link href="/auth/login" className="cy-btn cy-btn-primary">
              Return to Sign In
            </Link>
          </>
        ) : (
          <CyrvantaLoader label="Verifying Google OAuth identity & initializing isolated Demo workspace..." />
        )}
      </div>
    </div>
  );
}
