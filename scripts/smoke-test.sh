#!/usr/bin/env bash
# Smoke test for A2UI Workflow Streams.
#
# Starts Temporal, worker, and BFF in the background, creates an order,
# fast-forwards through the workflow, captures SSE output, and verifies
# that expected A2UI messages appear in the stream.
#
# Usage: ./scripts/smoke-test.sh
# Exit:  0 on success, 1 on failure

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"
BACKEND_DIR="$ROOT_DIR/backend"

# ── Colors ────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# ── PID tracking ──────────────────────────────────────────────────────
TEMPORAL_PID=""
WORKER_PID=""
BFF_PID=""

cleanup() {
    echo -e "\n${YELLOW}🧹 Cleaning up...${NC}"
    for pid in $BFF_PID $WORKER_PID $TEMPORAL_PID; do
        if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
        fi
    done
    wait 2>/dev/null || true
    echo -e "${GREEN}✓ All processes stopped.${NC}"
}
trap cleanup EXIT INT TERM

# ── Helpers ───────────────────────────────────────────────────────────
fail() {
    echo -e "\n${RED}${BOLD}✗ FAIL:${NC} ${RED}$1${NC}"
    exit 1
}

pass() {
    echo -e "\n${GREEN}${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    echo -e "${GREEN}${BOLD}  ✓ SMOKE TEST PASSED${NC}"
    echo -e "${GREEN}${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
    exit 0
}

info() {
    echo -e "${CYAN}▸${NC} $1"
}

wait_for_url() {
    local url="$1"
    local label="$2"
    local max_attempts="${3:-30}"
    local attempt=0

    while (( attempt < max_attempts )); do
        if curl -sf --max-time 2 "$url" > /dev/null 2>&1; then
            echo -e "  ${GREEN}✓${NC} $label is ready"
            return 0
        fi
        attempt=$((attempt + 1))
        sleep 1
    done

    fail "$label did not become ready at $url after ${max_attempts}s"
}

# ── Prerequisite checks ──────────────────────────────────────────────
echo -e "${CYAN}${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${CYAN}${BOLD}  A2UI Workflow Streams — Smoke Test${NC}"
echo -e "${CYAN}${BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""

info "Checking prerequisites..."

missing=()
if ! command -v temporal &>/dev/null; then
    missing+=("temporal  — install: brew install temporal")
fi
if ! command -v uv &>/dev/null; then
    missing+=("uv        — install: curl -LsSf https://astral.sh/uv/install.sh | sh")
fi
if ! command -v node &>/dev/null; then
    missing+=("node      — install: brew install node")
fi
if ! command -v curl &>/dev/null; then
    missing+=("curl      — install: brew install curl")
fi

