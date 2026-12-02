# CYRVANTA Credential & Secret Management

## 1. Non-Negotiable Rules

- **NEVER commit `.env`, API keys, broker passwords, private keys, or database dumps to Git.**
- **Trading-Only Credentials**: When integrating MetaTrader 5 or future brokers, always provision demo or trading-only API credentials with **withdrawal permissions explicitly disabled**.
- **Environment Separation**: Demo and production environments must use completely separate JWT keys, Fernet encryption keys, databases, and broker endpoints.

## 2. Key Generation Commands

```bash
# 1. JWT Signing Secret
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 2. Fernet Symmetric Encryption Key (for broker credentials at rest)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 3. Secret Rotation Procedure

1. Provision the new encryption key via secret manager (Vault / KMS / environment).
2. Re-encrypt `broker_connections.encrypted_credentials` using `MultiFernet` rotation script.
3. Rotate `CYRVANTA_JWT_SECRET_KEY` (forces clean re-authentication of active sessions).
4. Record the rotation event in `security_audit_logs`.

## 4. Log Scrubbing

`shared/utilities/logging.py` recursively redacts any dictionary keys matching `password`, `secret`, `token`, `api_key`, `authorization`, `credential`, or `private_key` before JSON serialization.
