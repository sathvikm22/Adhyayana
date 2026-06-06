#!/usr/bin/env bash
# Run the frontend from project root. Must be run from Adhyayana/ (where frontend/ lives).
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/frontend"
exec npm run dev
