# CYRVANTA Production Readiness Gate Checklist

Before any public deployment or transition beyond DEMO accounts, ALL items below MUST be signed off by the Product Owner and Engineering Lead:

- [ ] External legal/trademark review of CYRVANTA brand and regulatory counsel for target jurisdictions.
- [ ] Independent security penetration test & secret-management integration (KMS / Vault).
- [ ] Real historical EUR/USD tick/M15/H4 multi-year out-of-sample & walk-forward validation on verified broker data.
- [ ] Minimum 30–90 trading days of live forward demo validation on Windows MT5 terminal bridge with zero reconciliation discrepancies.
- [ ] Automated PostgreSQL point-in-time recovery tested end-to-end.
- [ ] Separate explicit production authorization signed before setting `CYRVANTA_ALLOW_LIVE_TRADING=true`.
