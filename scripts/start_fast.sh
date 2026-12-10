#!/usr/bin/env bash
# CYRVANTA Fast Production-Mode Local Launcher (Ubuntu/Linux/macOS)
# Runs prebuilt Next.js (`next start`) + Uvicorn so every route loads in <150ms
# instead of waiting for Next.js dev-mode on-demand compilation.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f ".env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

if [[ ! -d "apps/web/.next" ]]; then
  echo "[1/3] Building optimized Next.js production bundle (one-time)..."
  npm --prefix apps/web run build
fi

echo "[2/3] Starting CYRVANTA FastAPI backend on http://127.0.0.1:8000 ..."
.venv/bin/uvicorn backend.api.app:app --host 127.0.0.1 --port 8000 &
API_PID=$!

cleanup() {
  echo ""
  echo "Stopping CYRVANTA services..."
  kill "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[3/3] Starting prebuilt CYRVANTA Web UI on http://127.0.0.1:3000 ..."
npm --prefix apps/web run start -- -p 3000
