#!/usr/bin/env bash
# Run Celery worker for document processing (pending → processing → done).
# Consumes parse_queue, embed_queue, index_queue (all-in-one; for scaling run separate workers).
# Requires: Redis (localhost:6379), Qdrant (localhost:6333), PostgreSQL.
# Run from project root: ./run_celery_worker.sh
#
# Optional: CELERY_CONCURRENCY=2 for large PDFs (fewer workers = more GPU per doc)
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/backend"
if [ -d ".venv" ]; then
  source .venv/bin/activate
fi
CONCURRENCY="${CELERY_CONCURRENCY:-4}"
exec celery -A tasks.celery_tasks worker -Q parse_queue,embed_queue,index_queue --loglevel=info --concurrency="${CONCURRENCY}"
