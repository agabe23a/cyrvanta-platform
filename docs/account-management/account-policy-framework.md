# CYRVANTA Account Policy & Customer Protection Framework

> **Legal Notice**: This framework implements technical policy controls and draft policy templates. It does **not** constitute legal advice or regulatory approval. Before commercial launch, qualified financial/privacy counsel MUST review all policies and jurisdictional eligibility rules.

---

## 1. Eligibility & Onboarding Controls (`backend/users/policies.py`)

1. **Minimum Age Verification**: Configurable minimum age (default `18` years) validated at registration via declared date of birth / age attestation.
2. **Jurisdiction & Country Restrictions**: Configurable ISO-3166 country allow/block lists (blocking embargoed or unsupported jurisdictions cleanly with transparent error codes).
3. **Identity Verification (KYC) Hook**: Account `kyc_status` lifecycle (`not_required_demo`, `pending`, `verified`, `rejected`) ready for third-party KYC integration before any future live/commercial tier.
4. **Sanctions & Restricted-Party Screening Hook**: Abstract `SanctionsScreener` interface returning audited screening status (`clear`, `manual_review`, `blocked`).
5. **Legal Agreement Consent Versioning**: Registration requires explicit acceptance of current versions of Terms of Service, Privacy Policy, and Risk Disclosure; stored immutably in `user_consents` with timestamp, IP address, and version hash.

---

## 2. Role-Based Access Control (7 Roles)

| Role | Code | Permissions |
| :--- | :--- | :--- |
| **Visitor** | `visitor` | Public homepage, legal policies, public health probe only |
| **Registered User** | `registered_user` (alias: `user`) | Read workspace status, markets, calendar, news, AI Analyst read-only |
| **Demo Trader** | `demo_trader` (alias: `trader`) | Demo execution, Radar controls, risk limit tuning, Emergency Stop, backtests, broker demo links |
| **Subscriber** | `subscriber` | Demo trader permissions + tier-entitled strategies, Simulation Lab, Competition Arena |
| **Support** | `support` | Read-only diagnostic troubleshooting (no access to broker credentials or order execution) |
| **Administrator** | `admin` | User role management, account suspension/unsuspension, security audit logs |
| **Super Administrator** | `super_admin` | Platform-wide policy settings, jurisdiction rules, global system maintenance controls |

---

## 3. Tenant Isolation Guarantee
Every workspace-scoped endpoint verifies `workspace.owner_id == current_user.id` (unless `admin`/`super_admin`). Cross-tenant access attempts return HTTP `403 Forbidden` and write an entry to `security_audit_logs`.
