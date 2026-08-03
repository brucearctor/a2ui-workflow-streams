#!/usr/bin/env bash
set -e

echo "Setting up a2ui-workflow-streams..."

if [ ! -f .env ]; then
  echo "Copying .env.example to .env..."
  cp .env.example .env
fi

echo "Installing backend dependencies..."
(cd backend && uv sync)

echo "Installing frontend-react dependencies..."
(cd frontend-react && npm install)

echo "Installing frontend-audience dependencies..."
(cd frontend-audience && npm install)

echo "Done!"
echo "Make sure to set your GOOGLE_API_KEY in .env"
echo "To run the demo, see the README.md or run 'npm run dev' where applicable."
