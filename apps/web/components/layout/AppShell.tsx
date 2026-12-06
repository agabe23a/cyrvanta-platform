"use client";

import React, { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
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
  BrainCircuit,
  ShieldAlert,
  BarChart3,
  Activity,
  Settings,
  UserCog,
  Scale,
  LogOut,
  Search,
  Menu,
  X,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  Zap,
  Gauge,
} from "lucide-react";
import { CyrvantaLogo } from "@/components/common/CyrvantaLogo";
import { CyrvantaLoader } from "@/components/motion/CyrvantaLoader";
import { useAuth } from "@/hooks/useAuth";

const TapToTradeModal = dynamic(
  () => import("@/components/trade/TapToTradeModal").then((m) => m.TapToTradeModal),
  { ssr: false },
);
import { useMotionPreference } from "@/hooks/useMotion";
import { useWorkspaceStream } from "@/hooks/useWorkspaceStream";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ size?: number; color?: string }>;
  matchPrefixes?: string[];
}

// Grouped non-scrolling desktop sidebar (3 logical groups, 10 items)
const SIDEBAR_GROUPS: { group: string; items: NavItem[] }[] = [
  {
    group: "Trading",
    items: [
      { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { href: "/radar", label: "CYRVANTA Radar", icon: Radar },
      { href: "/trade", label: "Trade & Calc", icon: ArrowLeftRight },
      { href: "/portfolio", label: "Portfolio", icon: Briefcase },
    ],
  },
  {
    group: "Intelligence",
    items: [
      {
        href: "/markets",
        label: "Markets & Macro",
        icon: Globe2,
        matchPrefixes: ["/markets", "/calendar", "/news"],
      },
      {
        href: "/strategies",
        label: "Strategies & Lab",
        icon: Cpu,
        matchPrefixes: ["/strategies", "/simulation"],
      },
      { href: "/analyst", label: "AI Analyst", icon: BrainCircuit },
    ],
  },
  {
    group: "Control",
    items: [
      { href: "/risk", label: "Risk & Guardrails", icon: ShieldAlert },
      { href: "/analytics", label: "Analytics & Passport", icon: BarChart3 },
      {
        href: "/settings",
        label: "Settings & APIs",
        icon: Settings,
        matchPrefixes: ["/settings", "/account", "/observatory"],
      },
    ],
  },
];

const ALL_JUMP_ITEMS: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/radar", label: "CYRVANTA Radar (112 Instruments & A+ Confluence)", icon: Radar },
  { href: "/trade", label: "Trade Desk, Devil's Advocate & FX Converter", icon: ArrowLeftRight },
  { href: "/portfolio", label: "Portfolio & Open Positions", icon: Briefcase },
  { href: "/markets", label: "Global Markets (112 Instruments) & Macro", icon: Globe2 },
  { href: "/calendar", label: "Economic Calendar & News Blackouts", icon: CalendarDays },
  { href: "/news", label: "News Intelligence Desk", icon: Newspaper },
  { href: "/strategies", label: "Institutional Strategies, Meta-Allocator & Arena", icon: Cpu },
  { href: "/simulation", label: "Monte Carlo, Walk-Forward & Tick Replay Lab", icon: FlaskConical },
  { href: "/analyst", label: "Market Analyst (Advisory)", icon: BrainCircuit },
  { href: "/risk", label: "Risk Centre, Prop Shield & Correlation Matrix", icon: ShieldAlert },
  { href: "/analytics", label: "Analytics, Trade Autopsy & Verified Passport", icon: BarChart3 },
  { href: "/settings", label: "Settings Hub (Top Brokers, Broker X-Ray, Webhooks, Launch Gate)", icon: Settings },
  { href: "/observatory", label: "System Observatory & 24/7 Engine", icon: Activity },
  { href: "/account", label: "Account & Security", icon: UserCog },
  { href: "/legal", label: "Legal & Compliance Policies", icon: Scale },
];

