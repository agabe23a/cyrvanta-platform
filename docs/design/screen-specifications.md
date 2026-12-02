# CYRVANTA Screen-by-Screen Implementation Specification

**Primary Visual Reference**: [cyrvanta-product-reference.png](cyrvanta-product-reference.png)
**Gate Status**: **AWAITING PRODUCT OWNER APPROVAL** — No final screen UI or full styling will be implemented until the Product Owner reviews and approves this specification.

> **Mandatory Data & Safety Rules Across All Screens**
> 1. All balances, prices, win rates, and P/L numbers shown in the reference artwork are **illustrative placeholders only**. Live views display real data from the CYRVANTA backend API or an explicit empty/demo-simulation state.
> 2. Every screen displays an unmistakable `DEMO` environment indicator while operating on demo accounts.
> 3. No button may directly submit a broker order without routing through the backend **Risk Engine** and presenting pre-trade risk validation + confirmation where required.
> 4. **AI Insights** cards are strictly informational and carry an explicit "Advisory Only — Subject to Risk Engine" indicator.

---

## Screen 1: Mobile Home Screen (`/dashboard` on Mobile `< 768px`)

**Purpose**: High-signal mobile command centre for monitoring account health, switching autonomy mode, checking the flagship instrument, and jumping to core views.

### Visual Structure (Top to Bottom)
1. **Top App Bar**: CYRVANTA mark + wordmark (left), `DEMO` pill badge, Notification Bell button with unread badge (right).
2. **Account Balance Card**:
   - Label `Account Balance`, tabular equity figure (from `GET /api/v1/trading/status`), daily percentage delta with directional triangle (`▲` / `▼`), and right-aligned `MiniSparkline` of recent equity snapshots.
3. **Autonomy Mode Selector (`Manual` | `Assisted` | `Auto`)**:
   - 3-segment pill control reflecting live workspace mode (`PUT /api/v1/trading/mode`).
   - Switching to `Auto` triggers a mandatory confirmation modal summarizing active risk caps and requiring explicit acknowledgment.
4. **Featured Instrument Quick-Trade Card (`EURUSD`)**:
   - Instrument badge, symbol, percentage change, formatted FX price with pipette superscript (`1.0875⁸`), and price sparkline.
   - `↑ Buy` (green) and `↓ Sell` (red) action buttons.
   - **Safety behavior**: Tapping Buy/Sell opens the pre-populated **Trade Panel / Confirmation Sheet** with mandatory Stop Loss, computed Risk Engine lot size, estimated risk `$` / `%`, and Demo confirmation — never blind one-tap unvalidated execution.
5. **System Status Card**:
   - Live health summary (`All Systems Online` / `Degraded` / `Trading Halted`) sourced from `/health/ready` and `/api/v1/risk/status`, clickable to open Risk Centre / system diagnostics.
6. **Quick Access Grid (4 tiles)**: `Portfolio`, `Analytics`, `Risk`, `Settings`.
7. **Fixed Bottom Tab Navigation (5 tabs)**: `Home`, `Market`, `Trade`, `Insights`, `More`.

---

## Screen 2: Desktop Trading Dashboard (`/dashboard` on Desktop `≥ 1200px`)

**Purpose**: Primary multi-panel command workspace integrating KPI monitoring, charting, open-position management, market watch, advisory AI insights, and immediate kill-switch access.

### Visual Structure
1. **Top Header Bar**:
   - Left: CYRVANTA mark + wordmark + `DEMO` badge.
   - Center: Global search trigger `Search markets, strategies... ⌘K` (opens `CommandSearchModal`).
   - Right: Autonomy Mode quick pill, Notification Bell, User Profile menu (`avatar + name ▾` with workspace switcher & sign out).
2. **Left Navigation Sidebar (8 routes)**:
   - `Dashboard` (`/dashboard`)
   - `Markets` (`/markets`)
   - `Trade` (`/trade`)
   - `Portfolio` (`/portfolio`)
   - `Analytics` (`/analytics`)
   - `Strategies` (`/strategies`)
   - `Risk Centre` (`/risk`)
   - `Settings` (`/settings`)
3. **Top KPI Row (4 equal `KpiCard` widgets)**:
   - **Equity**: Total equity, daily change %, sparkline.
   - **Today's P/L**: Realized + unrealized daily P/L (`$` and `%`), mini bar sparkline.
   - **Drawdown**: Current peak-to-trough drawdown % vs limit, shield icon badge.
   - **Win Rate**: Historical closed-trade win rate % (or `—` when zero closed trades), target icon badge.
