"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  LayoutDashboard,
  Radar,
  ArrowLeftRight,
  Briefcase,
  Globe2,
  CalendarDays,
  Newspaper,
  Cpu,
  FlaskConical,
  Sparkles,
  ShieldAlert,
  BarChart3,
  Activity,
  UserCog,
  LogOut,
  Search,
  Menu,
  X,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { StartupSequence } from "@/components/motion/StartupSequence";
import { useAuth } from "@/hooks/useAuth";

const NAV_ITEMS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/radar", label: "CYRVANTA Radar", icon: Radar },
  { href: "/trade", label: "Trade", icon: ArrowLeftRight },
  { href: "/portfolio", label: "Portfolio", icon: Briefcase },
  { href: "/markets", label: "Global Markets", icon: Globe2 },
  { href: "/calendar", label: "Economic Calendar", icon: CalendarDays },
  { href: "/news", label: "News Intelligence", icon: Newspaper },
  { href: "/strategies", label: "Strategies & Arena", icon: Cpu },
  { href: "/simulation", label: "Simulation Lab", icon: FlaskConical },
  { href: "/analyst", label: "AI Market Analyst", icon: Sparkles },
  { href: "/risk", label: "Risk Centre", icon: ShieldAlert },
  { href: "/analytics", label: "Analytics & Journal", icon: BarChart3 },
  { href: "/observatory", label: "System Observatory", icon: Activity },
  { href: "/account", label: "Account & IAM", icon: UserCog },
];

// Exact 5 primary mobile destinations per Module 8 specification
const MOBILE_PRIMARY = [
  { href: "/dashboard", label: "Home", icon: LayoutDashboard },
  { href: "/radar", label: "Radar", icon: Radar },
  { href: "/trade", label: "Trade", icon: ArrowLeftRight },
  { href: "/portfolio", label: "Portfolio", icon: Briefcase },
  { href: "/account", label: "Account", icon: UserCog },
];

