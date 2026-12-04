import React from "react";
import Link from "next/link";
import { Compass } from "lucide-react";

export default function NotFoundPage() {
  return (
    <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 24 }}>
      <div className="cy-card" style={{ maxWidth: 440, width: "100%", textAlign: "center" }}>
        <div style={{ display: "flex", justifyContent: "center", marginBottom: 12 }}>
          <Compass size={34} color="#00D5EB" />
        </div>
        <div style={{ fontSize: 12, color: "#00D5EB", fontWeight: 700, letterSpacing: "0.08em" }}>
          404 · ROUTE NOT FOUND
        </div>
        <h1 style={{ margin: "6px 0 8px", fontSize: 22 }}>Terminal Page Unavailable</h1>
        <p style={{ margin: "0 0 18px", fontSize: 13, color: "var(--cy-text-secondary)", lineHeight: 1.5 }}>
          The requested CYRVANTA route does not exist or has moved.
        </p>
        <div style={{ display: "flex", gap: 10, justifyContent: "center", flexWrap: "wrap" }}>
          <Link href="/dashboard" className="cy-btn cy-btn-primary">
            Open Dashboard
          </Link>
          <Link href="/" className="cy-btn cy-btn-secondary">
            Homepage
          </Link>
        </div>
      </div>
    </div>
  );
}