if (( ${#missing[@]} > 0 )); then
    echo -e "${RED}Missing required tools:${NC}"
    for m in "${missing[@]}"; do
        echo -e "  ${RED}✗${NC} $m"
    done
    exit 1
fi
echo -e "  ${GREEN}✓${NC} temporal, uv, node, curl available"

# ── 1. Start Temporal dev server ──────────────────────────────────────
info "Starting Temporal dev server..."
temporal server start-dev --log-level error &>/dev/null &
TEMPORAL_PID=$!
sleep 1

# Verify Temporal process is alive
if ! kill -0 "$TEMPORAL_PID" 2>/dev/null; then
    fail "Temporal dev server failed to start"
fi

# Wait for Temporal gRPC to be reachable (health check via the frontend HTTP UI)
wait_for_url "http://localhost:8233" "Temporal UI" 20

# ── 2. Start the worker ──────────────────────────────────────────────
info "Starting Order Tracking worker..."
cd "$BACKEND_DIR"
uv run python -m src.order_tracking.worker &>/dev/null &
WORKER_PID=$!
sleep 2

if ! kill -0 "$WORKER_PID" 2>/dev/null; then
    fail "Worker process exited prematurely"
fi
echo -e "  ${GREEN}✓${NC} Worker started (PID $WORKER_PID)"

# ── 3. Start the BFF ─────────────────────────────────────────────────
info "Starting FastAPI BFF on :8000..."
cd "$BACKEND_DIR"
uv run uvicorn src.shared.server:app --port 8000 --log-level warning &>/dev/null &
BFF_PID=$!

# Wait for BFF to accept connections (FastAPI returns 404 on /, but that's a valid HTTP response)
wait_for_url "http://localhost:8000/docs" "BFF (FastAPI)" 20

# ── 4. Create an order ────────────────────────────────────────────────
info "Creating an order..."
CREATE_RESPONSE=$(curl -s -X POST http://localhost:8000/api/sessions \
    -H "Content-Type: application/json" \
    -d '{"customer":"Smoke Test","address":"123 Test St","items":[{"name":"Pizza","qty":1,"price":10.0}]}')

echo -e "  ${CYAN}Response:${NC} $CREATE_RESPONSE"

# Extract workflow_id — handles both jq-available and jq-missing cases
if command -v jq &>/dev/null; then
    WORKFLOW_ID=$(echo "$CREATE_RESPONSE" | jq -r '.workflow_id // empty')
else
    # Fallback: grep for the value (works for {"workflow_id":"order-abc12345"})
    WORKFLOW_ID=$(echo "$CREATE_RESPONSE" | grep -oE '"workflow_id"\s*:\s*"[^"]+"' | grep -oE '"[^"]+"\s*$' | tr -d '"' | xargs)
fi

if [[ -z "${WORKFLOW_ID:-}" ]]; then
    fail "Could not extract workflow_id from response: $CREATE_RESPONSE"
fi
echo -e "  ${GREEN}✓${NC} Created workflow: ${BOLD}$WORKFLOW_ID${NC}"

# ── 5. Send fast-forward signal ──────────────────────────────────────
info "Sending fast_forward signal..."
sleep 1  # Brief pause to let the workflow initialise
SIGNAL_RESPONSE=$(curl -s -X POST "http://localhost:8000/api/sessions/${WORKFLOW_ID}/signal/fast_forward")
echo -e "  ${CYAN}Response:${NC} $SIGNAL_RESPONSE"

if echo "$SIGNAL_RESPONSE" | grep -q '"ok"'; then
    echo -e "  ${GREEN}✓${NC} Signal accepted"
else
    fail "fast_forward signal was not accepted: $SIGNAL_RESPONSE"
fi

# ── 6. Subscribe to SSE stream ───────────────────────────────────────
info "Subscribing to SSE stream for 3 seconds..."
SSE_OUTPUT=$(curl -s --max-time 3 "http://localhost:8000/api/sessions/${WORKFLOW_ID}/stream" 2>/dev/null || true)

if [[ -z "$SSE_OUTPUT" ]]; then
    fail "SSE stream returned no output"
fi

echo -e "  ${CYAN}Captured ${NC}$(echo "$SSE_OUTPUT" | wc -l | xargs) ${CYAN}lines of SSE data${NC}"

# ── 7. Verify expected A2UI messages ─────────────────────────────────
info "Verifying A2UI messages in stream..."

ERRORS=()
for keyword in createSurface updateComponents updateDataModel; do
    if echo "$SSE_OUTPUT" | grep -q "$keyword"; then
        echo -e "  ${GREEN}✓${NC} Found '${BOLD}$keyword${NC}'"
    else
        echo -e "  ${RED}✗${NC} Missing '${BOLD}$keyword${NC}'"
        ERRORS+=("$keyword")
    fi
done

if (( ${#ERRORS[@]} > 0 )); then
    echo ""
    echo -e "${YELLOW}SSE output was:${NC}"
    echo "$SSE_OUTPUT" | head -40
    fail "Missing expected keywords: ${ERRORS[*]}"
fi

# ── Done ──────────────────────────────────────────────────────────────
pass
