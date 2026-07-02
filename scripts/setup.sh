#!/usr/bin/env bash
# Install all dependencies for the demo.
# Usage: ./scripts/setup.sh

set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(dirname "$SCRIPT_DIR")"

echo "📦 Installing backend dependencies..."
cd "$ROOT_DIR/backend"
uv sync

echo ""
echo "📦 Installing frontend dependencies..."
cd "$ROOT_DIR/frontend-react"
npm install

echo ""
echo "📦 Installing audience app dependencies..."
cd "$ROOT_DIR/frontend-audience"
npm install

echo ""
echo "✅ Setup complete!"
echo ""
echo "Run the demo with:"
echo "  ./scripts/run-demo.sh"
