# CYRVANTA Privacy Policy

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)
**Legal Review Notice**: *Prepared to meet GDPR/CCPA privacy-by-design architectural standards. Formal Data Protection Officer (DPO) and regional legal review is required before commercial launch.*

---

## 1. Categories of Personal Data Collected
We minimize data collection to information strictly required for secure identity management, multi-tenant isolation, and trade auditability:
- **Account & Eligibility Data**: Full name, email address, bcrypt password hash (plaintext passwords are never stored), country code, age attestation, KYC readiness status, and legal consent version logs.
- **Security & Session Telemetry**: Active session IDs (`jti`), device labels, IP addresses, login timestamps, failed-attempt lockout counters, MFA enrollment status (encrypted TOTP secret), and security audit logs.
- **Workspace & Trading Metadata**: Risk limits, strategy configurations, watchlists, demo orders, positions, backtest hashes, and 7-point trade audit records.
- **Encrypted Broker Connection Metadata**: Broker type, account label, server name, and write-only credentials encrypted via Fernet (`AES-128-CBC` + `HMAC-SHA256`).

## 2. How We Use Personal Data (Lawful Basis)
1. **Contract Performance**: Authenticating sessions, operating your isolated workspace, enforcing server-side risk controls, and displaying your trading journal.
2. **Security & Fraud Prevention**: Preventing brute-force attacks, enforcing RBAC and tenant isolation, and auditing security-critical actions.
3. **Legal & Compliance Obligations**: Verifying minimum age, enforcing jurisdictional restrictions, and maintaining immutable legal consent records.
4. **No Sale of Data**: CYRVANTA **never sells** personal data, trading strategies, or order-flow records to third parties.

## 3. Data Security & Cryptographic Controls
- Passwords hashed with `bcrypt` (12 salt rounds).
- Broker credentials and TOTP MFA secrets encrypted at rest with Fernet authenticated encryption using backend-only environment keys.
- Decrypted secrets are **never** returned in API responses, embedded in frontend JavaScript bundles, or written to structured logs (automatic recursive key scrubbing).
- Strict multi-tenant isolation ensures no user can read or mutate another user's workspace, broker connections, AI Analyst context, or audit trail.

## 4. Data Retention & Deletion
- Active account data is retained while your account remains active.
- Revoked session records and security audit logs are retained for operational forensic integrity in accordance with applicable statutory minimums.
- You may request self-service account deletion from Account Settings, which immediately deactivates your account and revokes all active sessions.

## 5. Your Privacy Rights
Depending on your jurisdiction (e.g., GDPR, UK GDPR, CCPA), you have the right to:
1. **Access & Portability**: Inspect your profile, active sessions, and export your Trading Intelligence Journal (CSV) and Trade Audit Trail (JSON).
2. **Correction**: Update inaccurate profile or workspace settings.
3. **Erasure**: Delete your account and revoke sessions.
4. **Session & Device Control**: Inspect and revoke individual signed-in devices at any time.

## 6. International Transfers & Sub-Processors
When optional third-party charting (TradingView) or commercial economic data providers (Trading Economics / FMP) are enabled, only necessary non-sensitive market queries are transmitted. Provider API keys remain strictly server-side.
