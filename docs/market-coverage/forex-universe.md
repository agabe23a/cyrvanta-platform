# CYRVANTA Complete Forex Instrument Universe & Micro-Capital Sizing

## 1. Canonical Forex Classification (43 Pairs)

Classification (Major / Minor / Exotic) is strictly separated from **broker availability** (`broker_available`), which is discovered dynamically from the connected broker adapter.

- **Majors (7)**: `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `USDCAD`, `AUDUSD`, `NZDUSD`
- **Minors / Crosses (21)**: `EURGBP`, `EURJPY`, `EURCHF`, `EURAUD`, `EURCAD`, `EURNZD`, `GBPJPY`, `GBPCHF`, `GBPAUD`, `GBPCAD`, `GBPNZD`, `AUDJPY`, `AUDCAD`, `AUDCHF`, `AUDNZD`, `NZDJPY`, `NZDCAD`, `NZDCHF`, `CADJPY`, `CADCHF`, `CHFJPY`
- **Exotics (15)**: `USDTRY`, `USDZAR`, `USDMXN`, `USDSGD`, `USDHKD`, `USDPLN`, `USDSEK`, `USDNOK`, `USDTHB`, `EURTRY`, `EURZAR`, `EURPLN`, `GBPZAR`, `USDCNH`, `USDDKK`
- **Additional Multi-Asset Registry Entries**: `XAUUSD` (Commodities), `US500` (Indices), `BTCUSD` (Digital Assets — Phase 7).

---

## 2. Broker Symbol Discovery & Mapping (`trading/market_data/symbol_mapper.py`)

Real Forex brokers frequently decorate canonical names with prefixes or suffixes:
- Suffixes: `EURUSDm`, `EURUSD.raw`, `EURUSD.pro`, `EURUSD_i`, `EURUSD-ECN`, `EURUSDc`
- Prefixes: `FX:EURUSD`, `m.GBPUSD`, `#USDJPY`
- Separators: `EUR/USD`, `EUR_USD`

`BrokerSymbolMapper` parses arbitrary broker symbol tables, maps them cleanly back to canonical 6-letter ISO pairs, records broker-specific specifications (contract size, min/max/step lots, tick size, spreads, swaps), discovers additional non-core crosses offered by the broker, and marks any pair absent from the broker as `broker_available = False` so CYRVANTA Radar and Execution NEVER fabricate signals on unavailable instruments.

---

## 3. Adaptive Micro-Capital Sizing (Supporting Accounts Down to `$10`)

On a standard FX account (`contract_size = 100,000`, `min_lot = 0.01` = `$0.10/pip`), a `$10` account risking 1% (`$0.10`) with a 20-pip Stop Loss requires `$0.005/pip` (`50 units`) — smaller than a `0.01` standard lot.

CYRVANTA solves this honestly and safely via `account_lot_mode`:

| Account Lot Mode | Contract Size (Units / 1.0 Lot) | Min Lot | Pip Value at Min Lot (XXX/USD) | Suitable Equity Range |
| :--- | ---: | ---: | ---: | :--- |
| `standard` | `100,000` | `0.01` (1,000 units) | `$0.10 / pip` | `$500+` |
| `mini` | `10,000` | `0.01` (100 units) | `$0.01 / pip` | `$100+` |
| `cent` / `micro` | `1,000` | `0.01` (10 units) | `$0.001 / pip` | **`$10+`** |
| `nano` | `100` | `0.01` (1 unit) | `$0.0001 / pip` | **`$10+`** (exact unit precision) |

- When `adaptive_micro_sizing=True` (default) and equity is small (e.g., `$10`–`$250`), `PositionSizer` automatically selects the effective micro/nano/cent contract scaling supported by the demo/broker profile and computes exact units while strictly honoring `max_per_trade_pct` (never silently over-risking!).
- If a connected broker strictly forbids sub-`0.01` standard lots, `RiskEngine` rejects the oversized trade with `POSITION_SIZE_TOO_SMALL` and explains the exact minimum capital or cent/nano account mode needed.
