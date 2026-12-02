# CYRVANTA External Data & Market Provider Registry

> **Commercial Licensing Policy**: Never assume a free/developer API tier grants commercial SaaS redistribution rights. Production commercial redistribution MUST be licensed directly with the chosen provider before public launch. All provider API keys live exclusively on the backend; frontend clients never see provider credentials.

---

## 1. Economic Calendar & Macro Data Providers Evaluated

| Provider | Coverage & Accuracy | Free / Dev Plan Restrictions | Commercial Redistribution | Rate Limits & Caching Strategy | Adapter Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Trading Economics** (`api.tradingeconomics.com`) | 190+ countries, institutional macro calendar (actual, previous, revised, consensus, importance 1–3), accurate UTC timestamps, historical releases | Free guest key (`guest:guest`) limited to small sample countries (Mexico, New Zealand, Sweden, Thailand) — **NOT suitable for USD/EUR/GBP production** | Requires paid **Enterprise / Commercial Redistribution** license (tiered by seats/redistribution; confirm direct quote with TE sales) | Burst limits apply per tier; CYRVANTA caches responses server-side (60–300s TTL) with exponential backoff | **Implemented**: `TradingEconomicsAdapter` |
| **Financial Modeling Prep (FMP)** (`financialmodelingprep.com`) | Global economic calendar (US/EU/UK/JP/etc.), actual/estimate/previous/impact, UTC timestamps, macro & FX news endpoints | Free tier capped (~250 req/day) and typically restricted to personal/non-commercial evaluation; economic calendar endpoint often requires paid Starter/Ultimate tier | Requires **Commercial / Redistribution** agreement before redistributing feeds to SaaS end-users | Strict per-minute & daily request caps; server-side shared cache prevents per-user API fan-out | **Implemented**: `FMPCalendarAdapter` |
| **FXStreet / ForexFactory (Evaluated — Not Recommended for Unlicensed Scraping)** | Popular retail FX calendars | ForexFactory explicitly prohibits unauthorized scraping; FXStreet offers licensed B2B calendar feeds only via commercial contract | Commercial B2B license required | N/A — never scrape unlicensed calendars | Evaluated & Rejected without B2B license |
| **CYRVANTA Demo Reference Provider** (`DemoReferenceCalendarProvider`) | Deterministic realistic upcoming USD/EUR/GBP/JPY/AUD macro schedule (CPI, FOMC, ECB, NFP, BoE, GDP) | Offline development & demo mode only — **explicitly tagged `data_source="demo_reference"`** | Internal demo only; never presented as live paid telemetry | Unlimited (local deterministic) | **Implemented** (Active default when no paid API key is configured) |

---

## 2. Charting & Market Analysis Integration

| Provider | Usage in CYRVANTA | Licensing & Notes | Implementation |
| :--- | :--- | :--- | :--- |
| **TradingView Advanced Real-Time Chart Widget** | Embedded interactive multi-timeframe FX charting (`EURUSD`, Majors, Minors, Exotics) on Dashboard & Trade views | Free TradingView embed widget is permitted under TradingView widget attribution terms (must retain TradingView attribution; for white-label broker-feed charting, license **TradingView Charting Library** separately) | **Implemented**: `TradingViewChart.tsx` with automatic interactive SVG Candlestick fallback when offline or blocked |
| **MetaTrader 5 Demo Bridge** (`MT5BridgeClient`) | Isolated Windows MT5 terminal adapter for real demo quotes, symbol discovery, and execution | Requires Windows host + broker demo account | **Implemented** (`trading/brokers/mt5/`) |

---

## 3. Central Provider Adapter Contract (`trading/economic_calendar/providers.py`)

Every external provider adapter implements:
1. Configuration via environment variables only (`CYRVANTA_TE_API_KEY`, `CYRVANTA_FMP_API_KEY`).
2. Server-side TTL caching (`cache_ttl_seconds`) + rate-limit tracking.
3. UTC normalization (`ensure_utc`) & strict Pydantic validation.
4. Structured error handling & health reporting exposed to **System Observatory**.
5. Transparent `data_source` and `is_live_provider` metadata so the UI never disguises demo data as live commercial feeds.
