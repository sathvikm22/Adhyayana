#!/usr/bin/env bash
# Index worker: consumes index_queue (Qdrant upsert + PostgreSQL insert).
# Run from project root: ./run_celery_index_worker.sh
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/backend"
if [ -d ".venv" ]; then
  source .venv/bin/activate
fi
exec celery -A tasks.celery_tasks worker -Q index_queue -c 4 --loglevel=info
