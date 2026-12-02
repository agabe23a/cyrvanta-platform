# CYRVANTA Design System

**Primary Visual Reference**: [cyrvanta-product-reference.png](cyrvanta-product-reference.png)
**Brand Identity**: CYRVANTA — *INTELLIGENCE. PRECISION. CONTROL.* (Provisional brand status)
**Status**: Specification Ready — Awaiting Product Owner approval before full frontend screen implementation.

---

## 1. Visual Philosophy

CYRVANTA's interface must communicate institutional financial rigor, calm clarity under volatile market conditions, and deterministic risk control.

Core principles derived from the visual reference:
1. **High-Contrast Dark Surfaces**: Deep maritime navy canvas (`#071426`) minimizes visual fatigue during extended monitoring while allowing semantic signals (profit green, loss/emergency crimson, electric cyan accents, amber risk warnings) to pop cleanly.
2. **Tabular Financial Precision**: All prices, pip values, P/L figures, drawdowns, volumes, and timestamps MUST use `font-variant-numeric: tabular-nums` so numbers align vertically and never jitter on live ticks.
3. **Unmistakable Safety Affordances**: Trading modes (`Manual`, `Assisted`, `Auto`), account environment (`DEMO` badge), Risk Status (`SAFE` / `ELEVATED` / `BREACHED` / `HALTED`), and the **Emergency Stop** control are visually prominent and unambiguous.
4. **Honest Data Representation**: All numerical values displayed in the reference mockup (`$12,480.75`, `68.7%` win rate, `1.72` profit factor, `+$287.50`) are **illustrative placeholders only**. Live UI views must never fabricate market data or imply guaranteed returns.

---

## 2. Brand Mark & Lockup

- **Emblem**: Faceted geometric isometric hexagonal "C" prism with a cyan-to-royal-blue gradient (`#00D5EB` → `#1E6BF1`).
- **Wordmark**: `CYRVANTA` set in uppercase geometric sans-serif (`Manrope` Bold / 700, tracking `+0.12em`, `#F8FAFC`).
- **Tagline**: `INTELLIGENCE. PRECISION. CONTROL.` set in uppercase `Inter` Medium / 500, tracking `+0.16em`, `#94A3B8`.
- **Responsive Lockups**:
  - Desktop sidebar/header & mobile top bar: Horizontal emblem + wordmark.
  - Auth / Splash / Brand panel: Vertical stacked emblem + wordmark + tagline.
  - Collapsed sidebar / favicon: Emblem mark only.

---

## 3. Color Palette & Semantic Tokens

Directly mapped from the **Color Palette** panel in `cyrvanta-product-reference.png`:

| Role | Token Name | Hex | Usage |
| :--- | :--- | :--- | :--- |
| **Primary Canvas** | `--cy-bg-primary` | `#071426` | App shell background, chart canvas base |
| **Elevated Surface** | `--cy-bg-surface` | `#0D1E36` | Cards, panels, sidebar, bottom navigation |
| **Interactive Surface** | `--cy-bg-surface-elevated` | `#132947` | Hover cards, inputs, table headers, modals |
| **Border Subtle** | `--cy-border-subtle` | `#1E3A5F` | 1px hairlines, card strokes, dividers |
| **Brand Blue** | `--cy-brand-blue` | `#1E6BF1` | Secondary active highlights, gradients, primary CTA fills |
| **Electric Accent** | `--cy-accent-cyan` | `#00D5EB` | Active tab pills, live price badge, active mode indicator, fast MA |
| **Profit / Bullish** | `--cy-profit` | `#16A34A` | Buy buttons, positive P/L, bullish candles, `SAFE` risk status, `Online` dot |
| **Profit Bright** | `--cy-profit-bright` | `#22C55E` | Sparkline strokes, high-contrast delta text on dark surfaces |
| **Loss / Bearish / Halt** | `--cy-loss` | `#EF4444` | Sell buttons, negative P/L, bearish candles, Close action, **Emergency Stop** |
| **Warning / Caution** | `--cy-warning` | `#F59E0B` | Daily loss limit gauge, Gold asset allocation, slow MA, `ELEVATED` risk status |
| **Text Primary** | `--cy-text-primary` | `#F8FAFC` | Primary KPI figures, headings, active labels |
| **Text Secondary** | `--cy-text-secondary` | `#94A3B8` | Field labels, timestamps, axis ticks, helper text |
| **Text Muted** | `--cy-text-muted` | `#64748B` | Placeholders, disabled controls, metadata |

