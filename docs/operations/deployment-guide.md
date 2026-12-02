# CYRVANTA Deployment Guide

> **Deployment Gate**: Do NOT deploy to a public internet environment or enable live-money trading without explicit Product Owner authorization and a completed security & risk audit.

## 1. Local Development Setup (Linux)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
# Edit .env with locally generated secrets
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

## 2. Containerized Local Stack (Docker Compose)

```bash
docker compose -f infrastructure/docker/docker-compose.yml up --build
```

Services started:
- `postgres`: PostgreSQL 16 database with `infrastructure/database/init.sql`
- `redis`: Redis 7 cache/coordination store
- `backend`: FastAPI backend (`:8000`) connected to PostgreSQL and Redis in `demo` mode
- `web`: Minimal Next.js technical scaffold (`:3000`)

## 3. Isolated Windows MT5 Execution Worker (Optional Demo Integration)

When connecting to an actual MetaTrader 5 **Demo** account:
1. Provision an isolated Windows host/VM with the MetaTrader 5 terminal installed and signed into a **DEMO account only**.
2. Install Python 3.12+ and `pip install MetaTrader5 fastapi uvicorn pydantic`.
3. Configure `CYRVANTA_MT5_BRIDGE_API_KEY` and keep `CYRVANTA_MT5_DEMO_ONLY_ENFORCED=true`.
4. Start the worker over a private VPN / TLS reverse proxy:
   ```bash
   uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port 8700
   ```
5. Point the Linux backend's `CYRVANTA_BROKER_ADAPTER=mt5_bridge` and `CYRVANTA_MT5_BRIDGE_URL` to the secured tunnel.
