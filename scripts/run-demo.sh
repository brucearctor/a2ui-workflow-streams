#!/usr/bin/env bash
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
    kill $TEMPORAL_PID $WORKER_PID $BFF_PID $FRONTEND_PID $AUDIENCE_PID 2>/dev/null || true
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
echo -e "\n${GREEN}[1/5]${NC} Starting Temporal dev server..."
temporal server start-dev --log-level error &
TEMPORAL_PID=$!
sleep 3

# 2. Worker
echo -e "${GREEN}[2/5]${NC} Starting Order Tracking worker..."
cd "$ROOT_DIR/backend"
uv run python -m src.order_tracking.worker &
WORKER_PID=$!
sleep 2

# 3. BFF
echo -e "${GREEN}[3/5]${NC} Starting FastAPI BFF on :8000..."
uv run uvicorn src.shared.server:app --port 8000 --reload --log-level warning &
BFF_PID=$!
sleep 2

# 4. Frontend
echo -e "${GREEN}[4/5]${NC} Starting React presenter on :5173..."
cd "$ROOT_DIR/frontend-react"
npm run dev &
FRONTEND_PID=$!

# 5. Audience kiosk
echo -e "${GREEN}[5/5]${NC} Starting audience kiosk on :5174..."
cd "$ROOT_DIR/frontend-audience"
npm run dev &
AUDIENCE_PID=$!

echo -e "\n${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  All services running!${NC}"
echo -e ""
echo -e "  Presenter:  ${CYAN}http://localhost:5173${NC}  (full demo)"
echo -e "  Audience:   ${CYAN}http://localhost:5174${NC}  (kiosk for phones)"
echo -e "  BFF:        ${CYAN}http://localhost:8000${NC}"
echo -e "  Temporal:   ${CYAN}http://localhost:8233${NC}"
echo -e ""
echo -e "  To expose to phones: ${YELLOW}./scripts/tunnel.sh${NC}"
echo -e "  Press ${YELLOW}Ctrl+C${NC} to stop all services"
echo -e "${CYAN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"

wait
