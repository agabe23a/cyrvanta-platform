# CYRVANTA Security Policy

## 1. Foundational Security Controls

1. **Authentication**: Passwords hashed using `bcrypt` with automatic per-user salt. Short-lived signed JWT access tokens (`HS256` with minimum 32-byte secret) and refresh tokens.
2. **Role-Based Access Control (RBAC)**:
   - `user`: Read-only workspace analytics, market overview, and personal profile.
   - `trader`: Configure strategies, approve assisted trades, adjust bounded risk limits, trigger/reset emergency stop within owned workspace.
   - `admin`: Workspace administration, user role management, full audit access.
3. **Multi-Tenant Isolation**: Every workspace-scoped API route verifies `workspace.owner_id == current_user.id` (or admin override) before reading or mutating records. Cross-tenant IDs return `403 Forbidden` / `404 Not Found`.
4. **Encrypted Secrets at Rest**: Broker credentials (MT5 demo login, password, server, bridge key) are encrypted via Fernet (`AES-128-CBC` + `HMAC-SHA256`) using `CYRVANTA_ENCRYPTION_KEY` before database storage. Decrypted secrets are NEVER returned by API endpoints, NEVER embedded in frontend bundles, and automatically scrubbed from structured logs.
5. **Input Validation & Injection Prevention**: Strict Pydantic v2 schemas validate every payload; SQLAlchemy parameterized ORM queries prevent SQL injection.
6. **API Rate Limiting**: Sliding-window per-client rate limiting protects auth and trading endpoints against brute force and runaway scripts.
7. **HTTP Security Headers**: Middleware attaches `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on API responses.
8. **Audit Logging**: Security-sensitive actions (registration, login failures, role checks, broker edits, autonomy mode switches, risk limit changes, emergency stops) are recorded in `security_audit_logs`.