4. **Main Workspace Grid (2-column asymmetric split: ~70% left / ~30% right)**:
   - **Left Column**:
     - **Candlestick Chart Card**:
       - Header: Flag/Asset badge + Symbol (`EURUSD`), timeframe pills (`M1`, `M5`, `M15` default, `M30`, `H1`, `H4`, `D1`), `Indicators` toggle button (EMA 20 / EMA 50 / H4 Trend Overlay / ATR).
       - Interactive candlestick canvas with right-aligned price scale, active cyan current-price badge, and bottom UTC time scale.
       - Displays explicit stale-data warning banner if market data age exceeds configured threshold.
     - **Open Positions Table**:
       - Columns: `Symbol`, `Type` (`Buy`/`Sell` pill), `Volume`, `Entry Price`, `Current Price`, `P/L`, `Action` (`Close` button).
       - Clicking `Close` opens a fast confirmation dialog before invoking `POST /api/v1/trading/positions/{id}/close`.
       - Empty state clearly displays `"No open demo positions"` when flat.
   - **Right Column Stack**:
     - **Market Overview Card**:
       - Asset class tabs: `Forex` (active v1), `Gold`, `Indices`, `Crypto` (future markets marked clearly when feed inactive).
       - Compact watchlist rows showing Symbol, Price, % Change; clicking a row focuses the chart/trade panel.
     - **AI Insights Card**:
       - Displays latest advisory Market Intelligence detection (e.g., detected H4/M15 trend regime, confidence %, rationale) from backend intelligence service.
       - `View Details →` opens structured regime breakdown (H4 EMA alignment, ADX/slope, ATR volatility, spread status).
       - Never displays a bypass-risk execute button.
     - **Emergency Stop Card (Prominent Crimson CTA)**:
       - Full-width red card: shield-exclamation icon, `Emergency Stop`, subtitle `Stop all trading activities`.
       - Clicking triggers high-contrast immediate confirmation (`Halt New Trades Only` vs `Halt + Close All Open Demo Positions`) -> `POST /api/v1/risk/emergency-stop`. When active, transforms into a pulsing `TRADING HALTED` banner with audit timestamp and controlled `Reset Halt` flow.

---

## Screen 3: Portfolio Overview (`/portfolio`)

**Purpose**: Track account equity curve, balance history, open exposure, and multi-asset allocation.

### Components & Interactions
1. **Total Balance & Equity Curve Card**:
   - Large tabular `Total Balance`, daily/period delta, and interactive area chart (`EquityAreaChart`).
   - Period filter pills: `1D`, `1W`, `1M`, `3M`, `1Y`.
2. **Asset Allocation Card**:
   - `AllocationDonutChart` with percentage breakdown legend (`Forex`, `Gold`, `Indices`, `Cash/Unallocated`).
   - On desktop, paired alongside an **Exposure & Margin Breakdown** table (Margin Used, Free Margin, Exposure %, Instrument concentration vs limit).
3. **Open Positions & Pending Orders Summary**: Reuses `OpenPositionsTable`.

---

## Screen 4: Trade Panel (`/trade`)

**Purpose**: Safe, risk-checked manual and assisted order ticket with transparent pre-trade risk calculation.

### Components & Interactions
1. **Instrument Selector**: Dropdown (`EURUSD` active in v1; extensible registry) displaying live bid/ask and current spread in pips.
2. **Order Type Tabs**: `Market` | `Limit` | `Stop`.
3. **Direction Buttons**: `Buy` (green) / `Sell` (red) segmented selection.
4. **Order Parameters Form**:
   - `Volume (Lots)` numeric stepper + **"Auto-Size from Risk %"** helper button calling Risk Engine position sizer.
   - `SL (Pips)` (mandatory — risk policy rejects orders without stop loss).
   - `TP (Pips)` (validated against minimum Risk:Reward ratio, e.g., `1.5:1`).
   - `Enable Trailing Stop` toggle switch (`ToggleSwitch`).
5. **Pre-Trade Risk Preview Strip (Mandatory Engineering Safeguard)**:
   - Displays computed: Estimated Risk (`$` & `% of equity`), Reward:Risk ratio, Margin impact, Current Spread check, and Risk Engine pre-check verdict (`PASS` / `REJECTED` with specific rule code).
6. **Submit Button + Confirmation Modal**:
   - Explicitly displays `DEMO ACCOUNT ORDER` badge and submits to `POST /api/v1/trading/orders`.

---

## Screen 5: Strategies (`/strategies`)

**Purpose**: Manage versioned algorithmic strategies, inspect parameters, toggle activation, and review verified backtest/demo performance.

### Components & Interactions
1. **Tabs**: `Active` | `Library`.
2. **Strategy Cards**:
   - Shows Strategy Name, Version tag (e.g., `v1.0.0`), Instrument & Timeframes (`EURUSD · M15 / H4`), Status (`Active` / `Paused` / `Planned`), and verified metrics (Win Rate, Profit Factor, Max Drawdown — clearly badged as `Backtest` or `Demo Live`).
   - Phase 3 flagship live card: **Trend Following (`EUR/USD M15/H4`)**.
   - Phase 7 library roadmap cards (`Mean Reversion`, `Breakout Strategy`) clearly marked `Planned / Coming Soon` until implemented and validated — never presented as active fake features!
