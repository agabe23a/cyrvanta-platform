# CYRVANTA Product Specification

**Product Name**: CYRVANTA (provisional)
**Tagline**: INTELLIGENCE. PRECISION. CONTROL.
**Category**: Multi-Asset Algorithmic Trading Intelligence SaaS

---

## 1. Product Vision & Credibility Standards

CYRVANTA combines quantitative market analysis, structured strategy coordination, portfolio tracking, deterministic risk enforcement, and broker-isolated execution into a single transparent software platform.

- **Target Audiences**: Individual retail traders (Phase 1–6), professional discretionary/systematic traders, trading teams, and institutional desks (Phase 7+).
- **Business Model**: Software as a Service (SaaS) with multi-tenant workspaces and tiered strategy/execution capabilities.
- **Credibility Policy**: CYRVANTA never advertises guaranteed returns. All analytics report gross vs. net P/L after spreads, commissions, and slippage, and every trade preserves a 7-point audit trail.

---

## 2. Phased Instrument & Strategy Scope

| Horizon | Markets | Broker Integration | Strategies |
| :--- | :--- | :--- | :--- |
| **Milestone 1 (Current — Phases 1–6)** | Forex: `EURUSD` (M15 entry / H4 directional context) | Simulated Demo Broker + Isolated Windows MT5 Bridge (Demo only) | Trend Following (`v1.0.0`) |
| **Milestone 2 (Phase 7)** | Additional FX majors, Commodities (Gold / `XAUUSD`), Global Equity Indices (`US500`, `NAS100`) | Multi-broker adapters (MT5, FIX/REST liquidity adapters) | Mean Reversion, Breakout, Regime-switched ensembles |
| **Milestone 3 (Phase 7+)** | Digital Assets (subject to exchange & regulatory review) | Compliant exchange adapters | Portfolio-level multi-asset optimization |

---

## 3. Autonomy Modes

Every workspace operates in one of three explicit autonomy modes:

1. **MANUAL**: The trader initiates orders manually via the Trade Panel. All manual orders MUST still pass deterministic Risk Engine checks (stop-loss requirement, daily loss limit, max drawdown, max exposure, kill-switch).
2. **ASSISTED (Default)**: The Market Intelligence and Strategy Engines analyze the market and generate candidate `TradeSignal` proposals. Execution requires explicit user approval referencing the proposal ID.
3. **AUTONOMOUS**: Explicitly enabled strategies may submit signals to the Risk Engine and, if approved, execute automatically within strict account-level risk ceilings.

**Universal Safety Invariants Across All Modes**:
- Instant **Emergency Stop** (kill-switch) halting all new executions and optionally flattening open positions.
- **Disable New Trades** toggle allowing safe position wind-down.
- Full 7-point decision audit log for every accepted and rejected trade intent.
- Strict **Demo-Only** enforcement throughout development and validation.