### Accessibility Contrast Verification
- `#F8FAFC` on `#071426` and `#0D1E36`: > 14:1 (WCAG AAA)
- `#00D5EB` on `#071426`: ~10.8:1 (WCAG AAA)
- `#22C55E` on `#0D1E36`: ~7.9:1 (WCAG AAA)
- `#EF4444` on `#0D1E36`: ~4.7:1 (WCAG AA); button text on `#EF4444` uses `#FFFFFF` with bold weight (≥ 14px bold / 18px regular).
- Never rely on color alone for direction or status: always pair green/red with directional triangles (`▲` / `▼`), sign prefixes (`+` / `-`), and text labels (`Buy` / `Sell`, `SAFE` / `HALTED`).

---

## 4. Typography

- **Primary UI & Financial Data**: `Inter` (`sans-serif` fallback)
- **Display Headings & Brand Lockup**: `Manrope` (`Inter`, `sans-serif` fallback)
- **Monospace / Identifiers / Audit IDs**: `JetBrains Mono` / `ui-monospace`

| Scale | Size / Line-Height | Weight | Usage |
| :--- | :--- | :--- | :--- |
| `display-kpi` | `28px / 34px` | 700 | Account Balance, Equity, live instrument price |
| `page-title` | `22px / 28px` | 700 | Screen headers (`Portfolio`, `Risk Centre`) |
| `section-title` | `16px / 22px` | 600 | Card headers (`Open Positions`, `Market Overview`) |
| `body` | `14px / 20px` | 400–500 | Table rows, AI insights copy, form controls |
| `caption` | `12px / 16px` | 500 | KPI labels, chart axis ticks, status badges, nav labels |
| `micro` | `11px / 14px` | 600 | Instrument category pills, shortcut hint (`⌘K`), pipette superscript |

**FX Price Pipette Formatting**: Standard 5-decimal FX quotes render the 5th fractional digit (pipette) as superscript (e.g., `1.0875⁸`), matching the Mobile Home reference card.

---

## 5. Layout, Spacing & Radii

- **Base Spacing Grid**: 4px (`4, 8, 12, 16, 20, 24, 32px`).
- **Card Padding**: `16px` mobile, `20px` desktop.
- **Border Radius**:
  - Cards / Panels: `14px` (`--cy-radius-lg`)
  - Buttons / Inputs / Active Nav Pills: `10px` (`--cy-radius-md`)
  - Badges / Timeframe Pills / Category Tabs: `8px` (`--cy-radius-sm`)
  - Status Dots / Progress Bars: `9999px` (`--cy-radius-full`)
- **Responsive Breakpoints**:
  - Mobile: `< 768px` (single-column stacked cards + fixed 5-tab bottom navigation bar)
  - Tablet: `768px – 1199px` (collapsible icon rail sidebar + 2-column card grids)
  - Desktop: `≥ 1200px` (220px left sidebar + top global bar + 12-column trading dashboard grid)

---

## 6. Reusable Component Inventory

All screens MUST compose from shared components under `apps/web/components/` rather than duplicating markup:

- `layout/`: `AppShell`, `DesktopSidebar`, `TopHeaderBar`, `MobileBottomNav`, `EnvironmentBanner` (`DEMO MODE` indicator)
- `navigation/`: `NavItem`, `SegmentedTabs`, `CommandSearchModal` (`⌘K`)
- `charts/`: `CandlestickChart`, `MiniSparkline`, `EquityAreaChart`, `AllocationDonutChart`, `PerformanceBarChart`
- `trading/`: `AutonomyModeSelector`, `InstrumentPriceCard`, `OrderTicketForm`, `OpenPositionsTable`, `MarketOverviewWidget`, `AIInsightCard`
- `portfolio/`: `BalanceSummaryCard`, `AssetAllocationCard`
- `risk/`: `RiskStatusHeroCard`, `RiskGaugeBar`, `EmergencyStopButton`, `RiskConfirmationModal`
- `common/`: `KpiCard`, `StatusPill`, `NumericStepper`, `ToggleSwitch`, `DataTable`, `EmptyState`, `ErrorBanner`