export function AppShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const {
    user,
    token,
    workspaces,
    activeWorkspace,
    loading,
    startupDone,
    markStartupDone,
    selectWorkspace,
    logout,
    provisionQuickDemo,
  } = useAuth();
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoErr, setDemoErr] = useState<string | null>(null);

  const filteredNav = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return NAV_ITEMS;
    return NAV_ITEMS.filter((i) => i.label.toLowerCase().includes(q));
  }, [query]);

  if (!startupDone) {
    return <StartupSequence onComplete={markStartupDone} />;
  }

  if (loading) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 24 }}>
        <div className="cy-card" style={{ textAlign: "center", minWidth: 280 }}>
          <CyrvantaLogo size={36} showWordmark />
          <p style={{ color: "var(--cy-text-secondary)", marginTop: 12, fontSize: 13 }}>
            Loading workspace session...
          </p>
        </div>
      </div>
    );
  }

  if (!token || !user || !activeWorkspace) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          padding: 24,
          background: "radial-gradient(circle at 50% 25%, #0F2747 0%, #071426 68%)",
        }}
      >
        <div className="cy-card cy-animate-in" style={{ maxWidth: 460, width: "100%", textAlign: "center" }}>
          <div style={{ display: "flex", justifyContent: "center", marginBottom: 18 }}>
            <CyrvantaLogo size={42} showWordmark showTagline />
          </div>
          <h1 style={{ fontSize: 20, margin: "0 0 8px", fontFamily: "var(--cy-font-display)" }}>
            Sign in to Access CYRVANTA Workspace
          </h1>
          <p style={{ color: "var(--cy-text-secondary)", fontSize: 13, marginBottom: 20, lineHeight: 1.5 }}>
            All trading tools, CYRVANTA Radar, Economic Intelligence, Risk Centre, and Simulation
            Lab operate inside an isolated, authenticated <strong>DEMO</strong> workspace.
          </p>
          {demoErr && (
            <div
              style={{
                background: "rgba(239,68,68,0.14)",
                border: "1px solid rgba(239,68,68,0.4)",
                borderRadius: 10,
                padding: 10,
                marginBottom: 14,
                fontSize: 12,
                color: "#FCA5A5",
              }}
            >
              {demoErr}
            </div>
          )}
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <button
              type="button"
              className="cy-btn cy-btn-primary"
              disabled={demoBusy}
              onClick={async () => {
                setDemoBusy(true);
                setDemoErr(null);
                try {
                  await provisionQuickDemo();
                } catch (e: any) {
                  setDemoErr(e?.message || "Unable to connect to backend API on port 8000.");
                } finally {
                  setDemoBusy(false);
                }
              }}
            >
              {demoBusy ? "Provisioning Demo Workspace..." : "Launch Instant Interactive Demo Workspace"}
            </button>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <Link href="/auth/login" className="cy-btn cy-btn-secondary">
                Sign In
              </Link>
              <Link href="/auth/register" className="cy-btn cy-btn-secondary">
                Create Account
              </Link>
            </div>
            <Link href="/" style={{ fontSize: 12, color: "var(--cy-text-secondary)", marginTop: 6 }}>
              ← Return to Public Homepage
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="cy-shell">
      {/* Desktop Collapsible Sidebar */}
      <aside className="cy-sidebar" aria-label="Primary Sidebar Navigation">
        <Link href="/dashboard" style={{ padding: "4px 8px 18px", display: "block" }}>
          <CyrvantaLogo size={30} showWordmark />
        </Link>
        <div style={{ padding: "0 8px 12px" }}>
          <span className="cy-badge cy-badge-cyan" style={{ width: "100%", justifyContent: "center" }}>
            DEMO ENVIRONMENT ONLY
          </span>
        </div>
        <nav style={{ display: "flex", flexDirection: "column", gap: 3, flex: 1 }}>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 10,
                  padding: "9px 11px",
                  borderRadius: 10,
                  fontSize: 13.5,
                  fontWeight: active ? 700 : 500,
                  background: active
                    ? "linear-gradient(90deg, rgba(0,213,235,0.2) 0%, rgba(30,107,241,0.14) 100%)"
                    : "transparent",
                  border: active ? "1px solid rgba(0,213,235,0.4)" : "1px solid transparent",
                  color: active ? "#F8FAFC" : "var(--cy-text-secondary)",
                }}
              >
                <Icon size={16} color={active ? "#00D5EB" : "#94A3B8"} />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div
          style={{
            borderTop: "1px solid var(--cy-border-subtle)",
            paddingTop: 12,
            marginTop: 12,
            display: "flex",
            flexDirection: "column",
            gap: 8,
          }}
        >
          <div style={{ fontSize: 12, color: "var(--cy-text-secondary)", padding: "0 8px" }}>
            <div style={{ color: "#F8FAFC", fontWeight: 600 }}>{user.full_name}</div>
            <div style={{ fontSize: 11 }}>{user.email}</div>
          </div>
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ width: "100%", padding: "8px 12px", fontSize: 12.5 }}
            onClick={async () => {
              await logout();
              router.push("/");
            }}
          >
            <LogOut size={14} /> Sign Out
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="cy-main">
        <header className="cy-topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 9px" }}
              aria-label="Open secondary navigation menu"
              onClick={() => setDrawerOpen(true)}
            >
              <Menu size={16} />
            </button>
            <div>
              <h1 style={{ margin: 0, fontSize: 18, fontFamily: "var(--cy-font-display)" }}>{title}</h1>
              {subtitle && (
                <div style={{ fontSize: 12, color: "var(--cy-text-secondary)" }}>{subtitle}</div>
              )}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 12px", fontSize: 12.5 }}
              onClick={() => setSearchOpen(true)}
            >
              <Search size={14} />
              <span>Quick Jump</span>
              <span style={{ fontSize: 10, opacity: 0.65 }}>⌘K</span>
            </button>
            {workspaces.length > 0 && (
              <select
                aria-label="Select workspace"
                className="cy-select"
                style={{ width: "auto", padding: "7px 10px", fontSize: 12.5 }}
                value={activeWorkspace.id}
                onChange={(e) => selectWorkspace(e.target.value)}
              >
                {workspaces.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.trading_environment.toUpperCase()})
                  </option>
                ))}
              </select>
            )}
          </div>
        </header>

        <main className="cy-content cy-animate-in">{children}</main>
      </div>

      {/* Mobile Fixed 5-Tab Bottom Navigation */}
      <nav className="cy-mobile-nav" aria-label="Mobile Primary Navigation">
        {MOBILE_PRIMARY.map((item) => {
          const Icon = item.icon;
          const active = pathname === item.href;
          return (
            <Link
              key={item.href}
              href={item.href}
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 3,
                padding: "5px 2px",
                fontSize: 10.5,
                fontWeight: active ? 700 : 500,
                color: active ? "#00D5EB" : "#94A3B8",
              }}
            >
              <Icon size={18} />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>

      {/* Secondary Navigation Drawer (Calendar, News, Risk, Arena, Simulation, AI, Observatory) */}
      {drawerOpen && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 60,
            background: "rgba(3, 10, 22, 0.78)",
            display: "flex",
          }}
          onClick={() => setDrawerOpen(false)}
        >
          <div
            style={{
              width: 280,
              maxWidth: "85vw",
              background: "#08172b",
              borderRight: "1px solid var(--cy-border-subtle)",
              padding: 16,
              overflowY: "auto",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <CyrvantaLogo size={26} showWordmark />
              <button
                type="button"
                className="cy-btn cy-btn-secondary"
                style={{ padding: 6 }}
                onClick={() => setDrawerOpen(false)}
              >
                <X size={16} />
              </button>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setDrawerOpen(false)}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      padding: "10px 12px",
                      borderRadius: 10,
                      fontSize: 13.5,
                      background: active ? "rgba(0,213,235,0.16)" : "transparent",
                      color: active ? "#F8FAFC" : "#94A3B8",
                    }}
                  >
                    <Icon size={16} color={active ? "#00D5EB" : "#94A3B8"} />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Quick Jump Command Modal */}
      {searchOpen && (
        <div
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 70,
            background: "rgba(3, 10, 22, 0.78)",
            display: "grid",
            placeItems: "center",
            padding: 16,
          }}
          onClick={() => setSearchOpen(false)}
        >
          <div className="cy-card" style={{ width: "100%", maxWidth: 460 }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <Search size={16} color="#00D5EB" />
              <input
                autoFocus
                className="cy-input"
                placeholder="Jump to module (Radar, Calendar, Risk, Analyst, Simulation)..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4, maxHeight: 320, overflowY: "auto" }}>
              {filteredNav.map((item) => {
                const Icon = item.icon;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => {
                      setSearchOpen(false);
                      setQuery("");
                    }}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      padding: "9px 10px",
                      borderRadius: 8,
                      fontSize: 13.5,
                      background: "rgba(19,41,71,0.5)",
                    }}
                  >
                    <Icon size={15} color="#00D5EB" />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
