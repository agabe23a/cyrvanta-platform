# CYRVANTA Legal, Regulatory & Operating-Model Readiness (Foundation 12)

> **CRITICAL DISCLAIMER**: Technical readiness is **NOT** legal authorization, licensing, or regulatory approval. CYRVANTA holds **zero** regulatory licenses in Kenya, the United Kingdom, the European Union, the United States, or any other jurisdiction. No external client capital may be accepted, managed, pooled, or traded without formal legal counsel sign-off and active regulator authorization.

## 1. Operating-Model Architecture Segregation

CYRVANTA enforces explicit workspace-level separation via `WorkspaceModel.operating_mode` (`shared/constants/markets.py:OperatingMode`):

| Operating Mode | Capital Source | Technical Controls Enforced | Legal Authorization Required |
| :--- | :--- | :--- | :--- |
| `paper_demo` | Simulated / Demo only | Live trading blocked; demo-only adapters enforced; zero real capital at risk. | Standard software Terms of Service & Risk Disclosure. |
| `proprietary_internal` | Company / Founder own balance sheet | Requires `CYRVANTA_ALLOW_LIVE_TRADING=true`, explicit live risk acknowledgment, verified active LIVE broker connection, central RiskEngine + append-only audit trail. | Proprietary trading entity registration, broker onboarding, tax/accounting compliance; venue-specific algo rules if accessing regulated exchanges (e.g., MiFID II RTS 6). |
| `external_client_managed` | Third-party / Client capital | **Blocked from LIVE execution** in code unless `CYRVANTA_LEGAL_COUNSEL_APPROVED=true` AND `user.kyc_status == "verified"`. Multi-tenant workspace isolation, RBAC, tamper-evident audit logs, account segregation boundaries. | **Mandatory regulatory license** before onboarding any client funds (see §2). |

## 2. Jurisdiction-Specific Regulatory Obligations

### Kenya — Capital Markets Authority (CMA)
- **Primary Statute**: Capital Markets Act (Cap 485A) & **Capital Markets (Online Foreign Exchange Trading) Regulations, 2017** (and Licensing Requirements General Regulations).
- **Relevant Licensing Categories**:
  1. **Online Foreign Exchange Money Manager**: Required to manage online FX/CFD portfolios on behalf of third-party investors for management/performance fees.
  2. **Non-Dealing Online Foreign Exchange Broker** (KES 30M paid-up capital) / **Dealing Online FX Broker** (KES 50M paid-up capital): Required if acting as a broker or liquidity intermediary.
  3. **Investment Adviser (Automated / Robo-Advisor)** & **Intermediary Service Platform (ISP)**: Applicable to automated algorithmic advisory or distribution platforms targeting Kenyan investors.
- **Core Mandatory Controls**: Client-fund segregation in approved Kenyan commercial banks, retail leverage cap (400:1), ban on binary options and retail local-currency FX pairs, mandatory loss-rate disclosures, prohibition on unlicensed solicitation of Kenyan retail investors, and compliance with the **Kenya Data Protection Act, 2019** (ODPC registration).

### European Union & United Kingdom — ESMA / MiFID II (Article 17 & RTS 6) & UK FCA
- **Proprietary Algorithmic Firms (PTFs)** accessing regulated venues: Pre-trade risk controls (price collars, max order values, throttles), kill switch, conformance testing, annual RTS 6 self-assessment, and MAR market-abuse surveillance.
- **External Capital / Client-Facing**: Full investment-firm authorization (FCA / NCA), CASS client-asset segregation, best-execution TCA reporting, suitability/appropriateness assessments, and strict separation of proprietary vs client order flow.

### United States — SEC, CFTC, FINRA, NFA
- **Futures / Retail FX Money Management**: CFTC Commodity Trading Advisor (CTA) / Commodity Pool Operator (CPO) registration and NFA membership.
- **Equities / Securities**: SEC/FINRA Broker-Dealer or RIA registration, SEC Rule 15c3-5 (Market Access Rule) pre-trade risk controls, Pattern Day Trader (PDT) enforcement, and CAT/audit trail retention.

## 3. Technical Foundations Implemented vs. Legal Gaps Remaining

- **Implemented Technically**:
  - Workspace `operating_mode` segregation and fail-closed `external_client_managed` live execution gate (`backend/api/routes/auth.py`).
  - Database-enforced append-only triggers on `audit_hash_chain`, `trade_audit_records`, and `security_audit_logs` (`backend/database/session.py`), plus HMAC-SHA256 hash chaining (`trading/analytics/passport.py`).
  - Multi-tenant RBAC, encrypted write-only broker credentials, revocable sessions with refresh-token reuse detection, and MFA enforcement.
  - Explicit separation of `live_broker`, `paper_broker`, `simulated_demo`, `backtest_historical`, and `backtest_synthetic` performance provenance.
- **Remaining Legal & Operational Prerequisites Before External Capital**:
  - Formal legal opinion and regulator licensing (CMA / FCA / SEC / CFTC as applicable).
  - Independent third-party KYC/AML & OFAC/UN/EU sanctions provider integration.
  - External WORM / SIEM log shipping with independent key-custody (KMS/HSM) and regulator-mandated 5–7 year immutable retention archives.
  - Client-level capital-accounting ledger (NAV, high-water mark fees, investor statements) and qualified custodian integration.
