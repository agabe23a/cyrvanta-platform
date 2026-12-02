#!/usr/bin/env bash
# Launch CYRVANTA V2.0 Backend (FastAPI :8000) and Frontend (Next.js :3000) in DEMO mode.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "[CYRVANTA] Created .env from .env.example (DEMO mode)."
fi

echo "[CYRVANTA] Starting FastAPI backend on http://127.0.0.1:8000 ..."
"$ROOT_DIR/.venv/bin/uvicorn" backend.main:app --host 127.0.0.1 --port 8000 --reload &
BACK_PID=$!

cleanup() {
  echo "[CYRVANTA] Shutting down services..."
  kill "$BACK_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[CYRVANTA] Starting Next.js web application on http://127.0.0.1:3000 ..."
npm --prefix "$ROOT_DIR/apps/web" run dev
