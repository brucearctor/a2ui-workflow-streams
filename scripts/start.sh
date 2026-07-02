#!/usr/bin/env bash
# Start individual components. Useful when you want separate terminals.
# Usage: ./scripts/start.sh temporal|worker|bff|frontend

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"

case "${1:-}" in
  temporal)
    echo "Starting Temporal dev server..."
    temporal server start-dev
    ;;
  worker)
    echo "Starting Order Tracking worker..."
    cd "$ROOT_DIR/backend"
    uv run python -m src.order_tracking.worker
    ;;
  bff)
    echo "Starting FastAPI BFF on :8000..."
    cd "$ROOT_DIR/backend"
    uv run uvicorn src.shared.server:app --port 8000 --reload
    ;;
  frontend)
    echo "Starting React frontend on :5173..."
    cd "$ROOT_DIR/frontend-react"
    npm run dev
    ;;
  *)
    echo "Usage: $0 {temporal|worker|bff|frontend}"
    echo ""
    echo "  temporal  - Start Temporal dev server (:7233, UI at :8233)"
    echo "  worker    - Start the Order Tracking Temporal worker"
    echo "  bff       - Start the FastAPI SSE proxy (:8000)"
    echo "  frontend  - Start the React dev server (:5173)"
    echo ""
    echo "Or use ./scripts/run-demo.sh to start everything at once."
    exit 1
    ;;
esac