3. **Strategy Detail / Configuration Drawer (`Configure Strategies`)**:
   - Inspect/edit bounded strategy parameters (EMA periods, ATR multipliers, R:R floor), view version history, trigger on-demand backtest (`POST /api/v1/backtests/run`), and toggle enable/disable (logged in audit trail).

---

## Screen 6: Risk Centre (`/risk`)

**Purpose**: Centralized, authoritative view of deterministic risk controls, real-time utilization gauges, limit configuration, and kill-switch state.

### Components & Interactions
1. **Risk Status Hero Card**:
   - Shield icon + `Risk Status` badge:
     - `SAFE` (green): All metrics below 70% of threshold, no breaches.
     - `ELEVATED` (amber): Any metric ≥ 70% of limit.
     - `BREACHED` (red): A daily loss or drawdown limit has blocked trading.
     - `HALTED` (red): Emergency Stop is manually or automatically engaged.
2. **Risk Utilization Gauges (`RiskGaugeBar`)**:
   - **Current Drawdown**: `X.X% / 10.0%` (green/cyan → amber → red as threshold nears).
   - **Daily Loss Limit**: `$X / $Y` (realized + unrealized daily loss vs configured limit).
   - **Max Exposure**: `X% / Y%` (total open notional exposure vs account equity cap).
   - **Additional Controls Panel**: Max per-trade risk %, max open positions, max spread pips, max data staleness seconds.
3. **Safety Action Controls**:
   - `Disable New Trades` toggle (allows managing/closing existing positions while blocking fresh entries).
   - `Adjust Limits` button (opens audited modal with strict upper safety bounds; requires `TRADER` or `ADMIN` role).
   - `Emergency Stop` / `Controlled Reset` section displaying recent risk rejections & audit logs (`GET /api/v1/audit/decisions`).

---

## Screen 7: Analytics (`/analytics`)

**Purpose**: Transparent performance evaluation, trading journal with 7-point decision traceability, and reproducible research reports.

### Components & Interactions
1. **Sub-Tabs**: `Performance` | `Reports` | `Journal`.
2. **Performance View**:
   - Day-of-week / period P/L bar chart (`PerformanceBarChart`, Mon–Sun or selectable timeframe).
   - Summary KPI Strip: `Total P/L`, `Win Rate`, `Profit Factor`, plus expanded metrics (`Expected Value`, `Max Drawdown`, `Sharpe Ratio`, `Cost Drag: Spread + Commission + Slippage`).
3. **Reports View**:
   - List of reproducible backtest & out-of-sample evaluation runs with config hash, dataset hash, in-sample vs out-of-sample comparison, and JSON/Markdown download.
4. **Journal View**:
   - Filterable trade ledger where clicking any trade expands the **7-Point Traceable Decision Record**:
     1. Signal generated
     2. Strategy & version
     3. Market regime & conditions
     4. Risk calculation & sizing
     5. Accept/reject decision & rule checks
     6. Execution fill & slippage
     7. Position close reason & net outcome

---

## Screen 8 & 9: Markets (`/markets`) & Settings (`/settings`)

- **Markets (`/markets`)**: Expanded multi-asset watchlist (`Forex`, `Gold`, `Indices`, `Crypto`), live spread monitor, market data freshness indicator, and economic calendar awareness placeholder (Phase 7 integration).
- **Settings (`/settings`)**:
  - Profile & Workspace management (multi-tenant isolation).
  - **Broker Connections** (Demo MT5 Bridge / Simulated Demo adapter configuration; credentials write-only, masked, encrypted at rest with Fernet, never echoed back).
  - Security & Sessions (password change, RBAC role display, audit log export).
  - Subscription tier status (SaaS foundation).

---

## Product Owner Approval Checklist

Before implementing the full interactive Next.js screens and final visual styling, please confirm:
- [ ] Approved navigation hierarchy (8 desktop sidebar items + 5 mobile bottom tabs).
- [ ] Approved safety modifications to visual sketch (adding `DEMO` badge, pre-trade risk preview on Buy/Sell, explicit `Advisory Only` label on AI Insights, marking Mean Reversion & Breakout as `Coming Soon` until implemented).
- [ ] Approved Emergency Stop interaction (`Halt New Trades` vs `Halt + Flatten Positions` confirmation).
- [ ] Priority order for screen implementation (recommended: Dashboard → Risk Centre → Trade → Portfolio → Strategies → Analytics → Markets → Settings).
