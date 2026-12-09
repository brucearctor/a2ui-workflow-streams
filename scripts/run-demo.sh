#!/usr/bin/env bash

# ── Pre-flight checks ────────────────────────────────────────────────
if [ ! -f .env ]; then
    if [ -f .env.example ]; then
        echo "⚠️  No .env found. Copying .env.example → .env"
        cp .env.example .env
    fi
fi

CALLER_OFFLINE_MODE="${OFFLINE_MODE:-}"

# Source .env if it exists
if [ -f .env ]; then
    set -a; source .env; set +a
fi

if [ -n "$CALLER_OFFLINE_MODE" ]; then
    export OFFLINE_MODE="$CALLER_OFFLINE_MODE"
fi

# ── Auth validation ─────────────────────────────────────────────────
if [ "${OFFLINE_MODE:-false}" = "true" ]; then
    echo "ℹ️  Auth: OFFLINE_MODE=true — using instant canned demo responses"
elif [ -n "${GOOGLE_API_KEY:-}" ]; then
    echo "✅ Auth: GOOGLE_API_KEY set (${GOOGLE_API_KEY:0:8}...)"
elif [ "${GOOGLE_GENAI_USE_VERTEXAI:-}" = "true" ]; then
    ADC_FILE="$HOME/.config/gcloud/application_default_credentials.json"
    if [ -f "$ADC_FILE" ]; then
        echo "✅ Auth: Vertex AI (project=${GOOGLE_CLOUD_PROJECT:-not set})"
    else
        echo "⚠  Auth: Vertex AI enabled but no ADC found!"
        echo "   Fix: gcloud auth application-default login"
        echo "   Or:  set GOOGLE_API_KEY in .env instead"
        echo ""
        echo "   Demo will use canned responses until auth is fixed."
    fi
else
    echo "ℹ️  Auth: No API key or Vertex AI configured"
    echo "   AI Concierge will use canned responses (demo still works!)"
    echo "   For live AI: set GOOGLE_API_KEY in .env"
    echo "   Get a key:   https://aistudio.google.com/apikey"
fi

echo "✅ Environment validated"

# Start all components for the demo.
# Usage: ./scripts/run-demo.sh
#
# Prerequisites:
#   - temporal CLI installed (brew install temporal)
#   - uv installed
#   - node/npm installed
#   - backend deps: cd backend && uv sync
#   - frontend deps: cd frontend-react && npm install

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

cleanup() {
    echo -e "\n${YELLOW}Shutting down...${NC}"
    kill ${TEMPORAL_PID:-} ${BFF_PID:-} ${FRONTEND_PID:-} ${AUDIENCE_PID:-} 2>/dev/null || true
    wait 2>/dev/null || true
    echo -e "${GREEN}Done.${NC}"
}
trap cleanup EXIT INT TERM

echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${CYAN}  A2UI + Temporal Workflow Streams Demo${NC}"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"

# Kill anything already running on our ports
PORTS="7233 8000 8233 5173 5174"
STALE_PIDS=$(lsof -ti:${PORTS// /,} 2>/dev/null || true)
if [ -n "$STALE_PIDS" ]; then
    echo -e "\n${YELLOW}⚠ Cleaning up stale processes on ports: ${PORTS}${NC}"
    echo "$STALE_PIDS" | xargs kill -9 2>/dev/null || true
    sleep 1
    echo -e "${GREEN}  Ports cleared.${NC}"
fi

# 1. Temporal dev server
echo -e "\n${GREEN}[1/4]${NC} Starting Temporal dev server..."
temporal server start-dev --log-level error &
TEMPORAL_PID=$!
sleep 3

# 2. BFF (auto-starts worker via WorkerManager)
echo -e "${GREEN}[2/4]${NC} Starting FastAPI BFF on :8000 (auto-starts worker)..."
cd "$ROOT_DIR/backend"
uv run uvicorn src.shared.server:app --port 8000 --reload --log-level warning &
BFF_PID=$!
sleep 3

# 3. Frontend
echo -e "${GREEN}[3/4]${NC} Starting React presenter on :5173..."
cd "$ROOT_DIR/frontend-react"
npm run dev &
FRONTEND_PID=$!

# 4. Audience kiosk
echo -e "${GREEN}[4/4]${NC} Starting audience kiosk on :5174..."
cd "$ROOT_DIR/frontend-audience"
npm run dev &
AUDIENCE_PID=$!

echo -e "\n${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  All services running!${NC}"
echo -e ""
echo -e "  Presenter:  ${CYAN}http://localhost:5173${NC}  (full demo)"
echo -e "  Audience:   ${CYAN}http://localhost:5174${NC}  (kiosk for phones)"
echo -e "  BFF:        ${CYAN}http://localhost:8000${NC}  (manages worker)"
echo -e "  Temporal:   ${CYAN}http://localhost:8233${NC}  (workflow server UI)"
echo -e ""
echo -e "  To expose to phones: ${YELLOW}./scripts/tunnel.sh${NC}"
echo -e "  Press ${YELLOW}Ctrl+C${NC} to stop all services"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"

wait
