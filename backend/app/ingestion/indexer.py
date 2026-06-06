"""app/ingestion/indexer.py — Qdrant collection setup and streaming upsert helpers"""
from __future__ import annotations
from typing import Iterator

from loguru import logger
from qdrant_client import QdrantClient
from qdrant_client.models import (
    PointStruct,
    VectorParams,
    Distance,
    SparseVectorParams,
    SparseIndexParams,
    PayloadSchemaType,
)
from app.core.config import settings

_client: QdrantClient | None = None


def get_qdrant_client() -> QdrantClient:
    global _client
    if _client is None:
        _client = QdrantClient(url=settings.qdrant_url)
        logger.info(f"Qdrant connected: {settings.qdrant_url}")
    return _client


def setup_collections():
    """Create all Qdrant collections with correct vector configs."""
    client = get_qdrant_client()
    dim    = settings.embedding_dim

    # ── Hybrid child chunks collection (dense + sparse) ──────────────────────
    try:
        client.get_collection(settings.qdrant_collection_chunks)
        logger.debug(f"Collection '{settings.qdrant_collection_chunks}' exists")
    except Exception:
        client.create_collection(
            collection_name=settings.qdrant_collection_chunks,
            vectors_config={"dense": VectorParams(size=dim, distance=Distance.COSINE)},
            sparse_vectors_config={"sparse": SparseVectorParams(index=SparseIndexParams())},
        )
        for field_name in ["exam", "subject", "chapter", "topic", "year", "chunk_type"]:
            client.create_payload_index(
                collection_name=settings.qdrant_collection_chunks,
                field_name=field_name,
                field_schema=PayloadSchemaType.KEYWORD,
            )
        logger.info(f"Created '{settings.qdrant_collection_chunks}'")

    # ── Parent chunks (dense only) ────────────────────────────────────────────
    try:
        client.get_collection(settings.qdrant_collection_parent)
        logger.debug(f"Collection '{settings.qdrant_collection_parent}' exists")
    except Exception:
        client.create_collection(
            collection_name=settings.qdrant_collection_parent,
            vectors_config={"dense": VectorParams(size=dim, distance=Distance.COSINE)},
        )
        logger.info(f"Created '{settings.qdrant_collection_parent}'")

    # ── Page images (ColPali 128-dim) ─────────────────────────────────────────
    try:
        client.get_collection(settings.qdrant_collection_images)
    except Exception:
        client.create_collection(
            collection_name=settings.qdrant_collection_images,
            vectors_config=VectorParams(size=128, distance=Distance.COSINE),
        )
        logger.info(f"Created '{settings.qdrant_collection_images}'")

    # ── Community summaries (dense) ────────────────────────────────────────────
    try:
        client.get_collection(settings.qdrant_collection_communities)
    except Exception:
        client.create_collection(
            collection_name=settings.qdrant_collection_communities,
            vectors_config={"dense": VectorParams(size=dim, distance=Distance.COSINE)},
        )
        logger.info(f"Created '{settings.qdrant_collection_communities}'")

    # ── Adaptive: small docs (Gemini), large docs (BGE-M3) ───────────────────────
    small_dim = getattr(settings, "gemini_embedding_dim", 3072)
    for coll_name, size in [
        (getattr(settings, "qdrant_collection_small_docs", "exam_chunks_small"), small_dim),
        (getattr(settings, "qdrant_collection_large_docs", "exam_chunks_large"), dim),
    ]:
        try:
            client.get_collection(coll_name)
            logger.debug(f"Collection '{coll_name}' exists")
        except Exception:
            client.create_collection(
                collection_name=coll_name,
                vectors_config={"dense": VectorParams(size=size, distance=Distance.COSINE)},
            )
            for field_name in ["exam", "subject", "chapter", "topic", "year", "chunk_type"]:
                client.create_payload_index(
                    collection_name=coll_name,
                    field_name=field_name,
                    field_schema=PayloadSchemaType.KEYWORD,
                )
            logger.info(f"Created '{coll_name}' (dim={size})")

    logger.info("All Qdrant collections ready")


def stream_upsert(
    collection_name: str,
    points: Iterator[PointStruct],
    batch_size: int | None = None,
) -> int:
    """
    Upsert points in batches for streaming ingestion. Yields control after each
    batch to allow backpressure and limit memory use.
    """
    batch_size = batch_size or getattr(settings, "celery_index_batch_size", 500)
    client = get_qdrant_client()
    count = 0
    batch: list[PointStruct] = []
    for p in points:
        batch.append(p)
        if len(batch) >= batch_size:
            client.upsert(collection_name=collection_name, points=batch)
            count += len(batch)
            batch = []
    if batch:
        client.upsert(collection_name=collection_name, points=batch)
        count += len(batch)
    return count
