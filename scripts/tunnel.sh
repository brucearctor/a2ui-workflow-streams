#!/usr/bin/env bash
# Launch a Cloudflare Tunnel to expose the audience app to phones/tablets.
# Usage: ./scripts/tunnel.sh [port]
#   port defaults to 5174 (the audience kiosk app)
set -euo pipefail

PORT="${1:-5174}"

echo "🌐 Starting Cloudflare Tunnel → http://localhost:${PORT}"
echo ""
echo "A public URL will appear below. Share it with your audience:"
echo "  • For order tracking:  <URL>?wf=<workflow-id>"
echo "  • For approval (requester): <URL>?wf=<workflow-id>&role=requester"
echo "  • For approval (approver):  <URL>?wf=<workflow-id>&role=approver"
echo ""
echo "Press Ctrl+C to stop the tunnel."
echo ""

cloudflared tunnel --url "http://localhost:${PORT}"
