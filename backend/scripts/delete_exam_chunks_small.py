#!/usr/bin/env python3
"""Delete exam_chunks_small so it can be recreated with Gemini dimension (3072).
Run once if you get 'expected dim: 768, got 3072' from Qdrant, then restart Celery and backend.
Usage: from backend/ run: python scripts/delete_exam_chunks_small.py
"""
import os
import sys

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
collection = os.environ.get("QDRANT_COLLECTION_SMALL_DOCS", "exam_chunks_small")

def main():
    client = QdrantClient(url=url)
    try:
        client.get_collection(collection)
    except Exception:
        print(f"Collection '{collection}' does not exist (nothing to delete).")
        return
    client.delete_collection(collection)
    print(f"Deleted '{collection}'. Restart backend and Celery so it is recreated with GEMINI_EMBEDDING_DIM (3072).")

if __name__ == "__main__":
    main()
