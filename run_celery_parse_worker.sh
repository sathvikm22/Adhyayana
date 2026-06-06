#!/usr/bin/env bash
# Parse worker: consumes parse_queue (PDF → parse → chunk → push to embed_queue).
# Run from project root: ./run_celery_parse_worker.sh
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/backend"
if [ -d ".venv" ]; then
  source .venv/bin/activate
fi
exec celery -A tasks.celery_tasks worker -Q parse_queue -c 2 --loglevel=info
