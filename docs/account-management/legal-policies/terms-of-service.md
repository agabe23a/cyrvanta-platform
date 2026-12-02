# CYRVANTA Terms of Service

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)
**Legal Review Notice**: *This document is a comprehensive operational legal specification prepared for CYRVANTA's pre-launch Demo platform. Prior to commercial publication or live-money deployment, it must be reviewed and ratified by qualified legal counsel in each target operating jurisdiction.*

---

## 1. Definitions & Scope
- **"CYRVANTA"** ("we", "us", "Platform") refers to the provisional financial software technology platform providing algorithmic market analysis, quantitative research, deterministic risk controls, and broker-adapter execution tooling.
- **"User"** ("Trader", "Customer", "you") refers to an individual or authorized entity accessing the public website or an authenticated workspace.
- **"Workspace"** refers to a tenant-isolated environment containing configurations, risk limits, strategy toggles, broker metadata, backtests, and audit logs.
- **"Demo Environment"** refers to simulated trading infrastructure executing against virtual balances without real monetary risk.

## 2. Nature of the Platform — Software Only, Not a Broker or Adviser
1. CYRVANTA is strictly a **financial technology software platform**. CYRVANTA is **not** a regulated broker-dealer, liquidity provider, custodian, asset manager, fiduciary, or licensed investment adviser.
2. CYRVANTA never accepts, holds, pools, or transfers customer trading funds. All trading balances and order executions occur solely at the User's selected third-party broker or inside CYRVANTA's simulated Demo broker.
3. Nothing displayed on the Platform—including CYRVANTA Radar signals, Market Intelligence, Economic Calendar entries, backtest reports, or AI Market Analyst responses—constitutes personalized investment advice, solicitation, or a recommendation to buy or sell any financial instrument.

## 3. Account Eligibility & Customer Verification
1. **Minimum Age**: You must be at least **18 years of age** (or the age of legal majority in your jurisdiction, whichever is greater) to register an account.
2. **Jurisdictional Restrictions**: Access is prohibited from embargoed or restricted jurisdictions configured in our Account Policy Framework (currently including `KP`, `IR`, `SY`, `CU`, subject to legal updates) and anywhere algorithmic financial software is unlawful.
3. **Accurate Registration**: You agree to provide accurate identity information, maintain account confidentiality, and complete identity/KYC screening if and when commercial live tiers are offered.

## 4. Demo-First Policy & Autonomy Modes
1. All new workspaces operate strictly in **DEMO mode** by default. Real-money execution is disabled at the server layer unless separately authorized after formal production approval.
2. You are solely responsible for selecting your workspace autonomy mode:
   - **Manual**: Orders are initiated and confirmed solely by you.
   - **Assisted**: The platform stages candidate proposals that require your explicit per-trade confirmation.
   - **Autonomous**: Only strategies explicitly enabled and authorized by you may submit orders subject to your hard server-side Risk Limits.
3. You acknowledge that **Emergency Stop** and **Disable New Trades** controls exist for capital protection, and you remain responsible for monitoring your positions and connected third-party broker accounts.

## 5. Intellectual Property & License
1. CYRVANTA retains all right, title, and interest in its software architecture, source code, design system, trademarks (subject to clearance), and documentation.
2. Subject to compliance with these Terms and any applicable subscription tier, we grant you a limited, revocable, non-exclusive, non-transferable license to access and use the Platform for lawful research and demo trading.
3. You retain ownership of your custom watchlists, trade journals, and private strategy parameter configurations.

## 6. Third-Party Services & Market Data
1. Certain views integrate third-party charting (e.g., TradingView widgets), broker bridges (e.g., MetaTrader 5 demo terminals), or external economic calendar providers.
2. Third-party services are governed by their respective terms and commercial licenses. CYRVANTA does not guarantee uninterrupted availability, latency, or accuracy of third-party feeds and automatically rejects trading when market data becomes stale.

## 7. Security Responsibilities
You agree to use a strong unique password, protect your Multi-Factor Authentication (TOTP) device, use trading-only broker credentials without withdrawal permissions, and immediately revoke compromised sessions via Account Settings.

## 8. Disclaimers & Limitation of Liability
1. THE PLATFORM IS PROVIDED **"AS IS"** AND **"AS AVAILABLE"** WITHOUT WARRANTIES OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, OR NON-INFRINGEMENT.
2. **NO PROFIT GUARANTEE**: Past, simulated, synthetic, or backtested results are never indicative of future performance. You bear 100% of any financial decisions made outside the Demo environment.
3. To the fullest extent permitted by law, CYRVANTA shall not be liable for indirect, incidental, special, consequential, or punitive damages, lost profits, execution slippage, broker outages, or internet disruptions.

## 9. Suspension, Termination & Account Deletion
1. You may revoke sessions or delete your account at any time from Account Settings, subject to statutory security/audit log retention obligations.
2. We may immediately suspend or terminate accounts that violate our Acceptable Use Policy, attempt to circumvent security or Risk Engine controls, or trigger compliance/sanctions blocks.

## 10. Amendments & Governing Law
We track legal agreement acceptance by semantic version (e.g., `v1.0.0`). Material updates will require renewed consent prior to continued platform access. Governing jurisdiction and dispute resolution venue shall be specified upon corporate incorporation and counsel ratification.
