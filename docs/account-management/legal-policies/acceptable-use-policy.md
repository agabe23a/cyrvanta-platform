# CYRVANTA Acceptable Use Policy

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)  
**Review Status**: Comprehensive engineering draft pending external legal counsel review prior to commercial public launch.

---

## 1. Permitted Use
CYRVANTA ("the Platform") may be used exclusively for lawful quantitative research, multi-market technical and macroeconomic analysis, educational simulation, strategy backtesting, and explicitly authorized demo or broker-connected trading within your configured risk boundaries.

## 2. Strictly Prohibited Conduct
Users, API clients, and automated workflows must **never**:

1. **Circumvent Safety Controls**: Attempt to bypass, forge, replay, tamper with, or disable the server-side Risk Engine, `RiskApproval` verification, Demo-only environment locks, economic blackout guards, or Emergency Stop controls.
2. **Unauthorized Access & Tenant Probing**: Attempt to read, modify, or infer another customer's workspace data, encrypted broker credentials, session tokens, or audit records, or attempt privilege escalation across Role-Based Access Control (RBAC) roles.
3. **Abusive Load, Automation Spam & Unlawful Scraping**: Execute denial-of-service floods, circumvent API sliding-window rate limiters, abuse backtesting or simulation endpoints to degrade service for other tenants, or unlawfully scrape or commercially redistribute third-party market, news, or economic-calendar data feeds without direct data-vendor licensing.
4. **Market Manipulation & Prohibited Trading Practices**: Use the Platform to execute wash trading, spoofing, layering, quote stuffing, abusive latency arbitrage prohibited by your broker's client agreement, or any form of market manipulation barred under applicable financial market laws.
5. **Sanctions, Age & Identity Misrepresentation**: Falsify age, country of residence, identity, or corporate authority to bypass age eligibility (18+), restricted-jurisdiction blocks, or compliance screening checks.
6. **Unauthorized Credential Sharing**: Share account passwords, TOTP MFA secrets, JWT access tokens, or MT5 Windows Bridge API keys with unauthorized third parties, or connect broker accounts you are not legally authorized to operate.

## 3. Broker & Third-Party Agreement Compliance
When connecting CYRVANTA to an external broker (such as MetaTrader 5 Demo via the isolated Windows MT5 Bridge), you remain solely responsible for ensuring that automated trading, order modification frequency, and strategy behavior comply with your broker's terms of business and applicable local regulations.

## 4. Responsible Security Disclosure
If you discover a potential security vulnerability, authentication flaw, or risk-control bypass in CYRVANTA, do not exploit it or access non-owned workspace data. Report findings responsibly to the CYRVANTA security team with minimal proof-of-concept details.

## 5. Monitoring, Audit & Enforcement
All authentication events, broker configuration changes, order submissions, risk overrides, and administrative actions are recorded in immutable security and trade audit logs (`security_audit_logs` and `trade_audit_records`). Confirmed violations of this policy may result in immediate session revocation, automated trading suspension, workspace termination, permanent account deletion, and disclosure to relevant regulatory or law-enforcement authorities where required by law.
