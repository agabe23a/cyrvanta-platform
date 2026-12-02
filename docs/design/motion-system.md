# CYRVANTA Motion Design System

**Visual Principle**: Motion communicates live system state, analytical depth, and risk urgency — never decorative clutter or fabricated activity.

---

## 1. Motion Tokens & Curves

| Token | Value | Usage |
| :--- | :--- | :--- |
| `--cy-ease-precision` | `cubic-bezier(0.22, 1, 0.36, 1)` | Panel entrances, drawer opens, card reveals |
| `--cy-ease-smooth` | `cubic-bezier(0.4, 0, 0.2, 1)` | Tab switches, status transitions, hover states |
| `--cy-duration-fast` | `160ms` | Button feedback, badge pills, toggles |
| `--cy-duration-base` | `280ms` | Card entry, modal appearance, route fade |
| `--cy-duration-radar` | `4.5s linear infinite` | Rotating holographic sweep beam (pauses when paused or off-screen) |

---

## 2. Core Choreographed Sequences

### A. Application Initialization (`StartupSequence.tsx`)
1. CYRVANTA isometric hexagonal C-prism emblem fades & scales in (`0–280ms`).
2. Cyan illumination halo activates around the emblem.
3. Subtle concentric rings expand smoothly outward.
4. Real diagnostic checks execute concurrently against `/health` and `/health/ready`.
5. Each indicator reflects **actual verification outcome** (`Verified` green, `Degraded` amber, `Offline` red) — never faked.
6. Once verified (or when user clicks *Enter Workspace* if offline), the dashboard reveals cleanly with zero layout shift.

### B. CYRVANTA RADAR (`CyrvantaRadar.tsx`)
- Concentric rings (`25%`, `50%`, `75%`, `100%` radii) over deep midnight navy (`#071426`).
- Rotating cyan/teal radial sweep cone (`conic-gradient`) driven by CSS transform (GPU-composited) — **automatically pauses** when scanning is paused, when the element leaves the viewport (`IntersectionObserver`), or when `prefers-reduced-motion: reduce` is active.
- Opportunity markers appear strictly from verified backend scan hits, with subtle pulse ring on newly discovered high-quality signals and smooth detail expansion on selection.

### C. Dashboard & KPI Transitions
- Staggered card fade-up (`40ms` step, capped at `240ms`), tabular numeral alignment (`font-variant-numeric: tabular-nums`), contextual cyan border glow on hover, and live status dot animations strictly for connected feeds.

### D. AI Market Analyst Pathways (`AIAnalystVisualizer.tsx`)
- Restrained SVG node-and-pathway graphic representing verified data sources (`Market Data`, `Economic Calendar`, `Risk Engine`, `Trade Journal`) converging into `CYRVANTA Analyst`.
- Flowing packet animation activates **ONLY while an actual analysis request is executing**; sits calm and static at rest.

### E. Risk Alerts & Emergency Stop
- Elevated/Breached/Halted banners slide down with authoritative high-contrast borders (`--cy-warning` amber or `--cy-loss` crimson). No rapid flashing or seizure-inducing strobes.

---

## 3. Accessibility & Performance Guardrails
- Global `@media (prefers-reduced-motion: reduce)` disables sweeps, pulses, and transform transitions while preserving instant opacity/state clarity.
- All continuous animations use GPU-accelerated `transform` / `opacity` only (zero layout reflows).
- `IntersectionObserver` pauses Radar sweep when scrolled off-screen.
- Mobile viewports simplify blur radii and shadow spreads for 60fps rendering on low-power devices.
