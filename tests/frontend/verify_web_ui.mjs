/**
 * Automated Frontend Architecture, UX Layout, Security & Loading-State Verification Suite.
 * Runs cleanly with Node 22 native test runner (`node --test tests/frontend/verify_web_ui.mjs`).
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const WEB_ROOT = path.resolve("apps/web");

function readWeb(relPath) {
  return fs.readFileSync(path.join(WEB_ROOT, relPath), "utf8");
}

function walkFiles(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === "node_modules" || entry.name === ".next") continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walkFiles(full));
    else if (/\.(ts|tsx|css)$/.test(entry.name)) out.push(full);
  }
  return out;
}

test("UX #1: Sticky sidebar works cleanly with page scroll (overflow-x: clip, never hidden)", () => {
  const css = readWeb("styles/globals.css");
  assert.match(css, /overflow-x:\s*clip;/, "html/body must use overflow-x: clip so position: sticky works");
  assert.match(css, /\.cy-sidebar\s*\{[\s\S]*position:\s*sticky;/, "Sidebar must be sticky");
  assert.match(css, /\.cy-sidebar-collapsed/, "Desktop collapsible rail mode must exist");
});

test("UX #2: Mobile collapse behavior, bottom nav, and Escape/route drawer close", () => {
  const css = readWeb("styles/globals.css");
  const shell = readWeb("components/layout/AppShell.tsx");
  assert.match(css, /@media\s*\(max-width:\s*767px\)[\s\S]*\.cy-sidebar\s*\{\s*display:\s*none;/);
  assert.match(css, /\.cy-mobile-nav/);
  assert.match(shell, /setDrawerOpen\(false\)/);
  assert.match(shell, /aria-current=\{active \? "page" : undefined\}/);
});

test("UX #3: URL state synchronization wired across tabbed & filtered workspaces", () => {
  for (const p of [
    "app/settings/page.tsx",
    "app/dashboard/page.tsx",
    "app/trade/page.tsx",
    "app/markets/page.tsx",
    "app/calendar/page.tsx",
    "app/simulation/page.tsx",
  ]) {
    const src = readWeb(p);
    assert.match(src, /useUrlParam/, `${p} must sync active view/filter state to URL`);
  }
  const policyReader = readWeb("components/common/PolicyReader.tsx");
  assert.match(policyReader, /history\.replaceState/, "PolicyReader must sync ?doc= URL param");
});

test("UX #4: Zero nested scroll traps on primary content pages", () => {
  const checkedPages = [
    "app/markets/page.tsx",
    "app/trade/page.tsx",
    "app/dashboard/page.tsx",
    "app/radar/page.tsx",
    "app/strategies/page.tsx",
    "app/simulation/page.tsx",
    "app/risk/page.tsx",
    "app/analytics/page.tsx",
  ];
  for (const p of checkedPages) {
    const src = readWeb(p);
    assert.doesNotMatch(
      src,
      /maxHeight:\s*\d+,\s*overflowY:\s*"auto"/,
      `${p} contains a nested vertical scroll trap`,
    );
  }
});

test("UX #5: Visual hierarchy, active states & keyboard focus-visible accessibility rings", () => {
  const css = readWeb("styles/globals.css");
  assert.match(css, /:focus-visible\s*\{[\s\S]*outline:\s*2px solid #00d5eb/);
  assert.match(css, /\.cy-nav-link-active::before/, "Active nav indicator rail must exist");
});

test("UX #6: Every async workspace page displays descriptive CyrvantaLoader spinning state", () => {
  const asyncPages = [
    "app/dashboard/page.tsx",
    "app/radar/page.tsx",
    "app/trade/page.tsx",
    "app/portfolio/page.tsx",
    "app/markets/page.tsx",
    "app/calendar/page.tsx",
    "app/news/page.tsx",
    "app/strategies/page.tsx",
    "app/simulation/page.tsx",
    "app/risk/page.tsx",
    "app/analytics/page.tsx",
    "app/observatory/page.tsx",
    "app/settings/page.tsx",
  ];
  for (const p of asyncPages) {
    const src = readWeb(p);
    assert.match(src, /<CyrvantaLoader/, `${p} must render descriptive <CyrvantaLoader />`);
  }
});

test("Security Rule #1: Zero external API secrets leaked into frontend bundle files", () => {
  const forbidden = [
    "TWELVE_DATA_API_KEY=",
    "FINNHUB_API_KEY=",
    "ITICK_API_KEY=",
    "ALPHA_VANTAGE_API_KEY=",
    "FRED_API_KEY=",
    "STRIPE_WEBHOOK_SECRET=",
  ];
  for (const file of walkFiles(WEB_ROOT)) {
    const txt = fs.readFileSync(file, "utf8");
    for (const bad of forbidden) {
      assert.equal(txt.includes(bad), false, `Potential secret assignment '${bad}' found in ${file}`);
    }
  }
});

test("UX #7: Desktop/wide-screen topbar hides redundant mobile hamburger toggle (cy-mobile-only)", () => {
  const shell = readWeb("components/layout/AppShell.tsx");
  assert.match(
    shell,
    /className="cy-btn cy-btn-secondary cy-mobile-only"[\s\S]*?<Menu/,
    "Topbar drawer hamburger must carry cy-mobile-only so wide desktop screens never show duplicate toggle icons",
  );
});

test("UX #8: CYRVANTA SVG and Apple Touch Favicons exist and are wired into root layout metadata", () => {
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "app/icon.svg")), true, "apps/web/app/icon.svg missing");
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "app/apple-icon.svg")), true, "apps/web/app/apple-icon.svg missing");
  const layout = readWeb("app/layout.tsx");
  assert.match(layout, /icon\.svg/);
  assert.match(layout, /apple-icon\.svg/);
});

test("Institutional Copy #9: Zero internal dev/version jargon (V2.1, v1.0.0 Draft, v{s.version}) exposed to traders", () => {
  const forbiddenUiCopy = ["CYRVANTA V2.1", "v1.0.0 Draft", "v{s.version}", "(v${apiVersion})"];
  for (const file of walkFiles(path.join(WEB_ROOT, "app")).concat(walkFiles(path.join(WEB_ROOT, "components")))) {
    const txt = fs.readFileSync(file, "utf8");
    for (const bad of forbiddenUiCopy) {
      assert.equal(txt.includes(bad), false, `Dev jargon '${bad}' found in ${file}`);
    }
  }
});

test("UX #10: Performance-aware Motion (Full/Lite/Off) & Tap-to-Trade explicit confirmation wired", () => {
  const motion = readWeb("hooks/useMotion.ts");
  const css = readWeb("styles/globals.css");
  const tapModal = readWeb("components/trade/TapToTradeModal.tsx");
  assert.match(motion, /"full" \| "lite" \| "off"/);
  assert.match(motion, /prefers-reduced-motion/);
  assert.match(motion, /dataset\.cyMotion/);
  assert.match(css, /\[data-cy-motion="off"\]/);
  assert.match(css, /\[data-cy-motion="lite"\]/);
  assert.match(tapModal, /explicit_confirmed:\s*true/);
  assert.match(tapModal, /explicitConfirm/);
});

test("Production Hardening #11: Error boundary, 404 route, Next.js security headers & silent token refresh wired", () => {
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "app/error.tsx")), true, "apps/web/app/error.tsx missing");
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "app/not-found.tsx")), true, "apps/web/app/not-found.tsx missing");
  const nextCfg = readWeb("next.config.ts");
  assert.match(nextCfg, /X-Frame-Options/);
  assert.match(nextCfg, /X-Content-Type-Options/);
  assert.match(nextCfg, /Permissions-Policy/);
  const auth = readWeb("hooks/useAuth.tsx");
  assert.match(auth, /cyrvantaApi\.refreshToken/);
  assert.match(auth, /REFRESH_STORAGE_KEY/);
});

test("Innovations #1 & #5 + A+ Sound + Easy Broker Connect + Forgot Password wired", () => {
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "hooks/useAPlusSound.ts")), true);
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "app/auth/forgot-password/page.tsx")), true);
  const radarWidget = readWeb("components/radar/CyrvantaRadarWidget.tsx");
  assert.match(radarWidget, /useAPlusSound/);
  assert.match(radarWidget, /4-Leg A\+ Scalp/);
  const analytics = readWeb("app/analytics/page.tsx");
  assert.match(analytics, /Shadow Playbook/);
  const portfolio = readWeb("app/portfolio/page.tsx");
  assert.match(portfolio, /Hybrid Copilot/);
  assert.match(portfolio, /Prop-Shield Multi-Account Copier/);
  const settings = readWeb("app/settings/page.tsx");
  assert.match(settings, /showAdvancedBroker/);
});

test("Blind-Spot Closure #13: Overlay Chart, Multi-Symbol WS, A+ Push/PWA, Email Banner & Institutional Copy Clean", () => {
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "components/charts/ExecutionOverlayChart.tsx")), true);
  assert.equal(fs.existsSync(path.join(WEB_ROOT, "public/manifest.json")), true);
  const layout = readWeb("app/layout.tsx");
  assert.match(layout, /manifest:\s*"\/manifest\.json"/);
  const shell = readWeb("components/layout/AppShell.tsx");
  assert.match(shell, /Email verification pending/);
  const soundHook = readWeb("hooks/useAPlusSound.ts");
  assert.match(soundHook, /notifyAPlusSetup/);
  assert.match(soundHook, /Notification/);
  for (const p of ["app/trade/page.tsx", "app/markets/page.tsx", "app/radar/page.tsx"]) {
    assert.match(readWeb(p), /useWorkspaceStream/, `${p} must stream live multi-symbol ticks`);
  }
  assert.match(readWeb("app/account/page.tsx"), /CyrvantaLoader/, "/account must use CyrvantaLoader");
  assert.match(readWeb("app/account/page.tsx"), /href="\/settings"/, "/account must link to Settings Hub");
  assert.match(readWeb("app/settings/page.tsx"), /cloud_mt5_demo/, "/settings must expose Cloud MT5 Demo");
  assert.match(readWeb("app/settings/page.tsx"), /scalping_mode_enabled/, "/settings must expose scalping controls");
  assert.match(readWeb("app/layout.tsx"), /ToastProvider/, "Root layout must mount global ToastProvider");
  assert.match(readWeb("services/apiClient.ts"), /pushToast/, "apiClient must dispatch global error toasts");
  assert.match(readWeb("components/charts/TradingViewChart.tsx"), /OANDA:XAUUSD/, "TradingView must map metals/indices/crypto");
  assert.match(readWeb("components/charts/TradingViewChart.tsx"), /watchlist/, "TradingView must enable multi-asset watchlist");
  assert.equal(readWeb("components/common/PolicyReader.tsx").includes("doc.word_count"), false, "Legal PolicyReader must not render word counts");
  assert.match(readWeb("app/page.tsx"), /cy-pub-mobile-btn/, "Landing page must include responsive mobile navbar toggle");
  assert.match(readWeb("app/page.tsx"), /footer-contact/, "Landing page must include institutional footer & quick nav");
  // Ensure zero unprofessional / internal milestone or stale rule-count jargon remains in UI source
  const forbidden = [
    "Rival Innovation #",
    "Innovative Feature #",
    "V2.2 Intelligence",
    "17-rule",
    "17-Rule",
    "17 Risk Rules",
    "17 server-side",
  ];
  for (const file of walkFiles(path.join(WEB_ROOT, "app")).concat(walkFiles(path.join(WEB_ROOT, "components")))) {
    const txt = fs.readFileSync(file, "utf8");
    for (const bad of forbidden) {
      assert.equal(txt.includes(bad), false, `Internal dev phrasing '${bad}' found in ${file}`);
    }
  }
});
