#!/usr/bin/env bash
# Embed worker: consumes embed_queue (chunk batches → BGE-M3 → push to index_queue).
# Scale by running multiple workers or -c 2 for concurrency.
# Run from project root: ./run_celery_embed_worker.sh
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/backend"
if [ -d ".venv" ]; then
  source .venv/bin/activate
fi
exec celery -A tasks.celery_tasks worker -Q embed_queue -c 2 --loglevel=info
