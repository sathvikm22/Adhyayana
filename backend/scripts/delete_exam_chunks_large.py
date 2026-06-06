#!/usr/bin/env python3
"""Delete exam_chunks_large so it can be recreated with a new embedding dimension (e.g. 384 for Arctic).
Run once after changing EMBEDDING_DIM in .env, then restart Celery worker and backend.
Usage: from backend/ run: python scripts/delete_exam_chunks_large.py
"""
import os
import sys

# Load .env so QDRANT_URL is set (run from backend/ or project root)
_env_dir = os.path.dirname(os.path.abspath(__file__))
env_path = os.path.join(_env_dir, "..", ".env")
if os.path.isfile(env_path):
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

try:
    from qdrant_client import QdrantClient
except ImportError:
    print("Install: pip install qdrant-client")
    sys.exit(1)

url = os.environ.get("QDRANT_URL", "http://localhost:6333")
collection = os.environ.get("QDRANT_COLLECTION_LARGE_DOCS", "exam_chunks_large")

def main():
    client = QdrantClient(url=url)
    try:
        client.get_collection(collection)
    except Exception:
        print(f"Collection '{collection}' does not exist (nothing to delete).")
        return
    client.delete_collection(collection)
    print(f"Deleted collection '{collection}'. Restart backend/Celery so it is recreated with EMBEDDING_DIM.")

if __name__ == "__main__":
    main()
