#!/usr/bin/env bash
# CYRVANTA Ubuntu Linux Real MT5 Execution Launcher (Docker Wine + HTTP Bridge)
# Works on Ubuntu/Debian/Pop!_OS/Fedora without needing a Windows PC!
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=================================================================="
echo "  CYRVANTA — Ubuntu Linux MetaTrader 5 Real Execution Bridge"
echo "=================================================================="

if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] Docker is not installed. Install Docker first:"
  echo "  sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2"
  echo "  sudo usermod -aG docker \$USER && newgrp docker"
  exit 1
fi

# Load local .env safely without leaking secrets
if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

if [[ -z "${CYRVANTA_MT5_BRIDGE_API_KEY:-}" ]]; then
  echo "[WARN] CYRVANTA_MT5_BRIDGE_API_KEY is not set in .env."
  echo "       Using local loopback dev key (update .env before production)."
  export CYRVANTA_MT5_BRIDGE_API_KEY="cyrvanta-local-mt5-bridge-key"
fi

echo "[1/3] Starting isolated Wine MetaTrader 5 container (noVNC :6080, RPyC :18812)..."
if docker compose version >/dev/null 2>&1; then
  docker compose -f docker-compose.mt5-ubuntu.yml up -d
else
  docker-compose -f docker-compose.mt5-ubuntu.yml up -d
fi

echo ""
echo "[2/3] Checking Python mt5linux bridge dependency in .venv..."
if [[ ! -x ".venv/bin/python" ]]; then
  echo "[ERROR] .venv not found. Run: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi
if ! .venv/bin/python -c "import mt5linux" >/dev/null 2>&1; then
  echo "      Installing mt5linux inside .venv..."
  .venv/bin/pip install -q mt5linux
fi

echo ""
echo "=================================================================="
echo "  STEP A: Open MT5 Terminal in your browser:"
echo "          http://127.0.0.1:6080"
echo "  STEP B: Inside MT5, click File -> Login to Trade Account:"
echo "          Server: XMGlobal-MT5 6 (or your broker server)"
echo "          Enable 'Algo Trading' in the MT5 toolbar."
echo "  STEP C: CYRVANTA MT5 HTTP Bridge is now listening on:"
echo "          http://127.0.0.1:8700"
echo "          Go to CYRVANTA -> Settings -> Brokers -> Test Connection"
echo "=================================================================="
echo ""

export CYRVANTA_MT5LINUX_HOST="${CYRVANTA_MT5LINUX_HOST:-127.0.0.1}"
export CYRVANTA_MT5LINUX_PORT="${CYRVANTA_MT5LINUX_PORT:-18812}"
export CYRVANTA_MT5_DEMO_ONLY_ENFORCED="${CYRVANTA_MT5_DEMO_ONLY_ENFORCED:-true}"

echo "[3/3] Starting CYRVANTA MT5 Execution Bridge on http://127.0.0.1:8700 ..."
exec .venv/bin/uvicorn trading.brokers.mt5.windows_mt5_worker:app \
  --host 127.0.0.1 \
  --port 8700
