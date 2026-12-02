# Privacy Policy — CYRVANTA (DRAFT v1.0.0)

> **STATUS**: Engineering Draft — Requires legal/GDPR/CCPA counsel review before commercial launch.

1. **Data Collected**: Account identity (name, email, country, age attestation), authentication logs, active session metadata, workspace configurations, encrypted broker metadata, and trade audit records.
2. **Encryption & Protection**: Passwords are salted and hashed (`bcrypt`); sensitive broker credentials are encrypted at rest (`Fernet` AES-128-CBC + HMAC-SHA256) and redacted from logs.
3. **Tenant Isolation**: Customer data is strictly partitioned by workspace ownership and never shared across customer accounts or used to authorize another user's trades.
4. **User Rights**: Users may inspect active sessions, revoke devices, export audit records, or request account deletion subject to statutory audit retention rules.