const MOBILE_PRIMARY = [
  { href: "/dashboard", label: "Home", icon: LayoutDashboard },
  { href: "/radar", label: "Radar", icon: Radar },
  { href: "/trade", label: "Trade", icon: ArrowLeftRight },
  { href: "/portfolio", label: "Portfolio", icon: Briefcase },
  { href: "/settings", label: "Settings", icon: Settings },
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
    selectWorkspace,
    logout,
    provisionQuickDemo,
  } = useAuth();
  const stream = useWorkspaceStream(token, activeWorkspace?.id ?? null);
  const { mode: motionMode, cycleMode: cycleMotionMode } = useMotionPreference();
  const [searchOpen, setSearchOpen] = useState(false);
  const [tapOpen, setTapOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoErr, setDemoErr] = useState<string | null>(null);
  const [verifyDismissed, setVerifyDismissed] = useState(false);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setSearchOpen(false);
        setDrawerOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // Close mobile drawer automatically on route change
  useEffect(() => {
    setDrawerOpen(false);
  }, [pathname]);

  const filteredNav = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return ALL_JUMP_ITEMS;
    return ALL_JUMP_ITEMS.filter((i) => i.label.toLowerCase().includes(q));
  }, [query]);

  if (loading) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 24 }}>
        <div className="cy-card" style={{ minWidth: 320 }}>
          <CyrvantaLoader label="Restoring workspace session..." />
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
            All 8 strategies, multi-provider real data failover, CYRVANTA Radar, Monte Carlo Lab,
            and Risk Centre operate inside an isolated, authenticated <strong>DEMO</strong> workspace.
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
              {demoBusy ? "Provisioning Isolated Demo Workspace..." : "Launch Instant Interactive Demo Workspace"}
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
      {/* Sticky Collapsible Desktop Sidebar (Pinned cleanly while page scrolls!) */}
      <aside
        className={`cy-sidebar ${sidebarCollapsed ? "cy-sidebar-collapsed" : ""}`}
        aria-label="Primary Sidebar Navigation"
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: sidebarCollapsed ? "center" : "space-between",
            padding: "2px 4px 10px",
          }}
        >
          <Link href="/dashboard" aria-label="CYRVANTA Home">
            <CyrvantaLogo size={28} showWordmark={!sidebarCollapsed} />
          </Link>
          {!sidebarCollapsed && (
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: 5 }}
              title="Collapse sidebar rail"
              aria-label="Collapse sidebar rail"
              onClick={() => setSidebarCollapsed(true)}
            >
              <PanelLeftClose size={14} />
            </button>
          )}
        </div>

        {sidebarCollapsed ? (
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ padding: 6, marginBottom: 10, width: "100%" }}
            title="Expand sidebar"
            aria-label="Expand sidebar"
            onClick={() => setSidebarCollapsed(false)}
          >
            <PanelLeftOpen size={14} />
          </button>
        ) : (
          <div style={{ padding: "0 4px 10px" }}>
            <span
              className={`cy-badge ${activeWorkspace.trading_environment === "live" ? "cy-badge-red" : "cy-badge-cyan"}`}
              style={{ width: "100%", justifyContent: "center", fontSize: 10 }}
            >
              {activeWorkspace.trading_environment === "live" ? "LIVE TRADING ACTIVE" : "DEMO SANDBOX"}
            </span>
          </div>
        )}

        <nav style={{ display: "flex", flexDirection: "column", gap: 10, flex: 1 }}>
          {SIDEBAR_GROUPS.map((section) => (
            <div key={section.group}>
              {!sidebarCollapsed && (
                <div
                  style={{
                    fontSize: 10,
                    fontWeight: 700,
                    letterSpacing: "0.1em",
                    textTransform: "uppercase",
                    color: "#64748B",
                    padding: "0 9px 4px",
                  }}
                >
                  {section.group}
                </div>
              )}
              <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                {section.items.map((item) => {
                  const Icon = item.icon;
                  const active =
                    pathname === item.href ||
                    Boolean(item.matchPrefixes?.some((p) => pathname?.startsWith(p)));
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      title={sidebarCollapsed ? item.label : undefined}
                      className={`cy-nav-link ${active ? "cy-nav-link-active" : ""}`}
                      style={{
                        justifyContent: sidebarCollapsed ? "center" : "flex-start",
                        color: active ? "#F8FAFC" : "var(--cy-text-secondary)",
                        border: active ? undefined : "1px solid transparent",
                      }}
                    >
                      <Icon size={15} color={active ? "#00D5EB" : "#94A3B8"} />
                      {!sidebarCollapsed && <span>{item.label}</span>}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        <div
          style={{
            borderTop: "1px solid var(--cy-border-subtle)",
            paddingTop: 10,
            marginTop: 10,
            display: "flex",
            flexDirection: "column",
            gap: 7,
          }}
        >
          {!sidebarCollapsed && (
            <div style={{ fontSize: 11.5, color: "var(--cy-text-secondary)", padding: "0 6px" }}>
              <div style={{ color: "#F8FAFC", fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {user.full_name}
              </div>
              <div style={{ fontSize: 10.5, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {user.email}
              </div>
            </div>
          )}
          <button
            type="button"
            className="cy-btn cy-btn-secondary"
            style={{ width: "100%", padding: "7px 8px", fontSize: 12 }}
            title="Sign Out"
            onClick={async () => {
              await logout();
              router.push("/");
            }}
          >
            <LogOut size={13} />
            {!sidebarCollapsed && <span>Sign Out</span>}
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="cy-main">
        <header className="cy-topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
            <button
              type="button"
              className="cy-btn cy-btn-secondary cy-mobile-only"
              style={{ padding: "7px 9px" }}
              aria-label="Open navigation menu"
              onClick={() => setDrawerOpen(true)}
            >
              <Menu size={16} />
            </button>
            <div style={{ minWidth: 0 }}>
              <h1
                style={{
                  margin: 0,
                  fontSize: 17.5,
                  fontFamily: "var(--cy-font-display)",
                  whiteSpace: "nowrap",
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                }}
              >
                {title}
              </h1>
              {subtitle && (
                <div
                  style={{
                    fontSize: 11.5,
                    color: "var(--cy-text-secondary)",
                    whiteSpace: "nowrap",
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                  }}
                >
                  {subtitle}
                </div>
              )}
            </div>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
            {/* Live WebSocket Stream Status Pill */}
            <span
              className={`cy-badge cy-desktop-only ${stream.connected ? "cy-badge-green" : "cy-badge-amber"}`}
              title={
                stream.connected
                  ? `WebSocket Live Stream Active${stream.eurusdBid ? ` · EURUSD ${stream.eurusdBid}` : ""}`
                  : "WebSocket reconnecting — REST fallback active"
              }
            >
              <Radio size={11} />
              {stream.connected ? "WS LIVE" : "REST"}
            </span>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 10px", fontSize: 12 }}
              title="Open Tap-to-Trade Signal Parser & Builder"
              onClick={() => setTapOpen(true)}
            >
              <Zap size={13} color="#00D5EB" />
              <span className="cy-desktop-only">Tap-to-Trade</span>
            </button>
            <button
              type="button"
              className="cy-btn cy-btn-secondary cy-desktop-only"
              style={{ padding: "7px 9px", fontSize: 11.5 }}
              title={`Motion preference: ${motionMode.toUpperCase()} (click to cycle Full / Lite / Off)`}
              aria-label={`Motion preference ${motionMode}`}
              onClick={cycleMotionMode}
            >
              <Gauge size={13} />
              <span>{motionMode.toUpperCase()}</span>
            </button>
            <button
              type="button"
              className="cy-btn cy-btn-secondary"
              style={{ padding: "7px 11px", fontSize: 12 }}
              onClick={() => setSearchOpen(true)}
            >
              <Search size={13} />
              <span className="cy-desktop-only">Quick Jump</span>
              <span className="cy-desktop-only" style={{ fontSize: 10, opacity: 0.65 }}>⌘K</span>
            </button>
            {workspaces.length > 0 && (
              <select
                aria-label="Select workspace"
                className="cy-select cy-desktop-only"
                style={{ width: "auto", maxWidth: 230, padding: "7px 10px", fontSize: 12 }}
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

        <main className="cy-content cy-animate-in">
          {user && !user.email_verified && !user.email.endsWith("@cyrvanta.demo") && !verifyDismissed && (
            <div
              role="status"
              className="cy-card-elevated"
              style={{
                marginBottom: 14,
                padding: "9px 14px",
                borderColor: "rgba(245,158,11,0.45)",
                background: "rgba(245,158,11,0.08)",
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                flexWrap: "wrap",
                gap: 10,
                fontSize: 12.5,
              }}
            >
              <span style={{ color: "#FDE68A" }}>
                <strong>Email verification pending:</strong> Verify <code>{user.email}</code> to unlock full
                security recovery &amp; alert delivery.
              </span>
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <Link href="/settings?tab=security" className="cy-btn cy-btn-secondary" style={{ padding: "4px 10px", fontSize: 11.5 }}>
                  Verify in Security Settings
                </Link>
                <button
                  type="button"
                  onClick={() => setVerifyDismissed(true)}
                  style={{ background: "none", border: "none", color: "#94A3B8", cursor: "pointer", fontSize: 11.5 }}
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}
          {children}
        </main>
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
              aria-current={active ? "page" : undefined}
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

      {/* Mobile / Full Module Slide-Over Drawer */}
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
              width: 295,
              maxWidth: "86vw",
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
                aria-label="Close navigation menu"
                onClick={() => setDrawerOpen(false)}
              >
                <X size={16} />
              </button>
            </div>
            {workspaces.length > 0 && (
              <div style={{ marginBottom: 12 }}>
                <label style={{ fontSize: 11, color: "var(--cy-text-secondary)", display: "block", marginBottom: 4 }}>
                  Active Workspace
                </label>
                <select
                  aria-label="Mobile workspace selector"
                  className="cy-select"
                  style={{ width: "100%", padding: "7px 10px", fontSize: 12 }}
                  value={activeWorkspace.id}
                  onChange={(e) => {
                    selectWorkspace(e.target.value);
                    setDrawerOpen(false);
                  }}
                >
                  {workspaces.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name} ({w.trading_environment.toUpperCase()})
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {ALL_JUMP_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    onClick={() => setDrawerOpen(false)}
                    className={`cy-nav-link ${active ? "cy-nav-link-active" : ""}`}
                    style={{
                      color: active ? "#F8FAFC" : "#94A3B8",
                      border: active ? undefined : "1px solid transparent",
                    }}
                  >
                    <Icon size={15} color={active ? "#00D5EB" : "#94A3B8"} />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {/* Quick Jump Command Modal (⌘K / Ctrl+K) */}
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
          <div className="cy-card" style={{ width: "100%", maxWidth: 480 }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <Search size={16} color="#00D5EB" />
              <input
                autoFocus
                className="cy-input"
                placeholder="Jump to module (Monte Carlo, Passport, FRED, Guardrails, MT5)..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4, maxHeight: 360, overflowY: "auto" }}>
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
                      fontSize: 13,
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

      {tapOpen && <TapToTradeModal open={tapOpen} onClose={() => setTapOpen(false)} />}
    </div>
  );
}
