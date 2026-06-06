#!/usr/bin/env bash
# Free port 8000 (macOS). Run if you see "Address already in use" when starting the backend.
set -e
PID=$(lsof -t -i :8000 2>/dev/null || true)
if [ -z "$PID" ]; then
  echo "Port 8000 is not in use."
  exit 0
fi
echo "Killing process $PID on port 8000..."
kill "$PID"
echo "Done. You can now run: uvicorn app.main:app --reload --port 8000"
