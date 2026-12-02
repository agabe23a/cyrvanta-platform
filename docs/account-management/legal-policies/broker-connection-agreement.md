# CYRVANTA Third-Party Broker & MT5 Connection Agreement

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)

---

## 1. Independent Broker Relationship
Your relationship with any third-party brokerage (including MetaTrader 5 demo brokers or future REST/FIX liquidity providers) is entirely separate from CYRVANTA. CYRVANTA does not endorse, regulate, or guarantee the solvency, execution quality, or pricing of any third-party broker.

## 2. Credential Security & Least Privilege
1. **Trading-Only Access**: Whenever supported by your broker, supply **demo** or **trading-only** credentials with deposit, transfer, and withdrawal permissions strictly disabled.
2. **Encryption at Rest**: CYRVANTA encrypts submitted broker credentials server-side using Fernet (`AES-128-CBC` + `HMAC-SHA256`) before database persistence and never returns decrypted passwords to the frontend or application logs.
3. **Revocation**: You may deactivate or delete any broker connection inside **Settings → Broker & MT5 Automation** at any time, and you should additionally rotate passwords directly in your broker's client portal.

## 3. MetaTrader 5 Windows Bridge Architecture
Because the official MetaTrader 5 Python interface requires a Windows MT5 terminal process, CYRVANTA communicates over an authenticated bridge (`MT5BridgeClient` → `windows_mt5_worker.py`). While `CYRVANTA_MT5_DEMO_ONLY_ENFORCED=true`, the bridge verifies `ACCOUNT_TRADE_MODE_DEMO` and automatically refuses live real-money terminals.

## 4. Broker Specifications & Reconciliation
Instrument availability, symbol naming prefixes/suffixes, contract sizes, minimum lot floors, spreads, swaps, and fills are controlled solely by your broker. CYRVANTA runs position reconciliation against broker state and automatically disables new trades if an unexplained discrepancy is detected.

## 5. Magic Numbers, Order Identification & Slippage Limits
Automated orders routed to MetaTrader 5 are tagged with your workspace's configured MT5 **Magic Number** and unique `client_order_id` so CYRVANTA can distinguish its own managed positions from manual trades placed directly inside your broker terminal. You are responsible for ensuring Magic Numbers do not collide with third-party Expert Advisors running on the same account. Configured maximum slippage tolerances and spread caps are enforced at signal validation and order submission time, though brokers may still apply market-order slippage during extreme liquidity gaps.

## 6. Outages, Disconnections & Fail-Safe Behavior
If a broker terminal restarts, loses internet connectivity, or the Windows MT5 Bridge becomes unreachable, CYRVANTA immediately marks the broker subsystem `disconnected`, halts new automated entries, and refuses to fabricate fills or synthetic prices. Existing open positions remain governed by the broker-side stop-loss and take-profit orders attached at submission time.
