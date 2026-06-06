#!/usr/bin/env bash
# Run the backend from project root. Uses backend/.venv so langchain-groq and langchain-google-genai are available.
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/backend"
if [ -x ".venv/bin/uvicorn" ]; then
  exec .venv/bin/uvicorn app.main:app --reload --port 8000
else
  exec uvicorn app.main:app --reload --port 8000
fi
